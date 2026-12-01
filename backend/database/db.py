import threading
from pymongo import MongoClient
from pymongo.errors import ServerSelectionTimeoutError, ConnectionFailure
from config import Config

# The database client is created on FIRST USE, not at import time. Creating a MongoClient for an
# Atlas "mongodb+srv://" address does a DNS lookup; if DNS or Atlas hiccups while the server boots,
# an import-time client would crash every worker (a restart loop on Render). Now the server always
# starts, and requests answer 503 "database unreachable" until the database is reachable again.
_client = None
_lock = threading.Lock()


def get_db():
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                try:
                    if Config.MONGO_URI == "mock":
                        # Dev/test-only in-memory database (data is lost on restart): MONGO_URI=mock
                        import mongomock
                        _client = mongomock.MongoClient()
                    else:
                        _client = MongoClient(Config.MONGO_URI, serverSelectionTimeoutMS=8000)
                except Exception as e:      # DNS failure, malformed address, ...
                    raise ServerSelectionTimeoutError(f"could not create the database client ({type(e).__name__})") from e
                print("MongoDB client ready")
    return _client["ai_meeting_tracker"]


class _LazyCollection:
    """Behaves like a pymongo collection; connects to the database the first time it is used."""

    def __init__(self, name):
        self._name = name

    def __getattr__(self, item):
        return getattr(get_db()[self._name], item)


meetings_collection = _LazyCollection("meetings")
actions_collection = _LazyCollection("actions")
users_collection = _LazyCollection("users")
workspaces_collection = _LazyCollection("workspaces")
memberships_collection = _LazyCollection("memberships")
invites_collection = _LazyCollection("invites")
activity_collection = _LazyCollection("activity_log")
notifications_collection = _LazyCollection("notifications")
comments_collection = _LazyCollection("comments")
password_resets_collection = _LazyCollection("password_resets")
email_verifications_collection = _LazyCollection("email_verifications")
login_challenges_collection = _LazyCollection("login_challenges")
audio_usage_collection = _LazyCollection("audio_usage")
oauth_states_collection = _LazyCollection("oauth_states")
twofa_failures_collection = _LazyCollection("twofa_failures")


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
        (password_resets_collection, [("token_hash", 1)], {"unique": True}),
        (password_resets_collection, [("user_id", 1)], {}),
        (email_verifications_collection, [("token_hash", 1)], {"unique": True}),
        (email_verifications_collection, [("user_id", 1)], {}),
        (users_collection, [("google_sub", 1)], {"sparse": True}),
        (audio_usage_collection, [("day", 1), ("workspace_id", 1)], {"unique": True}),
        (oauth_states_collection, [("state_hash", 1)], {"unique": True}),
        (login_challenges_collection, [("challenge_hash", 1)], {"unique": True}),
        (twofa_failures_collection, [("user_id", 1), ("at", -1)], {}),
        (comments_collection, [("workspace_id", 1), ("object_type", 1), ("object_id", 1), ("created_at", 1)], {}),
    ]
    for coll, keys, opts in specs:
        try:
            coll.create_index(keys, **opts)
        except (ServerSelectionTimeoutError, ConnectionFailure):
            raise                # database down: stop now (the caller retries on a later request)
        except Exception as e:   # e.g. duplicate data blocking a unique index
            print(f"Index warning on {coll.name} {keys}: {e}")

