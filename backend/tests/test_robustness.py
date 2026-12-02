"""Wrong-shaped input must give a clean 4xx, never a 500 (found by sending every field every wrong type)."""
import pytest
from datetime import datetime, timedelta, timezone
from database import db as dbm

WEIRD = [123, -1, True, [], ["a"], {"a": 1}, {"$ne": None}]


def _meeting(client, team, **extra):
    r = client.post("/meetings/create", json={"title": "Done one", "notes": "We decided X.", **extra}, headers=team.h("owner"))
    return r.get_json()["_id"]


# ---- the body itself is not an object ------------------------------------

@pytest.mark.parametrize("body", ['"text"', "5", "[1,2]", "null", "true"])
@pytest.mark.parametrize("method,url,auth", [
    ("post", "/auth/register", False), ("post", "/auth/login", False), ("post", "/auth/forgot", False),
    ("post", "/auth/reset", False), ("post", "/auth/verify", False), ("post", "/auth/login/2fa", False),
    ("post", "/auth/google", False), ("post", "/auth/password", True), ("patch", "/auth/me", True),
    ("post", "/auth/2fa/setup", True), ("post", "/auth/2fa/disable", True),
    ("post", "/meetings/create", True), ("post", "/meetings/process", True), ("post", "/meetings/schedule", True),
    ("post", "/actions", True), ("post", "/comments", True), ("post", "/workspace/invites", True),
    ("post", "/workspace/invites/accept", True), ("patch", "/workspace", True), ("post", "/workspace/transfer", True),
    ("post", "/ai/ask", True),
])
def test_non_object_body_is_a_400_not_a_500(client, team, method, url, auth, body):
    r = getattr(client, method)(url, data=body, content_type="application/json", headers=team.h("owner") if auth else {})
    assert r.status_code < 500


def test_non_object_body_on_meeting_routes_with_an_id(client, team):
    mid = _meeting(client, team)
    for method, url in [("patch", f"/meetings/{mid}"), ("post", f"/meetings/{mid}/ask"), ("post", f"/meetings/{mid}/cancel"),
                        ("post", f"/meetings/{mid}/rsvp"), ("post", f"/meetings/{mid}/notes")]:
        for body in ('"x"', "5", "[1]"):
            r = getattr(client, method)(url, data=body, content_type="application/json", headers=team.h("owner"))
            assert r.status_code < 500, (url, body)


# ---- text fields that are not text ---------------------------------------

@pytest.mark.parametrize("v", WEIRD)
def test_text_fields_of_the_wrong_type(client, team, v):
    h = team.h("owner")
    for url, field in [("/auth/register", "name"), ("/auth/register", "email"), ("/auth/login", "email"), ("/auth/forgot", "email"),
                       ("/auth/reset", "token"), ("/auth/verify", "token"), ("/meetings/process", "notes"),
                       ("/meetings/schedule", "title"), ("/actions", "task"), ("/workspace/invites", "email"),
                       ("/workspace/invites/accept", "token"), ("/ai/ask", "question")]:
        base = {"name": "N N", "email": "a@b.com", "password": "secret12", "notes": "n", "title": "T",
                "task": "t", "token": "x", "question": "q", "scheduled_at": "2030-01-01T10:00:00+00:00"}
        r = client.post(url, json={**base, field: v}, headers=h)
        assert r.status_code < 500, (url, field, v)


@pytest.mark.parametrize("v", WEIRD)
def test_password_fields_of_the_wrong_type(client, team, v):
    h = team.h("owner")
    for url, field in [("/auth/password", "new_password"), ("/auth/password", "current_password"),
                       ("/auth/reset", "new_password"), ("/auth/2fa/setup", "password"),
                       ("/auth/2fa/disable", "password"), ("/auth/2fa/recovery-codes", "password"),
                       ("/auth/register", "password"), ("/auth/login", "password")]:
        r = client.post(url, json={"email": "owner@t.com", "name": "N N", "token": "x", "password": "secret12",
                                   "current_password": "secret12", "new_password": "secret12", field: v}, headers=h)
        assert r.status_code < 500, (url, field, v)


# ---- passwords longer than bcrypt can use (72 bytes) ---------------------

LONG = "x" * 80


def test_long_password_is_refused_when_set_and_never_matches_when_tried(client, team):
    r = client.post("/auth/register", json={"name": "Lo Ng", "email": "long@t.com", "password": LONG})
    assert r.status_code == 400 and "too long" in r.get_json()["error"]
    assert client.post("/auth/login", json={"email": "owner@t.com", "password": LONG}).status_code == 401
    r = client.post("/auth/password", json={"current_password": "secret12", "new_password": LONG}, headers=team.h("owner"))
    assert r.status_code == 400 and "too long" in r.get_json()["error"]
    r = client.post("/auth/password", json={"current_password": LONG, "new_password": "secret99"}, headers=team.h("owner"))
    assert r.status_code == 401


def test_multibyte_password_counts_bytes_not_letters(client):
    ok = "é" * 36          # 72 bytes
    over = "é" * 37         # 74 bytes
    assert client.post("/auth/register", json={"name": "A B", "email": "m1@t.com", "password": ok}).status_code == 200
    assert client.post("/auth/register", json={"name": "A B", "email": "m2@t.com", "password": over}).status_code == 400
    assert client.post("/auth/login", json={"email": "m1@t.com", "password": ok}).status_code == 200


def test_password_of_exactly_72_bytes_still_works(client):
    p = "p" * 72
    assert client.post("/auth/register", json={"name": "A B", "email": "p72@t.com", "password": p}).status_code == 200
    assert client.post("/auth/login", json={"email": "p72@t.com", "password": p}).status_code == 200


# ---- meetings: edited fields must stay text ------------------------------

@pytest.mark.parametrize("field", ["title", "type", "notes", "summary"])
@pytest.mark.parametrize("v", [123, ["a"], {"a": 1}, True])
def test_patch_meeting_text_fields_must_be_text(client, team, field, v):
    mid = _meeting(client, team)
    r = client.patch(f"/meetings/{mid}", json={field: v}, headers=team.h("owner"))
    assert r.status_code == 400 and "must be text" in r.get_json()["error"]
    # and nothing was stored, so asking about the meeting still works
    assert client.post(f"/meetings/{mid}/ask", json={"question": "who?"}, headers=team.h("owner")).status_code == 200


def test_patch_meeting_text_length_limits(client, team):
    mid = _meeting(client, team)
    assert client.patch(f"/meetings/{mid}", json={"title": "t" * 301}, headers=team.h("owner")).status_code == 400
    assert client.patch(f"/meetings/{mid}", json={"title": "t" * 300}, headers=team.h("owner")).status_code == 200


def test_create_meeting_type_and_title_must_be_text(client, team):
    for body in ({"title": 123, "notes": "n"}, {"title": ["a"], "notes": "n"}, {"title": "T", "notes": {"a": 1}}):
        assert client.post("/meetings/create", json=body, headers=team.h("owner")).status_code == 400
    mid = client.post("/meetings/create", json={"title": "T", "notes": "n", "type": ["x"]}, headers=team.h("owner")).get_json()["_id"]
    got = client.get(f"/meetings/{mid}", headers=team.h("owner")).get_json()
    assert got["type"] is None


# ---- actions -------------------------------------------------------------

@pytest.mark.parametrize("v", [["a"], {"a": 1}, {"$ne": None}, 123])
def test_action_assignee_of_wrong_type_is_a_400(client, team, v):
    r = client.post("/actions", json={"task": "t", "assignee_id": v}, headers=team.h("owner"))
    assert r.status_code == 400
    mid = _meeting(client, team)
    aid = client.post("/actions", json={"task": "t", "meeting_id": mid}, headers=team.h("owner")).get_json()["_id"]
    assert client.patch(f"/actions/{aid}", json={"assignee_id": v}, headers=team.h("owner")).status_code == 400


@pytest.mark.parametrize("field,v", [("deadline", {"a": 1}), ("deadline", ["x"]), ("owner", ["x"]), ("task", ["x"]), ("deadline", "d" * 61)])
def test_action_text_fields_must_be_text(client, team, field, v):
    r = client.post("/actions", json={"task": "t", **{field: v}}, headers=team.h("owner"))
    assert r.status_code == 400
    # the action list must keep working
    assert client.get("/actions", headers=team.h("owner")).status_code == 200


def test_action_null_owner_and_deadline_are_fine(client, team):
    r = client.post("/actions", json={"task": "t", "owner": None, "deadline": None}, headers=team.h("owner"))
    assert r.status_code == 201 and r.get_json()["deadline"] == ""


def test_action_cannot_point_at_a_meeting_of_another_workspace_or_a_made_up_id(client, team):
    other = client.post("/meetings/create", json={"title": "Eve's", "notes": "n"}, headers=team.h("outsider")).get_json()["_id"]
    assert client.post("/actions", json={"task": "t", "meeting_id": other}, headers=team.h("owner")).status_code == 404
    assert client.post("/actions", json={"task": "t", "meeting_id": "nope"}, headers=team.h("owner")).status_code == 404
    assert client.post("/actions", json={"task": "t", "meeting_id": ["x"]}, headers=team.h("owner")).status_code == 404
    mine = _meeting(client, team)
    assert client.post("/actions", json={"task": "t", "meeting_id": mine}, headers=team.h("owner")).status_code == 201


# ---- roles and mentions --------------------------------------------------

@pytest.mark.parametrize("v", [["a"], {"a": 1}, 123, True])
def test_role_of_wrong_type_is_refused(client, team, v):
    assert client.patch(f"/workspace/members/{team.uid('member')}", json={"role": v}, headers=team.h("owner")).status_code == 403
    assert client.post("/workspace/invites", json={"email": "new@t.com", "role": v}, headers=team.h("owner")).status_code == 403


@pytest.mark.parametrize("v", [123, True, {"a": 1}, "abc", None])
def test_mentions_of_wrong_type_are_ignored(client, team, v):
    mid = _meeting(client, team)
    r = client.post("/comments", json={"object_type": "meeting", "object_id": mid, "body": "hello", "mentions": v}, headers=team.h("owner"))
    assert r.status_code == 201 and r.get_json()["mentions"] == []
