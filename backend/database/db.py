from pymongo import MongoClient
from config import Config

if Config.MONGO_URI == "mock":
    # Dev/test-only in-memory database (data is lost on restart): MONGO_URI=mock
    import mongomock
    client = mongomock.MongoClient()
else:
    client = MongoClient(Config.MONGO_URI, serverSelectionTimeoutMS=8000)

db = client["ai_meeting_tracker"]

meetings_collection = db["meetings"]
actions_collection = db["actions"]
users_collection = db["users"]
workspaces_collection = db["workspaces"]
memberships_collection = db["memberships"]
invites_collection = db["invites"]
activity_collection = db["activity_log"]
notifications_collection = db["notifications"]


def ensure_indexes():
    """Create indexes. Safe to call repeatedly; never stops the app from starting."""
    specs = [
        (users_collection, [("email", 1)], {"unique": True}),
        # one workspace per user (decision 1 in IDEAS.md)
        (memberships_collection, [("user_id", 1)], {"unique": True}),
        (memberships_collection, [("workspace_id", 1)], {}),
        (invites_collection, [("token_hash", 1)], {"unique": True}),
        (invites_collection, [("workspace_id", 1), ("email", 1)], {}),
        (meetings_collection, [("workspace_id", 1), ("_id", -1)], {}),
        (actions_collection, [("workspace_id", 1), ("assignee_id", 1)], {}),
        (actions_collection, [("meeting_id", 1)], {}),
        (activity_collection, [("workspace_id", 1), ("at", -1)], {}),
        (notifications_collection, [("user_id", 1), ("created_at", -1)], {}),
    ]
    for coll, keys, opts in specs:
        try:
            coll.create_index(keys, **opts)
        except Exception as e:  # e.g. duplicate data blocking a unique index
            print(f"Index warning on {coll.name} {keys}: {e}")


print("MongoDB Connected")
