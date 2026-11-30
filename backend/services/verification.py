"""Email verification: an account must prove it owns its address before the app emails it.

Why: without this, anyone can register with somebody else's address and the app would then send that
person invites, notifications and a weekly digest. Rules:
  * a user doc with NO `email_verified` field (every account created before this feature) counts as verified;
  * an explicit `email_verified: False` is unverified and receives no notification, meeting or digest mail;
  * unverified users cannot send invitation emails to other people;
  * the verification mail itself and password-reset mail are the two exceptions (they are how you prove it).
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from config import Config
from database.db import email_verifications_collection, users_collection
from services import mailer


def is_verified(user):
    return user.get("email_verified", True) is not False


def required():
    """New accounts need verification only when mail can really be delivered (or in dev log mode)."""
    return Config.REQUIRE_EMAIL_VERIFICATION and (mailer.enabled() or Config.DEV_LOG_EMAILS)


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(user):
    """Create a fresh single-use link (older ones stop working) and email it."""
    uid = str(user["_id"])
    email_verifications_collection.update_many({"user_id": uid, "status": "pending"}, {"$set": {"status": "revoked"}})
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    email_verifications_collection.insert_one({
        "user_id": uid, "token_hash": _hash(token), "status": "pending", "created_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=Config.EMAIL_VERIFY_TTL_HOURS)).isoformat(),
    })
    mailer.send_email(
        user["email"], "Confirm your email for AI Meeting Tracker",
        f"Welcome! Please confirm that this is your email address:\n\n{Config.FRONTEND_URL}/verify?token={token}\n\n"
        f"The link works once and expires in {Config.EMAIL_VERIFY_TTL_HOURS} hours. If you did not create an account, "
        "ignore this email and nothing will happen.",
    )


def recently_sent(user, seconds=60):
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()
    return bool(email_verifications_collection.find_one({"user_id": str(user["_id"]), "created_at": {"$gt": cutoff}}))


def confirm(token):
    """Mark the account verified. Returns True on success. Single use, expiry enforced."""
    if not token:
        return False
    row = email_verifications_collection.find_one({"token_hash": _hash(token)})
    if not row or row.get("status") != "pending" or row["expires_at"] < datetime.now(timezone.utc).isoformat():
        return False
    claimed = email_verifications_collection.update_one({"_id": row["_id"], "status": "pending"}, {"$set": {"status": "used"}})
    if claimed.modified_count != 1:
        return False
    mark_verified(row["user_id"])
    return True


def mark_verified(user_id):
    from bson.objectid import ObjectId
    users_collection.update_one({"_id": ObjectId(user_id)}, {"$set": {
        "email_verified": True, "email_verified_at": datetime.now(timezone.utc).isoformat()}})
    email_verifications_collection.update_many({"user_id": str(user_id), "status": "pending"}, {"$set": {"status": "revoked"}})
