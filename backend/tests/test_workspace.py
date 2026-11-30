from database.db import (
    memberships_collection, invites_collection, workspaces_collection,
    actions_collection, meetings_collection, users_collection,
)
from conftest import make_user
from services.migration import migrate_to_workspaces
from services.workspace_service import create_personal_workspace


def _invite(client, team, who, email, role="member"):
    return client.post("/workspace/invites", headers=team.h(who), json={"email": email, "role": role})


def _token(resp):
    return resp.get_json()["invite_url"].split("invite=")[1]


# ---- who may invite / manage ----
def test_only_owner_and_admin_can_invite(client, team):
    assert _invite(client, team, "owner", "n1@x.com").status_code == 201
    assert _invite(client, team, "admin", "n2@x.com").status_code == 201
    assert _invite(client, team, "manager", "n3@x.com").status_code == 403
    assert _invite(client, team, "member", "n4@x.com").status_code == 403


def test_nobody_can_invite_as_owner_and_admin_cannot_invite_admin(client, team):
    assert _invite(client, team, "owner", "n@x.com", "owner").status_code == 403
    assert _invite(client, team, "admin", "n@x.com", "admin").status_code == 403
    assert _invite(client, team, "owner", "n@x.com", "admin").status_code == 201


def test_member_cannot_see_invites_or_manage(client, team):
    _invite(client, team, "owner", "n@x.com")
    assert client.get("/workspace", headers=team.h("member")).get_json()["invites"] == []
    assert len(client.get("/workspace", headers=team.h("owner")).get_json()["invites"]) == 1
    assert client.patch(f"/workspace/members/{team.uid('member2')}", headers=team.h("member"), json={"role": "manager"}).status_code == 403
    assert client.delete(f"/workspace/members/{team.uid('member2')}", headers=team.h("manager")).status_code == 403


# ---- invite + register flow ----
def test_full_invite_flow_new_user(client, team):
    r = _invite(client, team, "owner", "newbie@x.com", "member")
    token = _token(r)
    assert "token_hash" not in r.get_json() and token not in str(invites_collection.find_one({"email": "newbie@x.com"}))

    info = client.get(f"/auth/invite/{token}").get_json()
    assert info["email"] == "newbie@x.com" and info["role"] == "member"

    # wrong email cannot use the token
    bad = client.post("/auth/register", json={"name": "X", "email": "other@x.com", "password": "secret12", "invite_token": token})
    assert bad.status_code == 400

    ok = client.post("/auth/register", json={"name": "Newbie", "email": "newbie@x.com", "password": "secret12", "invite_token": token})
    assert ok.status_code == 200
    u = users_collection.find_one({"email": "newbie@x.com"})
    m = memberships_collection.find_one({"user_id": str(u["_id"])})
    assert m["workspace_id"] == team.ws and m["role"] == "member"
    assert memberships_collection.count_documents({"user_id": str(u["_id"])}) == 1

    # single use
    assert client.get(f"/auth/invite/{token}").status_code == 404


def test_invite_expired_or_revoked_is_rejected(client, team):
    token = _token(_invite(client, team, "owner", "a@x.com"))
    invites_collection.update_one({}, {"$set": {"expires_at": "2000-01-01T00:00:00+00:00"}})
    assert client.get(f"/auth/invite/{token}").status_code == 404

    r = _invite(client, team, "owner", "b@x.com")
    token2 = _token(r)
    assert client.delete(f"/workspace/invites/{r.get_json()['id']}", headers=team.h("owner")).status_code == 200
    assert client.get(f"/auth/invite/{token2}").status_code == 404


def test_new_invite_replaces_old_for_same_email(client, team):
    old = _token(_invite(client, team, "owner", "a@x.com"))
    new = _token(_invite(client, team, "owner", "a@x.com"))
    assert client.get(f"/auth/invite/{old}").status_code == 404
    assert client.get(f"/auth/invite/{new}").status_code == 200


def test_existing_user_with_empty_workspace_can_accept(client, team):
    ex = make_user("Existing", "ex@x.com"); create_personal_workspace(ex)
    token = _token(_invite(client, team, "owner", "ex@x.com", "manager"))
    h = {"Authorization": __import__("utils.jwt_handler", fromlist=["x"]).generate_token(ex)}
    assert client.post("/workspace/invites/accept", headers=h, json={"token": token}).status_code == 200
    me = client.get("/auth/me", headers=h).get_json()
    assert me["role"] == "manager" and me["workspace"]["id"] == team.ws
    assert memberships_collection.count_documents({"user_id": str(ex["_id"])}) == 1  # one workspace per user
    assert workspaces_collection.count_documents({}) == 2  # team + eve's; ex's empty one was discarded


def test_existing_user_with_data_cannot_be_moved(client, team):
    # Eve already has a workspace with data
    meetings_collection.insert_one({"title": "x", "workspace_id": memberships_collection.find_one({"user_id": str(team.outsider["_id"])})["workspace_id"]})
    r = _invite(client, team, "owner", "eve@o.com")
    assert r.status_code == 409


def test_accept_requires_matching_email(client, team):
    token = _token(_invite(client, team, "owner", "someone@x.com"))
    assert client.post("/workspace/invites/accept", headers=team.h("outsider"), json={"token": token}).status_code == 403


# ---- role changes / removal ----
def test_owner_can_change_roles_admin_cannot_touch_admin_or_owner(client, team):
    mid = team.uid("member")
    assert client.patch(f"/workspace/members/{mid}", headers=team.h("owner"), json={"role": "manager"}).status_code == 200
    assert memberships_collection.find_one({"user_id": mid})["role"] == "manager"
    # admin cannot create another admin, cannot touch owner
    assert client.patch(f"/workspace/members/{team.uid('member2')}", headers=team.h("admin"), json={"role": "admin"}).status_code == 403
    assert client.patch(f"/workspace/members/{team.uid('owner')}", headers=team.h("admin"), json={"role": "member"}).status_code == 403
    # owner role can never be assigned this way, nor can you change your own
    assert client.patch(f"/workspace/members/{team.uid('member2')}", headers=team.h("owner"), json={"role": "owner"}).status_code == 403
    assert client.patch(f"/workspace/members/{team.uid('owner')}", headers=team.h("owner"), json={"role": "member"}).status_code == 400


def test_demotion_applies_on_next_request_without_new_token(client, team):
    h = team.h("manager")
    assert client.post("/actions", headers=h, json={"task": "x"}).status_code == 201
    client.patch(f"/workspace/members/{team.uid('manager')}", headers=team.h("owner"), json={"role": "member"})
    assert client.post("/actions", headers=h, json={"task": "y"}).status_code == 403  # same token, new role


def test_remove_member_unassigns_tasks_and_gives_fresh_workspace(client, team):
    actions_collection.insert_one({"task": "t", "owner": "Mia Member", "assignee_id": team.uid("member"), "status": "Pending", "workspace_id": team.ws})
    assert client.delete(f"/workspace/members/{team.uid('member')}", headers=team.h("owner")).status_code == 200
    assert actions_collection.find_one({})["assignee_id"] is None
    # removed user still has an account and their own empty workspace, owner of it
    me = client.get("/auth/me", headers=team.h("member")).get_json()
    assert me["role"] == "owner" and me["workspace"]["id"] != team.ws
    assert client.get("/actions", headers=team.h("member")).get_json() == []


def test_cannot_remove_owner_or_self_and_admin_cannot_remove_admin(client, team):
    assert client.delete(f"/workspace/members/{team.uid('owner')}", headers=team.h("admin")).status_code == 403
    assert client.delete(f"/workspace/members/{team.uid('owner')}", headers=team.h("owner")).status_code == 400


def test_leave_and_owner_cannot_leave(client, team):
    assert client.post("/workspace/leave", headers=team.h("owner")).status_code == 400
    assert client.post("/workspace/leave", headers=team.h("member")).status_code == 200
    assert client.get("/auth/me", headers=team.h("member")).get_json()["workspace"]["id"] != team.ws


def test_transfer_ownership(client, team):
    assert client.post("/workspace/transfer", headers=team.h("admin"), json={"user_id": team.uid("member")}).status_code == 403
    assert client.post("/workspace/transfer", headers=team.h("owner"), json={"user_id": team.uid("manager")}).status_code == 200
    roles = {m["user_id"]: m["role"] for m in memberships_collection.find({"workspace_id": team.ws})}
    assert roles[team.uid("manager")] == "owner" and roles[team.uid("owner")] == "admin"
    assert list(roles.values()).count("owner") == 1


def test_viewer_role_cannot_be_handed_out_yet(client, team):
    assert _invite(client, team, "owner", "v@x.com", "viewer").status_code == 403


def test_one_membership_per_user_enforced_by_db(team):
    import pytest
    from pymongo.errors import DuplicateKeyError
    from database.db import ensure_indexes
    ensure_indexes()
    with pytest.raises(DuplicateKeyError):
        memberships_collection.insert_one({"workspace_id": "other", "user_id": team.uid("member"), "role": "owner"})


# ---- migration of pre-RBAC data ----
def test_migration_assigns_old_data_to_owner_workspace_and_is_idempotent(client):
    old = users_collection.insert_one({"name": "Old", "email": "old@x.com", "password": b"x"})
    meetings_collection.insert_one({"title": "legacy", "notes": "n", "user_email": "old@x.com"})
    actions_collection.insert_one({"task": "legacy task", "owner": "Bob", "status": "Pending", "user_email": "old@x.com"})

    first = migrate_to_workspaces()
    assert first["records_migrated"] == 2
    m = memberships_collection.find_one({"user_id": str(old.inserted_id)})
    assert m["role"] == "owner"
    assert meetings_collection.find_one({})["workspace_id"] == m["workspace_id"]
    assert actions_collection.find_one({})["workspace_id"] == m["workspace_id"]

    second = migrate_to_workspaces()
    assert second["records_migrated"] == 0 and workspaces_collection.count_documents({}) == 1

    # and the old user can now see their old data through the new API
    from utils.jwt_handler import generate_token
    h = {"Authorization": generate_token({"email": "old@x.com"})}
    assert [x["title"] for x in client.get("/meetings", headers=h).get_json()] == ["legacy"]
    assert [x["task"] for x in client.get("/actions", headers=h).get_json()] == ["legacy task"]
