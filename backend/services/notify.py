from datetime import datetime, timezone
from bson.objectid import ObjectId
from bson.errors import InvalidId
from flask import g
from config import Config
from database.db import notifications_collection, users_collection
from services import mailer, verification


def _user(user_id):
    try:
        return users_collection.find_one({"_id": ObjectId(str(user_id))})
    except (InvalidId, TypeError):
        return None


def notify(user_id, ntype, title, body="", link="/my-tasks", email=True, workspace_id=None, actor_id=None, attachments=()):
    """In-app notification + optional email. Skips the person who caused the event.
    Must never break the request that triggered it."""
    try:
        if not user_id or (actor_id and str(user_id) == str(actor_id)):
            return
        notifications_collection.insert_one({
            "user_id": str(user_id),
            "workspace_id": workspace_id,
            "type": ntype,
            "title": title,
            "body": body,
            "link": link,
            "read": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        if email and mailer.enabled():
            user = _user(user_id)
            if user and user.get("email_notifications", True) and verification.is_verified(user):
                mailer.send_email(
                    user["email"],
                    f"[AI Meeting Tracker] {title}",
                    f"{title}\n\n{body}\n\nOpen: {Config.FRONTEND_URL}{link}\n\n"
                    "You can turn these emails off on your Profile page.",
                    attachments=attachments,
                )
    except Exception as e:
        print("notify failed:", type(e).__name__, e)


def notify_here(user_id, ntype, title, body="", link="/my-tasks", email=True, attachments=()):
    """Same, inside a request: workspace and actor come from flask.g."""
    notify(user_id, ntype, title, body, link, email, workspace_id=g.workspace_id, actor_id=g.user_id, attachments=attachments)
