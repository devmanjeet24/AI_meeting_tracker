import json
from datetime import datetime, timedelta, timezone
import jwt as pyjwt
import pytest
from config import Config
from conftest import make_user
from database.db import (
    users_collection, memberships_collection, workspaces_collection, meetings_collection, actions_collection,
    comments_collection, notifications_collection, activity_collection, password_resets_collection,
)
from services import mailer
from utils.jwt_handler import generate_token


@pytest.fixture()
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "ASYNC", False)
    monkeypatch.setattr(Config, "SMTP_USER", "me@gmail.com")
    monkeypatch.setattr(Config, "SMTP_APP_PASSWORD", "x" * 16)
    monkeypatch.setattr(mailer, "_deliver", lambda to, subject, body, attachments=(): sent.append((to, subject, body)))
    return sent


def _link_token(body):
    return body.split("/reset?token=")[1].split()[0]


def login(client, email, pw):
    return client.post("/auth/login", json={"email": email, "password": pw})


# ============================ forgot password ============================
def test_forgot_answers_the_same_for_known_and_unknown_emails(client, team, outbox):
    known = client.post("/auth/forgot", json={"email": "owner@t.com"})
    unknown = client.post("/auth/forgot", json={"email": "nobody@t.com"})
    garbage = client.post("/auth/forgot", json={"email": "not-an-email"})
    assert known.status_code == unknown.status_code == garbage.status_code == 200
    assert known.get_json() == unknown.get_json() == garbage.get_json()       # cannot discover registered emails
    assert [m[0] for m in outbox] == ["owner@t.com"]                          # mail only went to the real account


def test_reset_link_is_stored_hashed_and_expires(client, team, outbox):
    client.post("/auth/forgot", json={"email": "owner@t.com"})
    token = _link_token(outbox[0][2])
    row = password_resets_collection.find_one({})
    assert token not in json.dumps({k: str(v) for k, v in row.items()}) and len(row["token_hash"]) == 64
    exp = datetime.fromisoformat(row["expires_at"]) - datetime.now(timezone.utc)
    assert timedelta(minutes=55) < exp <= timedelta(minutes=60)


def test_at_most_one_reset_mail_per_minute_per_account(client, team, outbox):
    for _ in range(3):
        client.post("/auth/forgot", json={"email": "owner@t.com"})
    assert len(outbox) == 1


def test_new_request_revokes_the_old_link(client, team, outbox):
    client.post("/auth/forgot", json={"email": "owner@t.com"})
    old = _link_token(outbox[0][2])
    password_resets_collection.update_many({}, {"$set": {"created_at": (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()}})
    client.post("/auth/forgot", json={"email": "owner@t.com"})
    new = _link_token(outbox[1][2])
    assert client.post("/auth/reset", json={"token": old, "new_password": "brandnew1"}).status_code == 400
    assert client.post("/auth/reset", json={"token": new, "new_password": "brandnew1"}).status_code == 200


def test_forgot_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(Config, "RATE_LIMIT_ENABLED", True)
    codes = [client.post("/auth/forgot", json={"email": f"a{i}@x.com"}).status_code for i in range(7)]
    assert codes[:5] == [200] * 5 and 429 in codes[5:]


# ============================ reset ============================
def test_full_reset_flow_changes_the_password(client, team, outbox):
    client.post("/auth/forgot", json={"email": "owner@t.com"})
    token = _link_token(outbox[0][2])
    assert client.post("/auth/reset", json={"token": token, "new_password": "brandnew1"}).status_code == 200
    assert login(client, "owner@t.com", "brandnew1").status_code == 200
    assert login(client, "owner@t.com", "secret12").status_code == 401


def test_reset_link_works_only_once(client, team, outbox):
    client.post("/auth/forgot", json={"email": "owner@t.com"})
    token = _link_token(outbox[0][2])
    assert client.post("/auth/reset", json={"token": token, "new_password": "brandnew1"}).status_code == 200
    assert client.post("/auth/reset", json={"token": token, "new_password": "another99"}).status_code == 400
    assert login(client, "owner@t.com", "brandnew1").status_code == 200


@pytest.mark.parametrize("token,pw", [("", "brandnew1"), ("garbage", "brandnew1"), (None, "brandnew1")])
def test_reset_rejects_bad_tokens(client, team, token, pw):
    assert client.post("/auth/reset", json={"token": token, "new_password": pw}).status_code == 400


def test_reset_rejects_expired_link_and_short_password(client, team, outbox):
    client.post("/auth/forgot", json={"email": "owner@t.com"})
    token = _link_token(outbox[0][2])
    assert client.post("/auth/reset", json={"token": token, "new_password": "123"}).status_code == 400
    password_resets_collection.update_many({}, {"$set": {"expires_at": "2000-01-01T00:00:00+00:00"}})
    assert client.post("/auth/reset", json={"token": token, "new_password": "brandnew1"}).status_code == 400
    assert login(client, "owner@t.com", "secret12").status_code == 200       # password untouched


def test_reset_logs_out_every_old_session(client, team, outbox):
    old_token = team.h("owner")["Authorization"]
    assert client.get("/auth/me", headers={"Authorization": old_token}).status_code == 200
    import time; time.sleep(1.1)   # JWT iat has 1 second resolution
    client.post("/auth/forgot", json={"email": "owner@t.com"})
    client.post("/auth/reset", json={"token": _link_token(outbox[0][2]), "new_password": "brandnew1"})
    assert client.get("/auth/me", headers={"Authorization": old_token}).status_code == 401
    fresh = login(client, "owner@t.com", "brandnew1").get_json()["token"]
    assert client.get("/auth/me", headers={"Authorization": fresh}).status_code == 200


def test_dev_log_prints_mail_only_when_email_is_off_and_flag_is_on(client, team, monkeypatch, capsys):
    monkeypatch.setattr(Config, "DEV_LOG_EMAILS", True)
    client.post("/auth/forgot", json={"email": "owner@t.com"})
    assert "[DEV EMAIL]" in capsys.readouterr().out and password_resets_collection.count_documents({}) == 1
    monkeypatch.setattr(Config, "DEV_LOG_EMAILS", False)
    client.post("/auth/forgot", json={"email": "admin@t.com"})
    assert "[DEV EMAIL]" not in capsys.readouterr().out


# ============================ change password ============================
def test_change_password_ends_other_sessions_but_keeps_this_one(client, team):
    import time
    old = team.h("owner")["Authorization"]
    time.sleep(1.1)
    r = client.post("/auth/password", headers={"Authorization": old}, json={"current_password": "secret12", "new_password": "brandnew1"})
    assert r.status_code == 200
    assert client.get("/auth/me", headers={"Authorization": old}).status_code == 401           # the other device is out
    assert client.get("/auth/me", headers={"Authorization": r.get_json()["token"]}).status_code == 200   # this one carries on
    assert login(client, "owner@t.com", "brandnew1").status_code == 200


def test_change_password_needs_the_current_password(client, team):
    r = client.post("/auth/password", headers=team.h("owner"), json={"current_password": "wrong", "new_password": "brandnew1"})
    assert r.status_code == 401 and login(client, "owner@t.com", "secret12").status_code == 200


def test_tokens_without_iat_still_work_until_a_password_change(client, team):
    legacy = pyjwt.encode({"email": "owner@t.com", "exp": datetime.now(timezone.utc) + timedelta(hours=1)}, Config.JWT_SECRET, algorithm="HS256")
    assert client.get("/auth/me", headers={"Authorization": legacy}).status_code == 200
    users_collection.update_one({"email": "owner@t.com"}, {"$set": {"pwd_changed_at": int(datetime.now(timezone.utc).timestamp())}})
    assert client.get("/auth/me", headers={"Authorization": legacy}).status_code == 401


# ============================ export ============================
def test_export_contains_only_my_data(client, team):
    actions_collection.insert_one({"task": "Mine", "assignee_id": team.uid("member"), "workspace_id": team.ws, "status": "Pending"})
    actions_collection.insert_one({"task": "Someone elses", "assignee_id": team.uid("member2"), "workspace_id": team.ws, "status": "Pending"})
    comments_collection.insert_one({"workspace_id": team.ws, "author_id": team.uid("member"), "author_name": "Mia", "body": "my comment", "object_type": "action", "object_id": "x"})
    comments_collection.insert_one({"workspace_id": team.ws, "author_id": team.uid("member2"), "author_name": "Max", "body": "their comment", "object_type": "action", "object_id": "x"})
    r = client.get("/auth/export", headers=team.h("member"))
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    text = r.get_data(as_text=True); data = json.loads(text)
    assert [t["task"] for t in data["tasks_assigned_to_me"]] == ["Mine"]
    assert [c["body"] for c in data["my_comments"]] == ["my comment"]
    assert data["profile"]["email"] == "member@t.com" and data["workspace"]["role"] == "member"
    assert "password" not in text and "$2b$" not in text and "Someone elses" not in text and "their comment" not in text


# ============================ delete account ============================
def test_delete_needs_the_right_password(client, team):
    r = client.delete("/auth/me", headers=team.h("member"), json={"password": "nope"})
    assert r.status_code == 401 and users_collection.find_one({"email": "member@t.com"})
    assert client.delete("/auth/me", headers=team.h("member"), json={}).status_code == 401


def test_owner_with_a_team_cannot_delete_until_ownership_moves(client, team):
    r = client.delete("/auth/me", headers=team.h("owner"), json={"password": "secret12"})
    assert r.status_code == 409 and "Transfer ownership" in r.get_json()["error"]
    assert users_collection.find_one({"email": "owner@t.com"}) and workspaces_collection.count_documents({}) == 2
    client.post("/workspace/transfer", headers=team.h("owner"), json={"user_id": team.uid("manager")})
    assert client.delete("/auth/me", headers=team.h("owner"), json={"password": "secret12"}).status_code == 200   # now just an admin


def test_deleting_a_member_removes_them_but_keeps_the_team_intact(client, team):
    mid = team.uid("member")
    meeting = meetings_collection.insert_one({"title": "M", "workspace_id": team.ws, "organizer_id": team.uid("owner"), "attendee_ids": [mid, team.uid("member2")]}).inserted_id
    actions_collection.insert_one({"task": "T", "assignee_id": mid, "workspace_id": team.ws, "status": "Pending"})
    comments_collection.insert_one({"workspace_id": team.ws, "author_id": mid, "author_name": "Mia", "body": "hi", "object_type": "meeting", "object_id": str(meeting)})
    comments_collection.insert_one({"workspace_id": team.ws, "author_id": team.uid("owner"), "author_name": "Olivia", "body": "keep me", "object_type": "meeting", "object_id": str(meeting)})
    activity_collection.insert_one({"workspace_id": team.ws, "actor_id": mid, "actor_name": "Mia Member", "verb": "created"})
    notifications_collection.insert_one({"user_id": mid, "title": "x"})

    assert client.delete("/auth/me", headers=team.h("member"), json={"password": "secret12"}).status_code == 200

    assert users_collection.find_one({"email": "member@t.com"}) is None
    assert memberships_collection.find_one({"user_id": mid}) is None
    assert actions_collection.find_one({})["assignee_id"] is None and actions_collection.count_documents({}) == 1
    assert meetings_collection.find_one({})["attendee_ids"] == [team.uid("member2")]
    assert [c["body"] for c in comments_collection.find({})] == ["keep me"]
    assert activity_collection.find_one({})["actor_name"] == "Deleted user"
    assert notifications_collection.count_documents({"user_id": mid}) == 0
    assert login(client, "member@t.com", "secret12").status_code == 401
    assert client.get("/auth/me", headers=team.h("owner")).status_code == 200            # the team is untouched
    assert len(client.get("/workspace", headers=team.h("owner")).get_json()["members"]) == 4


def test_solo_owner_delete_wipes_their_whole_workspace_and_nothing_else(client, team):
    eve_ws = memberships_collection.find_one({"user_id": str(team.outsider["_id"])})["workspace_id"]
    meetings_collection.insert_one({"title": "Eves", "workspace_id": eve_ws, "organizer_id": str(team.outsider["_id"])})
    actions_collection.insert_one({"task": "Eves task", "workspace_id": eve_ws})
    assert client.delete("/auth/me", headers=team.h("outsider"), json={"password": "secret12"}).status_code == 200
    assert meetings_collection.count_documents({"workspace_id": eve_ws}) == 0 and actions_collection.count_documents({"workspace_id": eve_ws}) == 0
    assert workspaces_collection.count_documents({}) == 1 and memberships_collection.count_documents({"workspace_id": team.ws}) == 5   # other team intact


def test_deleted_users_old_token_stops_working(client, team):
    h = team.h("member")
    client.delete("/auth/me", headers=h, json={"password": "secret12"})
    assert client.get("/auth/me", headers=h).status_code == 401


# ============================ hardening ============================
def test_security_headers_on_every_response(client):
    r = client.get("/")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Referrer-Policy"] == "no-referrer" and r.headers["Cache-Control"] == "no-store"


def test_errors_are_clean_json(client):
    r = client.get("/definitely-not-a-route")
    assert r.status_code == 404 and r.get_json() == {"error": "Not found"}
    r = client.put("/")
    assert r.status_code == 405 and r.get_json() == {"error": "Method not allowed"}


def test_oversized_requests_are_refused(client, team):
    r = client.post("/meetings/process", headers=team.h("owner"), data="x" * (Config.MAX_REQUEST_BYTES + 10), content_type="application/json")
    assert r.status_code == 413 and r.get_json() == {"error": "Request is too large"}


def test_unexpected_crash_never_leaks_internals(client, team, monkeypatch):
    from routes import action_routes
    def boom(*a, **k): raise ValueError("INTERNAL-DB-PASSWORD-xyz /Users/secret/path.py")
    monkeypatch.setattr(action_routes, "workspace_members", boom)
    r = client.get("/actions", headers=team.h("owner"))
    assert r.status_code == 500 and r.get_json() == {"error": "Something went wrong on the server. Please try again."}
    assert "INTERNAL-DB-PASSWORD" not in r.get_data(as_text=True) and "Traceback" not in r.get_data(as_text=True)


def test_new_routes_need_the_right_auth(client):
    assert client.get("/auth/export").status_code == 401
    assert client.delete("/auth/me", json={"password": "x"}).status_code == 401
