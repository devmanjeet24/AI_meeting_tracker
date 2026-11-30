from datetime import datetime, timezone
from flask import g
from database.db import activity_collection


def log(verb, object_type, object_id, before=None, after=None, label=None):
    """Audit trail: who did what, when. Never allowed to break the request."""
    try:
        activity_collection.insert_one({
            "workspace_id": g.workspace_id,
            "actor_id": g.user_id,
            "actor_name": g.user_name,
            "verb": verb,
            "object_type": object_type,
            "object_id": str(object_id),
            "label": label,
            "before": before,
            "after": after,
            "at": datetime.now(timezone.utc).isoformat(),
        })
    except Exception as e:
        print("activity log failed:", e)
