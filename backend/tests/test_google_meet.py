import json
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, parse_qs
import pytest
import requests
from config import Config
from database.db import users_collection, oauth_states_collection, meetings_collection
from services import google_calendar as gcal
from services import mailer

REFRESH = "refresh-token-SECRET-xyz"
ACCESS = "access-token-SECRET-abc"


class FakeResp:
    def __init__(self, status=200, body=None, text=None):
        self.status_code, self._body = status, body if body is not None else {}
        self.text = text if text is not None else json.dumps(self._body)

    def json(self):
        return self._body


class Google:
    """Stands in for every Google endpoint and records exactly what we sent."""

    def __init__(self):
        self.calls = []
        self.code_response = FakeResp(200, {"access_token": ACCESS, "refresh_token": REFRESH, "scope": gcal.SCOPE, "expires_in": 3600})
        self.refresh_response = FakeResp(200, {"access_token": ACCESS, "expires_in": 3600})
        self.insert_response = FakeResp(200, {"id": "evt1", "hangoutLink": "https://meet.google.com/abc-defg-hij"})
        self.poll_response = FakeResp(200, {"id": "evt1", "hangoutLink": "https://meet.google.com/xyz-uvwx-yz1"})
        self.patch_response = FakeResp(200, {})
        self.delete_response = FakeResp(204, {})
        self.raise_on = None

    def __call__(self, method, url, **kw):
        self.calls.append((method, url, kw))
        if self.raise_on and self.raise_on(method, url):
            raise requests.ConnectionError("down")
        if url == gcal.TOKEN_URL:
            return self.code_response if kw["data"]["grant_type"] == "authorization_code" else self.refresh_response
        if url == gcal.REVOKE_URL:
            return FakeResp(200, {})
        if url.endswith("/calendars/primary"):
            return FakeResp(200, {"id": "gina@gmail.com"})
        if method == "POST" and url.endswith("/events"):
            return self.insert_response
        if method == "GET" and "/events/" in url:
            return self.poll_response
        if method == "PATCH":
            return self.patch_response
        if method == "DELETE":
            return self.delete_response
        raise AssertionError(f"unexpected call {method} {url}")

    def where(self, method=None, suffix=None):
        return [c for c in self.calls if (method is None or c[0] == method) and (suffix is None or c[1].endswith(suffix))]


@pytest.fixture()
def google(monkeypatch):
    g = Google()
    monkeypatch.setattr(gcal, "_http", g)
    monkeypatch.setattr(gcal.time, "sleep", lambda s: None)
    monkeypatch.setattr(Config, "GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(Config, "GOOGLE_CLIENT_SECRET", "client-secret-value")
    monkeypatch.setattr(Config, "GOOGLE_REDIRECT_URI", "http://localhost:5001/google/oauth/callback")
    return g


def connect_directly(team, who="manager"):
    gcal.store_connection(team.users[who]["_id"], REFRESH, gcal.SCOPE, "org@gmail.com")


def when(**d):
    return (datetime.now(timezone.utc) + timedelta(**d)).isoformat()


def schedule(client, team, who="manager", **over):
    body = {"title": "Sprint planning", "scheduled_at": when(days=1), "timezone": "Asia/Kolkata", "duration_min": 45,
            "agenda": "Plan the sprint", "attendee_ids": [team.uid("member")], "create_meet": True}
    body.update(over)
    return client.post("/meetings/schedule", headers=team.h(who), json=body)


# ===================================== status and connect =====================================
def test_status_before_and_after_connecting(client, team, google):
    s = client.get("/google/calendar/status", headers=team.h("manager")).get_json()
    assert s == {"available": True, "connected": False, "needs_reconnect": False, "email": None}
    connect_directly(team)
    s = client.get("/google/calendar/status", headers=team.h("manager")).get_json()
    assert s["connected"] is True and s["email"] == "org@gmail.com" and REFRESH not in json.dumps(s)


def test_it_is_off_without_the_client_secret(client, team, monkeypatch):
    monkeypatch.setattr(Config, "GOOGLE_CLIENT_ID", "x"); monkeypatch.setattr(Config, "GOOGLE_CLIENT_SECRET", None)
    assert client.get("/google/calendar/status", headers=team.h("manager")).get_json()["available"] is False
    assert client.post("/google/calendar/connect", headers=team.h("manager")).status_code == 404


def test_the_routes_need_login(client, google):
    assert client.get("/google/calendar/status").status_code == 401
    assert client.post("/google/calendar/connect").status_code == 401
    assert client.post("/google/calendar/disconnect").status_code == 401


def test_connect_builds_a_safe_authorisation_url(client, team, google):
    url = client.post("/google/calendar/connect", headers=team.h("manager")).get_json()["url"]
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert url.startswith(gcal.AUTH_URL) and q["client_id"] == Config.GOOGLE_CLIENT_ID
    assert q["scope"] == gcal.SCOPE == "https://www.googleapis.com/auth/calendar.events"          # nothing wider than events
    assert q["access_type"] == "offline" and q["prompt"] == "consent" and q["response_type"] == "code"
    assert q["redirect_uri"] == Config.GOOGLE_REDIRECT_URI and q["code_challenge_method"] == "S256" and len(q["state"]) > 30
    row = oauth_states_collection.find_one({})
    assert q["state"] not in json.dumps({k: str(v) for k, v in row.items()}) and len(row["state_hash"]) == 64      # only a hash is stored
    assert row["user_id"] == team.uid("manager")


# ===================================== the callback =====================================
def start(client, team, who="manager"):
    url = client.post("/google/calendar/connect", headers=team.h(who)).get_json()["url"]
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def callback(client, **params):
    r = client.get("/google/oauth/callback", query_string=params)
    return r.status_code, r.headers.get("Location", "")


def outcome(location):
    return parse_qs(urlparse(location).query).get("google_calendar", [None])[0]


def test_a_successful_connection_stores_the_token_encrypted(client, team, google):
    q = start(client, team)
    verifier = oauth_states_collection.find_one({})["verifier"]
    status, loc = callback(client, code="auth-code-1", state=q["state"])
    assert status == 302 and loc == f"{Config.FRONTEND_URL}/profile?google_calendar=connected"

    sent = google.where("POST", "token")[0][2]["data"]
    assert sent["grant_type"] == "authorization_code" and sent["code"] == "auth-code-1" and sent["client_secret"] == "client-secret-value"
    assert sent["redirect_uri"] == Config.GOOGLE_REDIRECT_URI and sent["code_verifier"] == verifier
    import base64, hashlib
    assert base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode() == q["code_challenge"]   # PKCE matches

    u = users_collection.find_one({"email": "manager@t.com"})["google_calendar"]
    assert REFRESH not in json.dumps(u, default=str) and gcal._decrypt(u["refresh_token_enc"]) == REFRESH
    assert u["email"] == "gina@gmail.com" and u["status"] == "connected"
    assert oauth_states_collection.count_documents({}) == 0                          # the state is spent


@pytest.mark.parametrize("why", ["unknown", "replay", "expired", "denied", "nocode", "scope", "norefresh", "tokenerror", "down"])
def test_every_failure_lands_on_a_fixed_page_and_stores_nothing(client, team, google, why):
    q = start(client, team)
    params = {"code": "c", "state": q["state"]}
    if why == "unknown":
        params["state"] = "not-a-real-state"
    elif why == "replay":
        callback(client, **params)
        users_collection.update_many({}, {"$unset": {"google_calendar": ""}})
    elif why == "expired":
        oauth_states_collection.update_many({}, {"$set": {"expires_at": "2000-01-01T00:00:00+00:00"}})
    elif why == "denied":
        params = {"error": "access_denied", "state": q["state"]}
    elif why == "nocode":
        params.pop("code")
    elif why == "scope":
        google.code_response = FakeResp(200, {"access_token": ACCESS, "refresh_token": REFRESH, "scope": "email profile"})
    elif why == "norefresh":
        google.code_response = FakeResp(200, {"access_token": ACCESS, "scope": gcal.SCOPE})
    elif why == "tokenerror":
        google.code_response = FakeResp(400, {"error": "invalid_grant"})
    elif why == "down":
        google.raise_on = lambda m, u: u == gcal.TOKEN_URL
    status, loc = callback(client, **params)
    assert status == 302 and outcome(loc) in ("error", "denied", "scope") and loc.startswith(f"{Config.FRONTEND_URL}/profile?")
    assert "google_calendar" not in users_collection.find_one({"email": "manager@t.com"})


def test_nothing_from_the_query_string_is_reflected_in_the_redirect(client, team, google):
    status, loc = callback(client, code="<script>alert(1)</script>", state="//evil.example/x", error="javascript:alert(1)")
    assert status == 302 and loc == f"{Config.FRONTEND_URL}/profile?google_calendar=denied"
    status, loc = callback(client, code="<script>", state="https://evil.example")
    assert loc == f"{Config.FRONTEND_URL}/profile?google_calendar=error"


def test_the_connection_goes_to_the_user_who_started_it(client, team, google):
    q = start(client, team, "manager")
    callback(client, code="c", state=q["state"])                        # the browser request carries no login at all
    assert "google_calendar" in users_collection.find_one({"email": "manager@t.com"})
    assert "google_calendar" not in users_collection.find_one({"email": "member@t.com"})


def test_the_callback_is_rate_limited(client, google, monkeypatch):
    monkeypatch.setattr(Config, "RATE_LIMIT_ENABLED", True)
    codes = [client.get("/google/oauth/callback", query_string={"code": "x", "state": "y"}).status_code for _ in range(23)]
    assert codes[:20] == [302] * 20 and 429 in codes[20:]


# ===================================== using and losing the permission =====================================
def test_a_fresh_access_token_comes_from_the_stored_refresh_token(team, google):
    connect_directly(team)
    token = gcal.access_token_for(users_collection.find_one({"email": "manager@t.com"}))
    assert token == ACCESS
    sent = google.where("POST", "token")[0][2]["data"]
    assert sent["grant_type"] == "refresh_token" and sent["refresh_token"] == REFRESH


def test_a_revoked_permission_marks_the_account_for_reconnecting(client, team, google):
    connect_directly(team)
    google.refresh_response = FakeResp(400, {"error": "invalid_grant"}, text='{"error": "invalid_grant"}')
    with pytest.raises(gcal.CalendarError) as e:
        gcal.access_token_for(users_collection.find_one({"email": "manager@t.com"}))
    assert e.value.reconnect is True
    s = client.get("/google/calendar/status", headers=team.h("manager")).get_json()
    assert s["connected"] is False and s["needs_reconnect"] is True


def test_google_being_down_is_a_calm_error(team, google):
    connect_directly(team)
    google.raise_on = lambda m, u: True
    with pytest.raises(gcal.CalendarError) as e:
        gcal.access_token_for(users_collection.find_one({"email": "manager@t.com"}))
    assert "Could not reach Google" in e.value.message and e.value.reconnect is False


def test_disconnect_revokes_at_google_and_forgets_the_token(client, team, google):
    connect_directly(team)
    assert client.post("/google/calendar/disconnect", headers=team.h("manager")).status_code == 200
    assert google.where("POST", "revoke")[0][2]["data"] == {"token": REFRESH}
    assert "google_calendar" not in users_collection.find_one({"email": "manager@t.com"})
    assert client.post("/google/calendar/disconnect", headers=team.h("manager")).status_code == 200       # harmless twice


def test_deleting_the_account_revokes_the_calendar_permission(client, team, google):
    connect_directly(team, "member")
    assert client.delete("/auth/me", headers=team.h("member"), json={"password": "secret12"}).status_code == 200
    assert google.where("POST", "revoke")


# ===================================== scheduling with a Google Meet link =====================================
def test_ticking_create_meet_stores_the_link_and_the_event(client, team, google):
    connect_directly(team)
    r = schedule(client, team)
    assert r.status_code == 201 and r.get_json()["meet_link"] == "https://meet.google.com/abc-defg-hij" and "meet_error" not in r.get_json()
    doc = meetings_collection.find_one({})
    assert doc["meet_provider"] == "google" and doc["google_event_id"] == "evt1" and doc["google_owner_id"] == team.uid("manager")
    assert "google_owner_id" not in r.get_json()


def test_the_event_sent_to_google_is_minimal_and_never_invites_anyone(client, team, google):
    connect_directly(team)
    schedule(client, team)
    method, url, kw = google.where("POST", "/events")[0]
    assert kw["params"] == {"conferenceDataVersion": 1, "sendUpdates": "none"}
    body = kw["json"]
    assert body["summary"] == "Sprint planning" and body["description"] == "Plan the sprint"
    assert "attendees" not in body and body["start"]["timeZone"] == "Asia/Kolkata" and body["start"]["dateTime"].endswith("Z")
    assert body["conferenceData"]["createRequest"]["conferenceSolutionKey"]["type"] == "hangoutsMeet"
    assert (datetime.fromisoformat(body["end"]["dateTime"].replace("Z", "+00:00")) - datetime.fromisoformat(body["start"]["dateTime"].replace("Z", "+00:00"))) == timedelta(minutes=45)
    assert kw["headers"] == {"Authorization": f"Bearer {ACCESS}"}


def test_an_unknown_timezone_name_is_sent_to_google_as_utc(client, team, google):
    connect_directly(team)
    schedule(client, team, timezone="Not/AZone")
    assert google.where("POST", "/events")[0][2]["json"]["start"]["timeZone"] == "UTC"


def test_the_attendees_invitation_email_already_contains_the_link(client, team, google, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "ASYNC", False); monkeypatch.setattr(Config, "SMTP_USER", "me@gmail.com"); monkeypatch.setattr(Config, "SMTP_APP_PASSWORD", "x" * 16)
    monkeypatch.setattr(mailer, "_deliver", lambda to, subject, body, attachments=(): sent.append((to, body, attachments)))
    connect_directly(team)
    schedule(client, team)
    assert "https://meet.google.com/abc-defg-hij" in sent[0][1] and b"meet.google.com/abc-defg-hij" in sent[0][2][0]["content"]


def test_a_link_that_google_makes_slowly_is_waited_for(client, team, google):
    connect_directly(team)
    google.insert_response = FakeResp(200, {"id": "evt1", "conferenceData": {"createRequest": {"status": {"statusCode": "pending"}}}})
    r = schedule(client, team)
    assert r.get_json()["meet_link"] == "https://meet.google.com/xyz-uvwx-yz1" and google.where("GET", "/events/evt1")


def test_both_a_pasted_link_and_create_meet_is_a_mistake(client, team, google):
    connect_directly(team)
    r = schedule(client, team, meet_link="https://zoom.us/j/1")
    assert r.status_code == 400 and "not both" in r.get_json()["error"] and meetings_collection.count_documents({}) == 0 and not google.calls


def test_without_a_connection_the_request_is_refused_clearly(client, team, google):
    r = schedule(client, team)
    assert r.status_code == 400 and "Connect Google Calendar" in r.get_json()["error"] and meetings_collection.count_documents({}) == 0


@pytest.mark.parametrize("response", [FakeResp(403, {}), FakeResp(500, {}), FakeResp(429, {}), FakeResp(400, {})])
def test_when_google_fails_the_meeting_is_still_scheduled_and_the_reason_is_shown(client, team, google, response):
    connect_directly(team)
    google.insert_response = response
    r = schedule(client, team)
    assert r.status_code == 201 and r.get_json()["meet_error"] and r.get_json()["meet_link"] == ""
    doc = meetings_collection.find_one({})
    assert doc["status"] == "scheduled" and not doc.get("google_event_id")


def test_an_event_without_a_link_is_cleaned_up_and_reported(client, team, google):
    connect_directly(team)
    google.insert_response = FakeResp(200, {"id": "evt9", "conferenceData": {"createRequest": {"status": {"statusCode": "failure"}}}})
    r = schedule(client, team)
    assert "did not add a Meet link" in r.get_json()["meet_error"] and google.where("DELETE", "/events/evt9")


def test_an_expired_permission_says_to_reconnect_and_still_schedules(client, team, google):
    connect_directly(team)
    google.refresh_response = FakeResp(400, {}, text='{"error":"invalid_grant"}')
    r = schedule(client, team)
    assert r.status_code == 201 and "Reconnect" in r.get_json()["meet_error"]
    assert client.get("/google/calendar/status", headers=team.h("manager")).get_json()["needs_reconnect"] is True


def test_google_unreachable_still_schedules(client, team, google):
    connect_directly(team)
    google.raise_on = lambda m, u: u.endswith("/events")
    r = schedule(client, team)
    assert r.status_code == 201 and "Could not reach Google" in r.get_json()["meet_error"]


def test_members_still_cannot_schedule(client, team, google):
    connect_directly(team, "member")
    assert schedule(client, team, "member").status_code == 403


def test_a_series_shares_one_link_and_makes_one_google_call(client, team, google):
    connect_directly(team)
    r = schedule(client, team, recurrence={"freq": "weekly", "count": 4})
    assert r.status_code == 201 and len(google.where("POST", "/events")) == 1
    docs = list(meetings_collection.find({}))
    assert len(docs) == 4 and {d["meet_link"] for d in docs} == {"https://meet.google.com/abc-defg-hij"}
    assert all(d["meet_provider"] == "google" and "google_event_id" not in d for d in docs)          # the anchor event is left alone


def test_cancelling_one_meeting_of_a_series_never_deletes_the_shared_event(client, team, google):
    connect_directly(team)
    schedule(client, team, recurrence={"freq": "weekly", "count": 3})
    first = meetings_collection.find_one({"series_index": 1})
    client.post(f"/meetings/{first['_id']}/cancel", headers=team.h("manager"), json={"scope": "future"})
    assert not google.where("DELETE")


# ===================================== keeping Google in step =====================================
def make_single(client, team, google):
    connect_directly(team)
    r = schedule(client, team)
    google.calls.clear()
    return r.get_json()["_id"]


def test_rescheduling_by_the_organiser_updates_the_google_event(client, team, google):
    mid = make_single(client, team, google)
    new_time = when(days=3)
    r = client.patch(f"/meetings/{mid}", headers=team.h("manager"), json={"scheduled_at": new_time, "duration_min": 60})
    assert r.status_code == 200 and r.get_json()["google_sync"] == "ok"
    method, url, kw = google.where("PATCH")[0]
    assert url.endswith("/events/evt1") and kw["params"] == {"sendUpdates": "none"}
    assert kw["json"]["start"]["dateTime"].endswith("Z") and "conferenceData" not in kw["json"]


def test_a_reschedule_by_someone_else_does_not_touch_the_organisers_calendar(client, team, google):
    mid = make_single(client, team, google)
    connect_directly(team, "owner")
    google.calls.clear()
    r = client.patch(f"/meetings/{mid}", headers=team.h("owner"), json={"scheduled_at": when(days=3)})
    assert r.status_code == 200 and r.get_json()["google_sync"] == "skipped" and not google.where("PATCH") and not google.where("POST", "token")


def test_a_failing_google_sync_never_blocks_the_reschedule(client, team, google):
    mid = make_single(client, team, google)
    google.patch_response = FakeResp(500, {})
    r = client.patch(f"/meetings/{mid}", headers=team.h("manager"), json={"scheduled_at": when(days=3)})
    assert r.status_code == 200 and r.get_json()["google_sync"] == "failed"
    assert meetings_collection.find_one({})["scheduled_at"] != ""


def test_an_edit_that_is_not_about_time_or_text_does_not_call_google(client, team, google):
    mid = make_single(client, team, google)
    client.patch(f"/meetings/{mid}", headers=team.h("manager"), json={"tags": ["x"]})
    assert not google.calls


def test_cancelling_deletes_the_event_for_the_organiser_only(client, team, google):
    mid = make_single(client, team, google)
    assert client.post(f"/meetings/{mid}/cancel", headers=team.h("manager"), json={}).status_code == 200
    assert google.where("DELETE")[0][1].endswith("/events/evt1")
    mid2 = schedule(client, team).get_json()["_id"]
    connect_directly(team, "owner")                    # the other person IS connected too, so only the rule can stop them
    google.calls.clear()
    client.post(f"/meetings/{mid2}/cancel", headers=team.h("owner"), json={})
    assert not google.where("DELETE")                  # their token is for THEIR calendar, not the organiser's event


def test_deleting_a_meeting_removes_its_event_and_google_trouble_does_not_stop_it(client, team, google):
    mid = make_single(client, team, google)
    google.delete_response = FakeResp(500, {})
    assert client.delete(f"/meetings/{mid}", headers=team.h("manager")).status_code == 200
    assert google.where("DELETE") and meetings_collection.count_documents({}) == 0


def test_cancelling_still_works_when_google_is_unreachable(client, team, google):
    mid = make_single(client, team, google)
    google.raise_on = lambda m, u: True
    assert client.post(f"/meetings/{mid}/cancel", headers=team.h("manager"), json={}).status_code == 200
    assert meetings_collection.find_one({})["status"] == "cancelled"


# ===================================== secrets never leave the server =====================================
def test_no_token_ever_appears_in_an_api_answer(client, team, google):
    q = start(client, team)
    callback(client, code="c", state=q["state"])
    answers = [
        client.get("/google/calendar/status", headers=team.h("manager")).get_data(as_text=True),
        client.get("/auth/me", headers=team.h("manager")).get_data(as_text=True),
        client.get("/auth/export", headers=team.h("manager")).get_data(as_text=True),
        schedule(client, team).get_data(as_text=True),
        client.get("/meetings", headers=team.h("manager")).get_data(as_text=True),
        client.get("/workspace", headers=team.h("owner")).get_data(as_text=True),
    ]
    for text in answers:
        assert REFRESH not in text and ACCESS not in text and "client-secret-value" not in text and "refresh_token_enc" not in text
