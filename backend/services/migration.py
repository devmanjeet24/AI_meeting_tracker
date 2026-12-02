"""One-time, idempotent upgrade from the old single-user data model.

Old data: meetings/actions owned by `user_email`, no workspaces.
New data: every user has a workspace (as Owner) and all their meetings/actions
carry `workspace_id`. Running this again changes nothing.
"""
from database.db import users_collection, meetings_collection, actions_collection
from services.workspace_service import ensure_membership


def migrate_to_workspaces():
    users = migrated = 0
    for user in users_collection.find():
        users += 1
        m = ensure_membership(user)
        uid, ws = str(user["_id"]), m["workspace_id"]

        r1 = meetings_collection.update_many(
            {"user_email": user["email"], "workspace_id": {"$exists": False}},
            {"$set": {"workspace_id": ws, "organizer_id": uid, "attendee_ids": []}},
        )
        r2 = actions_collection.update_many(
            {"user_email": user["email"], "workspace_id": {"$exists": False}},
            {"$set": {"workspace_id": ws, "assignee_id": None}},
        )
        migrated += r1.modified_count + r2.modified_count
    return {"users": users, "records_migrated": migrated}
