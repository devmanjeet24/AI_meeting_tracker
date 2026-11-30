from datetime import datetime, timezone
from bson.objectid import ObjectId
from pymongo.errors import DuplicateKeyError
from database.db import (
    users_collection, workspaces_collection, memberships_collection,
    meetings_collection, actions_collection,
)


def now():
    return datetime.now(timezone.utc).isoformat()


def get_membership(user_id):
    return memberships_collection.find_one({"user_id": str(user_id)})


def create_personal_workspace(user):
    """Give a user their own workspace where they are the Owner.
    Idempotent: if a concurrent request already created a membership, reuse it."""
    uid = str(user["_id"])
    existing = get_membership(uid)
    if existing:
        return existing

    name = f"{(user.get('name') or user['email'].split('@')[0]).strip()}'s workspace"
    ws = workspaces_collection.insert_one({"name": name, "owner_id": uid, "created_at": now()})
    ws_id = str(ws.inserted_id)

    try:
        memberships_collection.insert_one(
            {"workspace_id": ws_id, "user_id": uid, "role": "owner", "joined_at": now()}
        )
    except DuplicateKeyError:
        workspaces_collection.delete_one({"_id": ws.inserted_id})
        return get_membership(uid)

    return get_membership(uid)


def ensure_membership(user):
    return get_membership(user["_id"]) or create_personal_workspace(user)


def add_member(workspace_id, user_id, role):
    memberships_collection.insert_one(
        {"workspace_id": workspace_id, "user_id": str(user_id), "role": role, "joined_at": now()}
    )


def workspace_members(workspace_id):
    """[{user_id, name, email, role, joined_at}] sorted owner-first then by name."""
    ms = list(memberships_collection.find({"workspace_id": workspace_id}))
    ids = [ObjectId(m["user_id"]) for m in ms]
    users = {str(u["_id"]): u for u in users_collection.find({"_id": {"$in": ids}}, {"name": 1, "email": 1, "totp_enabled": 1})}
    order = {"owner": 0, "admin": 1, "manager": 2, "member": 3, "viewer": 4}
    out = []
    for m in ms:
        u = users.get(m["user_id"])
        if not u:
            continue
        out.append({
            "user_id": m["user_id"], "name": u.get("name", ""), "email": u["email"],
            "role": m["role"], "joined_at": m.get("joined_at"), "two_factor": bool(u.get("totp_enabled")),
        })
    out.sort(key=lambda x: (order.get(x["role"], 9), x["name"].lower()))
    return out


def member_ids(workspace_id):
    return {m["user_id"] for m in memberships_collection.find({"workspace_id": workspace_id}, {"user_id": 1})}


def workspace_is_empty_and_solo(workspace_id, user_id):
    """True when the user is the only member and nothing has been created yet,
    so the personal workspace can be discarded when they join another team."""
    if memberships_collection.count_documents({"workspace_id": workspace_id}) != 1:
        return False
    if meetings_collection.count_documents({"workspace_id": workspace_id}, limit=1):
        return False
    if actions_collection.count_documents({"workspace_id": workspace_id}, limit=1):
        return False
    return True


def detach_user_data(workspace_id, user_id):
    """Called when a user leaves/is removed: keep their tasks as unassigned text,
    drop them from attendee lists."""
    actions_collection.update_many(
        {"workspace_id": workspace_id, "assignee_id": user_id}, {"$set": {"assignee_id": None}}
    )
    meetings_collection.update_many(
        {"workspace_id": workspace_id}, {"$pull": {"attendee_ids": user_id}}
    )
