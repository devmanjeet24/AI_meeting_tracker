from datetime import datetime, timedelta, timezone
import pytest
from database.db import (
    actions_collection, meetings_collection, comments_collection, notifications_collection,
)
from routes import workspace_ai_routes
from services import retrieval


def _task(team, assignee=None, created_by="manager", **over):
    d = {"task": "Ship it", "owner": "", "assignee_id": team.uid(assignee) if assignee else None, "priority": "Medium",
         "deadline": "", "status": "Pending", "workspace_id": team.ws, "created_by": team.uid(created_by),
         "created_at": datetime.now(timezone.utc).isoformat()}
    d.update(over)
    return str(actions_collection.insert_one(d).inserted_id)


def _meeting(team, attendees=(), organizer="owner", **over):
    d = {"title": "Sync", "notes": "n", "workspace_id": team.ws, "organizer_id": team.uid(organizer),
         "attendee_ids": [team.uid(a) for a in attendees], "created_at": "2026-11-30T00:00:00+00:00"}
    d.update(over)
    return str(meetings_collection.insert_one(d).inserted_id)


def say(client, team, who, otype, oid, body="hello", mentions=()):
    return client.post("/comments", headers=team.h(who),
                       json={"object_type": otype, "object_id": oid, "body": body, "mentions": [team.uid(m) for m in mentions]})


def notes_for(team, who, ntype=None):
    q = {"user_id": team.uid(who)}
    if ntype:
        q["type"] = ntype
    return list(notifications_collection.find(q))


# =============== comments: who can see / write ===============
def test_assignee_and_managers_can_comment_on_a_task_others_cannot(client, team):
    t = _task(team, assignee="member")
    assert say(client, team, "member", "action", t).status_code == 201
    assert say(client, team, "manager", "action", t).status_code == 201
    assert say(client, team, "member2", "action", t).status_code == 404       # cannot even see the task
    assert say(client, team, "outsider", "action", t).status_code == 404      # other workspace
    assert client.get(f"/comments?object_type=action&object_id={t}", headers=team.h("member2")).status_code == 404
    assert client.get(f"/comments?object_type=action&object_id={t}", headers=team.h("outsider")).status_code == 404
    assert len(client.get(f"/comments?object_type=action&object_id={t}", headers=team.h("member")).get_json()) == 2


def test_only_attendees_and_managers_can_comment_on_a_meeting(client, team):
    m = _meeting(team, attendees=["member"])
    assert say(client, team, "member", "meeting", m).status_code == 201
    assert say(client, team, "member2", "meeting", m).status_code == 404
    assert say(client, team, "admin", "meeting", m).status_code == 201


@pytest.mark.parametrize("body,code", [("", 400), ("   ", 400), ("x" * 2001, 400), ("fine", 201)])
def test_comment_validation(client, team, body, code):
    assert say(client, team, "manager", "action", _task(team), body=body).status_code == code


def test_bad_object_type_or_id(client, team):
    assert client.post("/comments", headers=team.h("owner"), json={"object_type": "user", "object_id": "x", "body": "hi"}).status_code == 404
    assert client.post("/comments", headers=team.h("owner"), json={"object_type": "action", "object_id": "nope", "body": "hi"}).status_code == 404


def test_comment_text_is_stored_verbatim_not_interpreted(client, team):
    t = _task(team)
    say(client, team, "manager", "action", t, body="<script>alert(1)</script> {{7*7}} $ne")
    assert comments_collection.find_one({})["body"] == "<script>alert(1)</script> {{7*7}} $ne"   # React escapes on display


# =============== mentions + notifications ===============
def test_mention_notifies_only_people_who_can_see_the_item(client, team):
    t = _task(team, assignee="member")
    say(client, team, "manager", "action", t, body="@Mia @Max look", mentions=["member", "member2"])
    assert [n["type"] for n in notes_for(team, "member")] == ["mention"]       # assignee: told once, as a mention
    assert notes_for(team, "member2") == []                                     # cannot see this task: told nothing


def test_mentions_of_strangers_and_self_are_ignored(client, team):
    t = _task(team)
    r = client.post("/comments", headers=team.h("manager"), json={
        "object_type": "action", "object_id": t, "body": "hi",
        "mentions": [str(team.outsider["_id"]), team.uid("manager"), "garbage", 7]})
    assert r.status_code == 201 and r.get_json()["mentions"] == []
    assert notifications_collection.count_documents({}) == 0


def test_owners_of_the_item_are_told_about_new_comments_but_not_the_author(client, team):
    t = _task(team, assignee="member", created_by="manager")
    say(client, team, "member", "action", t)                       # assignee comments -> creator told
    assert [n["type"] for n in notes_for(team, "manager")] == ["comment"] and notes_for(team, "member") == []
    say(client, team, "owner", "action", t)                        # someone else -> both told
    assert len(notes_for(team, "member", "comment")) == 1 and len(notes_for(team, "manager", "comment")) == 2


def test_meeting_comment_tells_the_organiser(client, team):
    m = _meeting(team, attendees=["member"], organizer="manager")
    say(client, team, "member", "meeting", m)
    assert [n["type"] for n in notes_for(team, "manager")] == ["comment"]


# =============== delete ===============
def test_delete_rules(client, team):
    t = _task(team, assignee="member")
    mine = say(client, team, "member", "action", t).get_json()["_id"]
    theirs = say(client, team, "manager", "action", t).get_json()["_id"]
    assert client.delete(f"/comments/{theirs}", headers=team.h("member")).status_code == 403     # not yours
    assert client.delete(f"/comments/{mine}", headers=team.h("outsider")).status_code == 404
    assert client.delete(f"/comments/{mine}", headers=team.h("member")).status_code == 200      # your own
    assert client.delete(f"/comments/{theirs}", headers=team.h("owner")).status_code == 200     # managers+ moderate
    assert comments_collection.count_documents({}) == 0


def test_comment_counts_on_task_list_and_cleanup_on_delete(client, team):
    t = _task(team, assignee="member"); t2 = _task(team, assignee="member")
    for _ in range(3): say(client, team, "member", "action", t)
    counts = {a["_id"]: a["comment_count"] for a in client.get("/actions", headers=team.h("manager")).get_json()}
    assert counts == {t: 3, t2: 0}
    client.delete(f"/actions/{t}", headers=team.h("manager"))
    assert comments_collection.count_documents({}) == 0


def test_deleting_a_meeting_removes_its_comments_and_its_tasks_comments(client, team):
    m = _meeting(team, attendees=["member"])
    t = _task(team, assignee="member", meeting_id=m)
    say(client, team, "member", "meeting", m); say(client, team, "member", "action", t)
    keep = _task(team, assignee="member"); say(client, team, "member", "action", keep)
    client.delete(f"/meetings/{m}", headers=team.h("manager"))
    left = list(comments_collection.find({}))
    assert len(left) == 1 and left[0]["object_id"] == keep


def test_comment_routes_need_login(client):
    assert client.get("/comments?object_type=action&object_id=x").status_code == 401
    assert client.post("/comments", json={}).status_code == 401
    assert client.post("/ai/ask", json={}).status_code == 401
    assert client.get("/stats/team").status_code == 401


# =============== team insights ===============
def _done(team, assignee, created_days_ago, completed_days_ago):
    now = datetime.now(timezone.utc)
    return _task(team, assignee=assignee, status="Done",
                 created_at=(now - timedelta(days=created_days_ago)).isoformat(),
                 completed_at=(now - timedelta(days=completed_days_ago)).isoformat())


def test_team_insights_numbers(client, team):
    past = (datetime.now(timezone.utc) - timedelta(days=3)).date().isoformat()
    _task(team, assignee="member", status="In Progress")
    _task(team, assignee="member", deadline=past)                       # open + overdue
    _done(team, "member", created_days_ago=10, completed_days_ago=8)    # took 2 days, inside 30d
    _done(team, "member", created_days_ago=70, completed_days_ago=60)   # took 10 days, outside 30d
    _task(team)                                                         # unassigned, open
    _task(team, assignee="member2")
    j = client.get("/stats/team", headers=team.h("manager")).get_json()
    mia = next(m for m in j["members"] if m["user_id"] == team.uid("member"))
    assert (mia["open"], mia["in_progress"], mia["overdue"], mia["done_30d"], mia["done_total"]) == (2, 1, 1, 1, 2)
    assert mia["avg_days_to_complete"] == 6.0
    max_ = next(m for m in j["members"] if m["user_id"] == team.uid("member2"))
    assert max_["open"] == 1 and max_["avg_days_to_complete"] is None
    assert j["unassigned_open"] == 1
    assert j["totals"] == {"open": 4, "overdue": 1, "done_30d": 1}
    assert len(j["completed_by_week"]) == 8


def test_team_insights_is_manager_only_and_workspace_scoped(client, team):
    _task(team, assignee="member")
    assert client.get("/stats/team", headers=team.h("member")).status_code == 403
    for who in ("owner", "admin", "manager"):
        assert client.get("/stats/team", headers=team.h(who)).status_code == 200
    j = client.get("/stats/team", headers=team.h("outsider")).get_json()    # eve owns her own, empty workspace
    assert [m["name"] for m in j["members"]] == ["Eve Outsider"] and j["totals"]["open"] == 0


# =============== retrieval (pure functions) ===============
def test_terms_drop_stopwords_and_stem():
    assert retrieval.terms("What did we decide about pricing?") == ["decide", "pric"]
    assert retrieval.terms("the and of") == []


def test_title_match_outranks_a_notes_only_match():
    a = {"title": "Pricing review", "notes": "", "created_at": "1"}
    b = {"title": "Other", "notes": "pricing pricing", "created_at": "2"}
    top, _ = retrieval.retrieve([b, a], "pricing")
    assert top[0] is a and top[1] is b


def test_retrieve_returns_nothing_for_unrelated_or_empty_questions():
    ms = [{"title": "Standup", "notes": "bugs", "created_at": "1"}]
    assert retrieval.retrieve(ms, "kubernetes")[0] == [] and retrieval.retrieve(ms, "what is the")[0] == []


# =============== Ask AI across meetings: privacy is the whole point ===============
@pytest.fixture()
def llm(monkeypatch):
    calls = []
    def fake(question, contexts, history=None):
        calls.append(contexts)
        return "Answer from the records."
    monkeypatch.setattr(workspace_ai_routes, "ask_across_meetings", fake)
    return calls


def _finished(team, title, notes, attendees=(), **over):
    return _meeting(team, attendees=attendees, title=title, notes=notes, summary=f"{title} summary", **over)


def test_member_never_sees_meetings_they_did_not_attend(client, team, llm):
    _finished(team, "Pricing plan", "SECRET-PRICE-42 we will charge 99", attendees=["member2"])
    _finished(team, "Pricing sync", "we talked about pricing tiers", attendees=["member"])
    r = client.post("/ai/ask", headers=team.h("member"), json={"question": "what about pricing?"})
    assert r.status_code == 200
    sent = str(llm)
    assert "Pricing sync" in sent and "SECRET-PRICE-42" not in sent and "Pricing plan" not in sent
    assert [s["title"] for s in r.get_json()["sources"]] == ["Pricing sync"]


def test_nothing_visible_means_no_ai_call_and_no_leak(client, team, llm):
    _finished(team, "Pricing plan", "SECRET-PRICE-42", attendees=["member2"])
    r = client.post("/ai/ask", headers=team.h("member"), json={"question": "pricing"})
    assert r.get_json()["sources"] == [] and "could not find" in r.get_json()["answer"] and llm == []


def test_managers_search_everything_in_their_workspace_only(client, team, llm):
    _finished(team, "Pricing plan", "tiers", attendees=["member2"])
    outsider_ws = team.outsider
    from database.db import memberships_collection
    other = memberships_collection.find_one({"user_id": str(outsider_ws["_id"])})["workspace_id"]
    meetings_collection.insert_one({"title": "Pricing of Eve", "notes": "EVE-SECRET pricing", "summary": "s", "workspace_id": other,
                                    "organizer_id": str(outsider_ws["_id"]), "attendee_ids": [], "created_at": "1"})
    r = client.post("/ai/ask", headers=team.h("manager"), json={"question": "pricing"})
    assert [s["title"] for s in r.get_json()["sources"]] == ["Pricing plan"] and "EVE-SECRET" not in str(llm)


def test_scheduled_and_cancelled_meetings_are_not_searched(client, team, llm):
    _finished(team, "Pricing future", "pricing", status="scheduled")
    _finished(team, "Pricing dropped", "pricing", status="cancelled")
    assert client.post("/ai/ask", headers=team.h("owner"), json={"question": "pricing"}).get_json()["sources"] == [] and llm == []


def test_at_most_six_sources(client, team, llm):
    for i in range(9):
        _finished(team, f"Pricing {i}", "pricing")
    assert len(client.post("/ai/ask", headers=team.h("owner"), json={"question": "pricing"}).get_json()["sources"]) == 6


def test_question_validation_and_ai_failure(client, team, monkeypatch, llm):
    h = team.h("owner")
    assert client.post("/ai/ask", headers=h, json={"question": " "}).status_code == 400
    assert client.post("/ai/ask", headers=h, json={"question": "x" * 501}).status_code == 400
    _finished(team, "Pricing", "pricing")
    monkeypatch.setattr(workspace_ai_routes, "ask_across_meetings", lambda *a, **k: None)
    assert client.post("/ai/ask", headers=h, json={"question": "pricing"}).status_code == 502


def test_viewer_cannot_use_workspace_ai(client, team):
    from database.db import memberships_collection
    memberships_collection.update_one({"user_id": team.uid("member2")}, {"$set": {"role": "viewer"}})
    assert client.post("/ai/ask", headers=team.h("member2"), json={"question": "pricing"}).status_code == 403
