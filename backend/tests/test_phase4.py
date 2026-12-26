from datetime import datetime, timedelta, timezone
import pytest
from config import Config
from database.db import meetings_collection, actions_collection, notifications_collection
from services import mailer
from utils import ics as icsutil
from utils.timeutil import iso, parse_when


def when(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


def schedule(client, team, who="manager", **over):
    body = {"title": "Sprint planning", "scheduled_at": when(days=1), "timezone": "Asia/Kolkata",
            "duration_min": 45, "meet_link": "https://meet.google.com/abc-defg-hij",
            "agenda": "Plan the sprint", "attendee_ids": [team.uid("member")]}
    body.update(over)
    return client.post("/meetings/schedule", headers=team.h(who), json=body)


@pytest.fixture()
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "ASYNC", False)
    monkeypatch.setattr(Config, "SMTP_USER", "me@gmail.com")
    monkeypatch.setattr(Config, "SMTP_APP_PASSWORD", "x" * 16)
    monkeypatch.setattr(mailer, "_deliver", lambda to, subject, body, attachments=(): sent.append((to, subject, body, attachments)))
    return sent


# ---------------- scheduling + permissions ----------------
@pytest.mark.parametrize("who,code", [("owner", 201), ("admin", 201), ("manager", 201), ("member", 403)])
def test_schedule_by_role(client, team, who, code):
    assert schedule(client, team, who).status_code == code


def test_schedule_stores_utc_and_defaults(client, team):
    day = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%d")
    r = schedule(client, team, scheduled_at=f"{day}T15:00:00+05:30")
    j = r.get_json()
    assert j["scheduled_at"] == f"{day}T09:30:00+00:00" and j["status"] == "scheduled"
    assert j["organizer_id"] == team.uid("manager") and j["duration_min"] == 45


@pytest.mark.parametrize("over,msg", [
    ({"scheduled_at": "2099-01-01T15:00:00"}, "timezone offset"),          # naive time is ambiguous: refused
    ({"scheduled_at": "not a date"}, "timezone offset"),
    ({"scheduled_at": when(days=-2)}, "past"),
    ({"scheduled_at": when(days=900)}, "far"),
    ({"duration_min": 2}, "Duration"), ({"duration_min": 9999}, "Duration"), ({"duration_min": "abc"}, "number"),
    ({"timezone": "Not A Zone!!"}, "timezone"),
    ({"meet_link": "javascript:alert(1)"}, "http"), ({"meet_link": "ftp://x.com/a"}, "http"),
    ({"meet_link": "https://x.com/a b"}, "http"), ({"meet_link": "data:text/html,hi"}, "http"),
    ({"agenda": "x" * 2001}, "long"),
    ({"title": "  "}, "title"),
    ({"attendee_ids": ["notamember"]}, "members"),
])
def test_schedule_validation(client, team, over, msg):
    r = schedule(client, team, **over)
    assert r.status_code == 400 and msg.lower() in r.get_json()["error"].lower()


def test_link_is_optional_and_https_accepted(client, team):
    assert schedule(client, team, meet_link="").status_code == 201
    assert schedule(client, team, meet_link="http://localhost:8080/room").status_code == 201


# ---------------- visibility ----------------
def test_member_sees_only_meetings_they_attend_in_upcoming_and_calendar(client, team):
    mine = schedule(client, team, title="Mine", attendee_ids=[team.uid("member")]).get_json()["_id"]
    schedule(client, team, title="Not mine", attendee_ids=[team.uid("member2")])
    up = client.get("/meetings/upcoming", headers=team.h("member")).get_json()
    assert [m["_id"] for m in up] == [mine]
    assert len(client.get("/meetings/upcoming", headers=team.h("manager")).get_json()) == 2
    q = {"from": when(days=-1), "to": when(days=10)}
    assert [m["_id"] for m in client.get("/meetings/calendar", headers=team.h("member"), query_string=q).get_json()] == [mine]
    assert client.get("/meetings/upcoming", headers=team.h("outsider")).get_json() == []


def test_member_cannot_reach_other_peoples_ics_or_cancel(client, team):
    other = schedule(client, team, attendee_ids=[team.uid("member2")]).get_json()["_id"]
    assert client.get(f"/meetings/{other}/ics", headers=team.h("member")).status_code == 404
    assert client.post(f"/meetings/{other}/cancel", headers=team.h("member")).status_code == 403


def test_calendar_range_is_validated(client, team):
    assert client.get("/meetings/calendar", headers=team.h("owner")).status_code == 400
    far = {"from": when(days=-1), "to": when(days=200)}
    assert client.get("/meetings/calendar", headers=team.h("owner"), query_string=far).status_code == 400


def test_old_meetings_are_treated_as_completed_and_not_upcoming(client, team):
    meetings_collection.insert_one({"title": "legacy", "workspace_id": team.ws, "organizer_id": team.uid("owner"), "attendee_ids": [], "notes": "n"})
    assert client.get("/meetings/upcoming", headers=team.h("owner")).get_json() == []
    assert client.get("/stats/overview", headers=team.h("owner")).get_json()["meetings"] == 1


def test_scheduled_and_cancelled_are_not_counted_in_stats(client, team):
    schedule(client, team)
    cid = schedule(client, team).get_json()["_id"]
    client.post(f"/meetings/{cid}/cancel", headers=team.h("manager"))
    assert client.get("/stats/overview", headers=team.h("owner")).get_json()["meetings"] == 0


# ---------------- notifications + email with calendar file ----------------
def test_attendee_gets_notification_and_email_with_ics(client, team, outbox):
    schedule(client, team)
    n = notifications_collection.find_one({"user_id": team.uid("member")})
    assert n["type"] == "meeting_scheduled" and "Join: https://meet.google.com" in n["body"]
    to, subject, body, attachments = outbox[0]
    assert to == "member@t.com" and "Sprint planning" in subject
    a = attachments[0]
    assert a["filename"] == "invite.ics" and a["mimetype"] == "text/calendar" and a["params"]["method"] == "REQUEST"
    assert b"METHOD:REQUEST" in a["content"] and b"SUMMARY:Sprint planning" in a["content"]
    assert notifications_collection.count_documents({"user_id": team.uid("manager")}) == 0   # organiser is not spammed


def test_reschedule_bumps_sequence_and_resends_only_when_something_changed(client, team, outbox):
    mid = schedule(client, team).get_json()["_id"]
    outbox.clear()
    new_time = when(days=2)
    assert client.patch(f"/meetings/{mid}", headers=team.h("manager"), json={"scheduled_at": new_time}).status_code == 200
    doc = meetings_collection.find_one({"title": "Sprint planning"})
    assert doc["ics_sequence"] == 1 and doc["scheduled_at"] == iso(parse_when(new_time))
    assert b"SEQUENCE:1" in outbox[0][3][0]["content"] and "updated" in outbox[0][1].lower()
    outbox.clear()
    client.patch(f"/meetings/{mid}", headers=team.h("manager"), json={"tags": ["x"]})     # unrelated edit
    assert outbox == []


def test_cannot_move_a_meeting_into_the_past_or_reschedule_a_finished_one(client, team):
    mid = schedule(client, team).get_json()["_id"]
    assert client.patch(f"/meetings/{mid}", headers=team.h("owner"), json={"scheduled_at": when(days=-3)}).status_code == 400
    done = meetings_collection.insert_one({"title": "d", "workspace_id": team.ws, "organizer_id": team.uid("owner"), "attendee_ids": [], "status": "completed", "notes": "n"}).inserted_id
    assert client.patch(f"/meetings/{done}", headers=team.h("owner"), json={"scheduled_at": when(days=1)}).status_code == 400


def test_member_cannot_reschedule(client, team):
    mid = schedule(client, team).get_json()["_id"]
    assert client.patch(f"/meetings/{mid}", headers=team.h("member"), json={"scheduled_at": when(days=2)}).status_code == 403


def test_cancel_sends_cancel_ics_and_is_one_way(client, team, outbox):
    mid = schedule(client, team).get_json()["_id"]
    outbox.clear()
    assert client.post(f"/meetings/{mid}/cancel", headers=team.h("manager")).status_code == 200
    c = outbox[0][3][0]["content"]
    assert b"METHOD:CANCEL" in c and b"STATUS:CANCELLED" in c and b"SEQUENCE:1" in c
    assert client.post(f"/meetings/{mid}/cancel", headers=team.h("manager")).status_code == 400
    assert client.get("/meetings/upcoming", headers=team.h("manager")).get_json() == []


# ---------------- after the meeting ----------------
def test_notes_run_ai_and_complete_the_meeting(client, team):
    mid = schedule(client, team).get_json()["_id"]
    r = client.post(f"/meetings/{mid}/notes", headers=team.h("manager"), json={"notes": "We agreed to launch."})
    assert r.status_code == 200 and r.get_json()["summary"]
    doc = meetings_collection.find_one({"title": "Sprint planning"})
    assert doc["status"] == "completed" and doc["notes"] and doc["summary"]
    assert actions_collection.count_documents({"meeting_id": mid}) == 2
    # second time is refused, and members cannot do it at all
    assert client.post(f"/meetings/{mid}/notes", headers=team.h("manager"), json={"notes": "again"}).status_code == 400
    mid2 = schedule(client, team).get_json()["_id"]
    assert client.post(f"/meetings/{mid2}/notes", headers=team.h("member"), json={"notes": "x"}).status_code == 403
    assert client.post(f"/meetings/{mid2}/notes", headers=team.h("manager"), json={"notes": "  "}).status_code == 400


def test_no_ai_calls_on_a_meeting_without_notes(client, team):
    mid = schedule(client, team).get_json()["_id"]
    assert client.post(f"/meetings/{mid}/regenerate", headers=team.h("manager")).status_code == 400
    assert client.post(f"/meetings/{mid}/ask", headers=team.h("manager"), json={"question": "?"}).status_code == 400


# ---------------- reminders ----------------
def test_meeting_reminder_once_inside_the_hour(client, team, monkeypatch):
    monkeypatch.setattr(Config, "CRON_SECRET", "s3cret-s3cret")
    H = {"X-Cron-Secret": "s3cret-s3cret"}
    schedule(client, team, scheduled_at=when(minutes=30))
    schedule(client, team, scheduled_at=when(days=3), title="later")
    assert client.post("/jobs/reminders", headers=H).get_json()["meeting_soon"] == 1
    assert client.post("/jobs/reminders", headers=H).get_json()["meeting_soon"] == 0
    kinds = [n["type"] for n in notifications_collection.find({"type": "meeting_soon"})]
    assert len(kinds) == 2    # organiser + one attendee


# ---------------- ics file itself ----------------
def _meeting(**o):
    m = {"_id": "abc123", "title": "Plan", "scheduled_at": "2026-12-01T09:30:00+00:00", "duration_min": 45,
         "meet_link": "https://meet.google.com/x", "agenda": "a", "ics_sequence": 2, "status": "scheduled"}
    m.update(o)
    return m


def test_ics_is_wellformed():
    org = {"name": "Maya M", "email": "maya@t.com"}
    data = icsutil.build_ics(_meeting(), org, [{"name": "Mia", "email": "mia@t.com"}], "REQUEST").decode()
    assert data.startswith("BEGIN:VCALENDAR\r\n") and data.endswith("END:VCALENDAR\r\n")
    for needle in ["UID:abc123@ai-meeting-tracker", "DTSTART:20261201T093000Z", "DTEND:20261201T101500Z", "SEQUENCE:2",
                   "STATUS:CONFIRMED", "ORGANIZER;CN=\"Maya M\":mailto:maya@t.com", "ATTENDEE;CN=\"Mia\"", "LOCATION:https://meet.google.com/x"]:
        assert needle in data, needle
    assert "\n" not in data.replace("\r\n", "")


def test_ics_escapes_and_blocks_injection():
    evil = _meeting(title="Hi, you; there\nEND:VEVENT\nBEGIN:VEVENT\nSUMMARY:pwned")
    data = icsutil.build_ics(evil, method="PUBLISH").decode()
    lines = data.replace("\r\n ", "").split("\r\n")          # unfold, then look at REAL lines
    assert lines.count("BEGIN:VEVENT") == 1 and lines.count("END:VEVENT") == 1
    assert not any(l.startswith("SUMMARY:pwned") for l in lines)  # the injected property stayed inside the text
    assert r"SUMMARY:Hi\, you\; there\nEND:VEVENT" in data and "ORGANIZER" not in data


def test_ics_folds_long_and_unicode_lines_without_breaking_characters():
    data = icsutil.build_ics(_meeting(title="नमस्ते " * 40, agenda="é" * 200), method="PUBLISH")
    for line in data.split(b"\r\n"):
        assert len(line) <= 75
    assert "नमस्ते".encode() in data.replace(b"\r\n ", b"")   # unfolded text is intact (no cut characters)
    data.decode("utf-8")


def test_download_ics_endpoint(client, team):
    mid = schedule(client, team).get_json()["_id"]
    r = client.get(f"/meetings/{mid}/ics", headers=team.h("member"))
    assert r.status_code == 200 and r.mimetype == "text/calendar" and b"METHOD:PUBLISH" in r.data
    assert ".ics" in r.headers["Content-Disposition"]
    notes_only = meetings_collection.insert_one({"title": "n", "workspace_id": team.ws, "organizer_id": team.uid("owner"), "attendee_ids": [], "notes": "x"}).inserted_id
    assert client.get(f"/meetings/{notes_only}/ics", headers=team.h("owner")).status_code == 400


def test_smtp_attaches_ics_with_calendar_method(monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): pass
        def login(self, *a): pass
        def send_message(self, msg): captured["msg"] = msg

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(Config, "SMTP_USER", "me@gmail.com")
    monkeypatch.setattr(Config, "SMTP_APP_PASSWORD", "pw")
    att = [{"filename": "invite.ics", "content": b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", "mimetype": "text/calendar",
            "params": {"method": "REQUEST", "charset": "utf-8"}}]
    mailer._send_smtp("to@x.com", "S", "body", att)
    part = [p for p in captured["msg"].iter_attachments()][0]
    assert part.get_content_type() == "text/calendar" and part.get_param("method") == "REQUEST"
    assert part.get_filename() == "invite.ics"


def test_new_routes_require_login(client):
    for method, path in [("get", "/meetings/upcoming"), ("get", "/meetings/calendar"), ("post", "/meetings/schedule")]:
        assert getattr(client, method)(path).status_code == 401
