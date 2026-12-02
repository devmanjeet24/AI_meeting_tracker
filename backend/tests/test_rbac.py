"""Table-driven permission tests: role x action. This is the safety net for RBAC."""
import pytest
from database.db import meetings_collection, actions_collection

ALL = ["owner", "admin", "manager", "member", "outsider"]


def _meeting(team, attendees=(), organizer="owner"):
    r = meetings_collection.insert_one({
        "title": "M", "notes": "n", "workspace_id": team.ws, "organizer_id": team.uid(organizer),
        "attendee_ids": [team.uid(a) for a in attendees], "created_at": "2026-11-30T00:00:00+00:00",
        "participants": [], "tags": [],
    })
    return str(r.inserted_id)


def _action(team, assignee=None, status="Pending", meeting_id=None):
    r = actions_collection.insert_one({
        "task": "T", "owner": "", "assignee_id": team.uid(assignee) if assignee else None, "priority": "Medium",
        "deadline": "", "status": status, "workspace_id": team.ws, "meeting_id": meeting_id,
    })
    return str(r.inserted_id)


# ---- create meeting (notes + AI): manager and above only ----
@pytest.mark.parametrize("who,code", [("owner", 200), ("admin", 200), ("manager", 200), ("member", 403)])
def test_create_meeting_by_role(client, team, who, code):
    r = client.post("/meetings/process", headers=team.h(who), json={"title": "T", "notes": "x"})
    assert r.status_code == code


# ---- create / delete actions: manager and above ----
@pytest.mark.parametrize("who,code", [("owner", 201), ("admin", 201), ("manager", 201), ("member", 403)])
def test_create_action_by_role(client, team, who, code):
    assert client.post("/actions", headers=team.h(who), json={"task": "x"}).status_code == code


@pytest.mark.parametrize("who,code", [("owner", 200), ("admin", 200), ("manager", 200), ("member", 403)])
def test_delete_action_by_role(client, team, who, code):
    a = _action(team, assignee="member")
    assert client.delete(f"/actions/{a}", headers=team.h(who)).status_code == code


@pytest.mark.parametrize("who,code", [("owner", 200), ("admin", 200), ("manager", 200), ("member", 403)])
def test_delete_meeting_by_role(client, team, who, code):
    m = _meeting(team, attendees=["member"])
    assert client.delete(f"/meetings/{m}", headers=team.h(who)).status_code == code


# ---- member status rules (the core of the feature) ----
def test_member_can_update_status_of_own_task_including_done(client, team):
    a = _action(team, assignee="member")
    h = team.h("member")
    assert client.patch(f"/actions/{a}", headers=h, json={"status": "In Progress"}).status_code == 200
    assert client.patch(f"/actions/{a}", headers=h, json={"status": "Done"}).status_code == 200
    doc = actions_collection.find_one({"workspace_id": team.ws})
    assert doc["status"] == "Done" and "completed_at" in doc


def test_member_cannot_touch_someone_elses_task(client, team):
    a = _action(team, assignee="member2")
    r = client.patch(f"/actions/{a}", headers=team.h("member"), json={"status": "Done"})
    assert r.status_code == 404  # looks nonexistent: does not even reveal it exists


def test_member_cannot_edit_other_fields_or_reassign(client, team):
    a = _action(team, assignee="member")
    h = team.h("member")
    for body in [{"task": "hacked"}, {"deadline": "2030-01-01"}, {"priority": "High"},
                 {"assignee_id": team.uid("member2")}, {"status": "Done", "task": "x"}]:
        assert client.patch(f"/actions/{a}", headers=h, json=body).status_code == 403, body


def test_member_cannot_reopen_done_task_but_manager_can(client, team):
    a = _action(team, assignee="member", status="Done")
    assert client.patch(f"/actions/{a}", headers=team.h("member"), json={"status": "In Progress"}).status_code == 403
    assert client.patch(f"/actions/{a}", headers=team.h("manager"), json={"status": "In Progress"}).status_code == 200
    assert "completed_at" not in actions_collection.find_one({"workspace_id": team.ws})


@pytest.mark.parametrize("who", ["owner", "admin", "manager"])
def test_manager_up_can_assign_and_edit(client, team, who):
    a = _action(team)
    r = client.patch(f"/actions/{a}", headers=team.h(who),
                     json={"assignee_id": team.uid("member"), "deadline": "2026-12-20", "priority": "High"})
    assert r.status_code == 200
    doc = actions_collection.find_one({"workspace_id": team.ws})
    assert doc["assignee_id"] == team.uid("member") and doc["owner"] == "Mia Member"


def test_cannot_assign_to_non_member(client, team):
    a = _action(team)
    r = client.patch(f"/actions/{a}", headers=team.h("owner"), json={"assignee_id": str(team.outsider["_id"])})
    assert r.status_code == 400


# ---- visibility ----
def test_member_sees_only_own_tasks(client, team):
    _action(team, assignee="member"); _action(team, assignee="member2"); _action(team)
    mine = client.get("/actions", headers=team.h("member")).get_json()
    assert len(mine) == 1 and mine[0]["assignee_id"] == team.uid("member")
    assert len(client.get("/actions", headers=team.h("manager")).get_json()) == 3


def test_member_sees_only_attended_meetings(client, team):
    a = _meeting(team, attendees=["member"]); b = _meeting(team, attendees=["member2"]); c = _meeting(team)
    ids = {m["_id"] for m in client.get("/meetings", headers=team.h("member")).get_json()}
    assert ids == {a}
    assert client.get(f"/meetings/{b}", headers=team.h("member")).status_code == 404
    assert client.get(f"/meetings/{c}", headers=team.h("member")).status_code == 404
    assert client.get(f"/meetings/{a}", headers=team.h("member")).status_code == 200
    assert len(client.get("/meetings", headers=team.h("manager")).get_json()) == 3


def test_search_cannot_bypass_visibility(client, team):
    _meeting(team, attendees=["member2"])
    r = client.get("/meetings", headers=team.h("member"), query_string={"q": "M"}).get_json()
    assert r == []
    assert client.get("/meetings/search", headers=team.h("member"), query_string={"q": "M"}).get_json() == []


def test_member_cannot_ask_ai_or_export_unattended_meeting(client, team):
    m = _meeting(team, attendees=["member2"])
    h = team.h("member")
    assert client.post(f"/meetings/{m}/ask", headers=h, json={"question": "q"}).status_code == 404
    assert client.get(f"/meetings/{m}/export", headers=h).status_code == 404
    assert client.post(f"/meetings/{m}/regenerate", headers=h).status_code == 403


def test_member_can_ask_ai_on_attended_meeting(client, team):
    m = _meeting(team, attendees=["member"])
    r = client.post(f"/meetings/{m}/ask", headers=team.h("member"), json={"question": "who?"})
    assert r.status_code == 200 and r.get_json()["answer"]


def test_member_cannot_edit_meeting(client, team):
    m = _meeting(team, attendees=["member"])
    assert client.patch(f"/meetings/{m}", headers=team.h("member"), json={"title": "x"}).status_code == 403


def test_stats_are_scoped(client, team):
    _action(team, assignee="member"); _action(team, assignee="member2")
    assert client.get("/stats/overview", headers=team.h("member")).get_json()["actions"] == 1
    assert client.get("/stats/overview", headers=team.h("owner")).get_json()["actions"] == 2


def test_task_list_hides_meeting_link_when_not_attending(client, team):
    m = _meeting(team, attendees=["member2"])
    _action(team, assignee="member", meeting_id=m)
    a = client.get("/actions", headers=team.h("member")).get_json()[0]
    assert a["meeting_accessible"] is False and a["meeting_title"] == "M"


# ---- cross-workspace isolation (the classic IDOR bug) ----
def test_other_workspace_cannot_read_or_modify_anything(client, team):
    m = _meeting(team); a = _action(team, assignee="member")
    h = team.h("outsider")
    assert client.get("/meetings", headers=h).get_json() == []
    assert client.get("/actions", headers=h).get_json() == []
    assert client.get(f"/meetings/{m}", headers=h).status_code == 404
    assert client.patch(f"/meetings/{m}", headers=h, json={"title": "x"}).status_code == 404
    assert client.delete(f"/meetings/{m}", headers=h).status_code == 404
    assert client.patch(f"/actions/{a}", headers=h, json={"status": "Done"}).status_code == 404
    assert client.delete(f"/actions/{a}", headers=h).status_code == 404
    assert client.get(f"/meetings/{m}/export", headers=h).status_code == 404
    assert meetings_collection.count_documents({}) == 1 and actions_collection.count_documents({}) == 1


def test_attendee_ids_must_be_workspace_members(client, team):
    r = client.post("/meetings/process", headers=team.h("owner"),
                    json={"title": "T", "notes": "x", "attendee_ids": [str(team.outsider["_id"])]})
    assert r.status_code == 400


# ---- AI output -> assignment ----
def test_ai_owner_matched_only_on_exact_member_name(client, team):
    r = client.post("/meetings/process", headers=team.h("manager"), json={"title": "T", "notes": "x"})
    assert r.status_code == 200
    by_task = {a["task"]: a for a in actions_collection.find({"workspace_id": team.ws})}
    assert by_task["Finish onboarding"]["assignee_id"] == team.uid("member")  # "Mia Member" exact
    assert by_task["Fix payment bug"]["assignee_id"] is None                  # unknown stays unassigned


def test_deny_by_default_every_data_route_requires_auth(client):
    for method, path in [("get", "/meetings"), ("post", "/meetings/process"), ("get", "/actions"),
                         ("post", "/actions"), ("get", "/stats/overview"), ("get", "/workspace"),
                         ("post", "/upload/notes"), ("post", "/workspace/invites")]:
        assert getattr(client, method)(path).status_code == 401, (method, path)


def test_activity_log_records_status_change(client, team):
    from database.db import activity_collection
    a = _action(team, assignee="member")
    client.patch(f"/actions/{a}", headers=team.h("member"), json={"status": "Done"})
    log = activity_collection.find_one({"verb": "status_changed"})
    assert log["actor_id"] == team.uid("member") and log["after"] == {"status": "Done"}
