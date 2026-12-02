from datetime import date, timedelta
import pytest
from config import Config
from database.db import (
    actions_collection, meetings_collection, notifications_collection, users_collection,
    invites_collection, activity_collection,
)
from services import mailer


@pytest.fixture()
def outbox(monkeypatch):
    """Pretend email is configured and capture what would be sent (no network)."""
    sent = []
    monkeypatch.setattr(mailer, "ASYNC", False)
    monkeypatch.setattr(Config, "SMTP_USER", "me@gmail.com")
    monkeypatch.setattr(Config, "SMTP_APP_PASSWORD", "x" * 16)
    monkeypatch.setattr(Config, "BREVO_API_KEY", None)
    monkeypatch.setattr(mailer, "_deliver", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


def _task(team, assignee=None, deadline="", status="Pending", created_by="manager"):
    r = actions_collection.insert_one({
        "task": "Ship it", "owner": "", "assignee_id": team.uid(assignee) if assignee else None,
        "priority": "Medium", "deadline": deadline, "status": status, "workspace_id": team.ws,
        "created_by": team.uid(created_by),
    })
    return str(r.inserted_id)


def _notes(uid):
    return list(notifications_collection.find({"user_id": uid}))


# ---------------- email ----------------
def test_email_disabled_by_default_invite_still_works(client, team):
    r = client.post("/workspace/invites", headers=team.h("owner"), json={"email": "n@x.com", "role": "member"})
    assert r.status_code == 201
    j = r.get_json()
    assert j["email_enabled"] is False and j["email_status"] == "disabled" and "invite_url" in j


def test_invite_email_sent_and_marked_sent(client, team, outbox):
    r = client.post("/workspace/invites", headers=team.h("owner"), json={"email": "n@x.com", "role": "member"})
    assert r.status_code == 201 and r.get_json()["email_enabled"] is True
    to, subject, body = outbox[0]
    assert to == "n@x.com" and "Olivia Owner" in subject
    assert r.get_json()["invite_url"] in body and "n@x.com" in body
    assert invites_collection.find_one({"email": "n@x.com"})["email_status"] == "sent"


def test_email_failure_does_not_break_invite(client, team, outbox, monkeypatch):
    def boom(*a): raise RuntimeError("smtp down")
    monkeypatch.setattr(mailer, "_deliver", boom)
    r = client.post("/workspace/invites", headers=team.h("owner"), json={"email": "n@x.com"})
    assert r.status_code == 201
    assert invites_collection.find_one({"email": "n@x.com"})["email_status"] == "failed"


def test_header_injection_is_neutralised(client, team, outbox):
    users_collection.update_one({"email": "owner@t.com"}, {"$set": {"name": "Evil\r\nBcc: spy@x.com"}})
    client.post("/workspace/invites", headers=team.h("owner"), json={"email": "n@x.com"})
    subject = outbox[0][1]
    assert "\n" not in subject and "\r" not in subject


def test_smtp_backend_builds_a_clean_message(monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None): captured["host"] = (host, port)
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): captured["tls"] = True
        def login(self, u, p): captured["login"] = (u, p)
        def send_message(self, msg): captured["msg"] = msg

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(Config, "SMTP_USER", "me@gmail.com")
    monkeypatch.setattr(Config, "SMTP_APP_PASSWORD", "pw")
    monkeypatch.setattr(Config, "MAIL_FROM", "me@gmail.com")
    mailer._send_smtp("to@x.com", "Hi\r\nBcc: z@z.com", "body")
    assert captured["tls"] and captured["login"] == ("me@gmail.com", "pw")
    assert captured["msg"]["To"] == "to@x.com" and "\n" not in captured["msg"]["Subject"]


# ---------------- notifications ----------------
def test_assigning_a_task_notifies_the_assignee_by_app_and_email(client, team, outbox):
    r = client.post("/actions", headers=team.h("manager"), json={"task": "Fix bug", "assignee_id": team.uid("member")})
    assert r.status_code == 201
    n = _notes(team.uid("member"))
    assert len(n) == 1 and n[0]["type"] == "task_assigned" and n[0]["read"] is False
    assert outbox[0][0] == "member@t.com" and "Fix bug" in outbox[0][2]


def test_no_notification_when_assigning_to_yourself(client, team, outbox):
    client.post("/actions", headers=team.h("manager"), json={"task": "Mine", "assignee_id": team.uid("manager")})
    assert _notes(team.uid("manager")) == [] and outbox == []


def test_email_preference_off_keeps_in_app_but_skips_email(client, team, outbox):
    r = client.patch("/auth/me", headers=team.h("member"), json={"email_notifications": False})
    assert r.status_code == 200
    assert client.get("/auth/me", headers=team.h("member")).get_json()["email_notifications"] is False
    client.post("/actions", headers=team.h("manager"), json={"task": "T", "assignee_id": team.uid("member")})
    assert len(_notes(team.uid("member"))) == 1 and outbox == []


def test_reassign_notifies_only_the_new_assignee(client, team):
    a = _task(team, assignee="member")
    client.patch(f"/actions/{a}", headers=team.h("manager"), json={"assignee_id": team.uid("member2")})
    assert len(_notes(team.uid("member2"))) == 1 and _notes(team.uid("member")) == []


def test_member_done_notifies_creator_and_reopen_notifies_assignee(client, team):
    a = _task(team, assignee="member", created_by="manager")
    client.patch(f"/actions/{a}", headers=team.h("member"), json={"status": "Done"})
    n = _notes(team.uid("manager"))
    assert len(n) == 1 and n[0]["type"] == "task_done"
    client.patch(f"/actions/{a}", headers=team.h("manager"), json={"status": "In Progress"})
    assert [x["type"] for x in _notes(team.uid("member"))] == ["task_reopened"]


def test_ai_auto_assignment_notifies_the_member(client, team):
    client.post("/meetings/process", headers=team.h("manager"), json={"title": "T", "notes": "x"})
    assert [x["type"] for x in _notes(team.uid("member"))] == ["task_assigned"]  # "Mia Member" matched exactly


def test_attendee_notified_once_even_if_list_is_saved_again(client, team):
    m = meetings_collection.insert_one({"title": "Sync", "workspace_id": team.ws, "organizer_id": team.uid("owner"), "attendee_ids": []})
    mid = str(m.inserted_id)
    body = {"attendee_ids": [team.uid("member")]}
    client.patch(f"/meetings/{mid}", headers=team.h("owner"), json=body)
    client.patch(f"/meetings/{mid}", headers=team.h("owner"), json=body)
    assert [x["type"] for x in _notes(team.uid("member"))] == ["meeting_added"]


def test_role_change_notifies_the_person(client, team):
    client.patch(f"/workspace/members/{team.uid('member')}", headers=team.h("owner"), json={"role": "manager"})
    assert [x["type"] for x in _notes(team.uid("member"))] == ["role_changed"]


def test_notification_api_is_private_to_each_user(client, team):
    client.post("/actions", headers=team.h("manager"), json={"task": "T", "assignee_id": team.uid("member")})
    mine = client.get("/notifications", headers=team.h("member")).get_json()
    assert mine["unread"] == 1 and len(mine["items"]) == 1
    nid = mine["items"][0]["_id"]
    assert "user_id" not in mine["items"][0]
    assert client.get("/notifications", headers=team.h("member2")).get_json() == {"items": [], "unread": 0}
    assert client.post(f"/notifications/{nid}/read", headers=team.h("member2")).status_code == 404
    assert client.post(f"/notifications/{nid}/read", headers=team.h("member")).status_code == 200
    assert client.get("/notifications", headers=team.h("member")).get_json()["unread"] == 0


def test_mark_all_read(client, team):
    for _ in range(3):
        client.post("/actions", headers=team.h("manager"), json={"task": "T", "assignee_id": team.uid("member")})
    assert client.get("/notifications", headers=team.h("member")).get_json()["unread"] == 3
    client.post("/notifications/read-all", headers=team.h("member"))
    assert client.get("/notifications", headers=team.h("member")).get_json()["unread"] == 0


# ---------------- activity screen ----------------
def test_activity_is_for_managers_and_up_and_has_readable_labels(client, team):
    a = client.post("/actions", headers=team.h("manager"), json={"task": "Fix bug", "assignee_id": team.uid("member")}).get_json()["_id"]
    client.patch(f"/actions/{a}", headers=team.h("member"), json={"status": "Done"})
    assert client.get("/activity", headers=team.h("member")).status_code == 403
    rows = client.get("/activity", headers=team.h("manager")).get_json()
    assert [r["verb"] for r in rows][:2] == ["status_changed", "created"]
    assert rows[0]["label"] == "Fix bug" and rows[0]["actor_name"] == "Mia Member"
    assert "workspace_id" not in rows[0]
    assert client.get("/activity", headers=team.h("outsider")).get_json() == []  # other workspace sees nothing


# ---------------- My Tasks ----------------
def test_mine_filter_and_due_in_days(client, team):
    soon = (date.today() + timedelta(days=2)).isoformat()
    _task(team, assignee="manager", deadline=soon); _task(team, assignee="member"); _task(team)
    all_ = client.get("/actions", headers=team.h("manager")).get_json()
    mine = client.get("/actions?mine=1", headers=team.h("manager")).get_json()
    assert len(all_) == 3 and len(mine) == 1
    assert mine[0]["due_in_days"] == 2 and mine[0]["assignee_id"] == team.uid("manager")
    assert all_[0]["due_in_days"] is None or isinstance(all_[0]["due_in_days"], int)


# ---------------- reminders ----------------
def test_reminders_disabled_without_secret(client):
    assert client.post("/jobs/reminders").status_code == 404


def test_reminders_need_the_secret(client, monkeypatch):
    monkeypatch.setattr(Config, "CRON_SECRET", "s3cret-s3cret")
    assert client.post("/jobs/reminders").status_code == 401
    assert client.post("/jobs/reminders", headers={"X-Cron-Secret": "wrong"}).status_code == 401
    assert client.post("/jobs/reminders", headers={"X-Cron-Secret": "s3cret-s3cret"}).status_code == 200


def test_reminders_sent_once_per_deadline(client, team, monkeypatch):
    monkeypatch.setattr(Config, "CRON_SECRET", "s3cret-s3cret")
    H = {"X-Cron-Secret": "s3cret-s3cret"}
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    far = (date.today() + timedelta(days=30)).isoformat()
    due = _task(team, assignee="member", deadline=tomorrow)
    _task(team, assignee="member2", deadline=yesterday)
    _task(team, assignee="member", deadline=far)                      # too far: no reminder
    _task(team, assignee="member", deadline=yesterday, status="Done")  # done: no reminder
    _task(team, deadline=yesterday)                                    # unassigned: nobody to remind
    assert client.post("/jobs/reminders", headers=H).get_json() == {"due_soon": 1, "overdue": 1, "meeting_soon": 0}
    assert client.post("/jobs/reminders", headers=H).get_json() == {"due_soon": 0, "overdue": 0, "meeting_soon": 0}  # no spam
    # moving the deadline makes the task eligible again
    actions_collection.update_one({"_id": __import__("bson").ObjectId(due)}, {"$set": {"deadline": date.today().isoformat()}})
    assert client.post("/jobs/reminders", headers=H).get_json()["due_soon"] == 1


def test_new_routes_require_login(client):
    for path in ["/notifications", "/activity"]:
        assert client.get(path).status_code == 401
    assert client.post("/notifications/read-all").status_code == 401
