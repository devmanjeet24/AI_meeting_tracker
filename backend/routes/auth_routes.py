import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
import bcrypt
from bson.objectid import ObjectId
from flask import Blueprint, request, jsonify, g, Response
from utils.payload import json_body, text, raw_text
import json
from pymongo.errors import DuplicateKeyError
from config import Config
from database.db import (
    users_collection, workspaces_collection, invites_collection, memberships_collection, meetings_collection,
    actions_collection, comments_collection, activity_collection, notifications_collection, password_resets_collection,
)
from services import mailer, verification, twofa, google_auth
from services import google_calendar
from utils.jwt_handler import generate_token
from utils.ratelimit import rate_limit
from middleware.auth_middleware import login_required
from services.workspace_service import (
    create_personal_workspace, add_member, get_membership, now, detach_user_data,
)

auth_bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


PASSWORD_MAX_BYTES = 72     # bcrypt cannot use more (bcrypt 5 raises instead of cutting silently)


def password_problem(password):
    """A message if this is not an acceptable NEW password, else None."""
    if len(password) < 6:
        return "Password must be at least 6 characters"
    if len(password.encode()) > PASSWORD_MAX_BYTES:
        return f"Password is too long (at most {PASSWORD_MAX_BYTES} bytes, which is about {PASSWORD_MAX_BYTES} letters)"
    return None


def password_matches(user, given):
    """False (never an exception) when the account has no password, e.g. it only signs in with Google."""
    stored = user.get("password")
    return bool(stored) and isinstance(given, str) and len(given.encode()) <= PASSWORD_MAX_BYTES and bcrypt.checkpw(given.encode(), stored)


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def find_valid_invite(token):
    """Returns (invite, error_message)."""
    if not token:
        return None, "Invite is invalid or has expired"
    inv = invites_collection.find_one({"token_hash": hash_token(token)})
    if not inv or inv.get("status") != "pending":
        return None, "Invite is invalid or has expired"
    if inv["expires_at"] < now():  # ISO-8601 UTC strings sort chronologically
        return None, "Invite is invalid or has expired"
    return inv, None


@auth_bp.route("/invite/<token>", methods=["GET"])
@rate_limit("invite-lookup", 30)
def invite_info(token):
    """Public: lets the sign-up page show who invited you. Reveals only what the
    link holder needs (their own email, team name, role)."""
    inv, err = find_valid_invite(token)
    if err:
        return {"error": err}, 404
    ws = workspaces_collection.find_one({"_id": ObjectId(inv["workspace_id"])})
    return {
        "email": inv["email"],
        "role": inv["role"],
        "workspace_name": ws["name"] if ws else "",
    }


@auth_bp.route("/register", methods=["POST"])
@rate_limit("register", 10)
def register():

    data = json_body()

    name = text(data, "name")
    email = text(data, "email").lower()
    password = raw_text(data, "password")
    invite_token = text(data, "invite_token")

    if not name or not EMAIL_RE.match(email):
        return {"error": "Valid name and email are required"}, 400

    problem = password_problem(password)
    if problem:
        return {"error": problem}, 400

    invite = None
    if invite_token:
        invite, err = find_valid_invite(invite_token)
        if err:
            return {"error": err}, 400
        if invite["email"] != email:
            return {"error": "This invite was sent to a different email address"}, 400

    if users_collection.find_one({"email": email}):
        return {"error": "Email already registered"}, 409

    # an invite link already proved the address; otherwise confirm it when email is really in use
    needs_verification = invite is None and verification.required()

    try:
        result = users_collection.insert_one({
            "name": name,
            "email": email,
            "password": bcrypt.hashpw(password.encode(), bcrypt.gensalt()),
            "created_at": now(),
            "email_verified": not needs_verification,
        })
    except DuplicateKeyError:
        return {"error": "Email already registered"}, 409

    user = users_collection.find_one({"_id": result.inserted_id})

    if invite:
        # single use: only one request can flip pending -> accepted
        claimed = invites_collection.update_one(
            {"_id": invite["_id"], "status": "pending"},
            {"$set": {"status": "accepted", "accepted_by": str(user["_id"]), "accepted_at": now()}},
        )
        if claimed.modified_count == 1:
            add_member(invite["workspace_id"], user["_id"], invite["role"])
        else:
            create_personal_workspace(user)
    else:
        create_personal_workspace(user)

    if needs_verification:
        verification.issue(user)

    return jsonify({"message": "User created", "verification_sent": needs_verification})


@auth_bp.route("/login", methods=["POST"])
@rate_limit("login", 10)
def login():

    data = json_body()

    email = text(data, "email").lower()
    password = data.get("password") or ""

    user = users_collection.find_one({"email": email})

    # One message for both cases so the API cannot be used to discover registered emails.
    if not user or not password_matches(user, password):
        return {"error": "Invalid email or password"}, 401

    # second step: the password alone is not enough. A challenge is NOT a session token.
    if user.get("totp_enabled"):
        return {"requires_2fa": True, "challenge": twofa.start_challenge(user)}

    return {"token": generate_token(user)}


@auth_bp.route("/me", methods=["GET"])
@login_required
def me():

    user = g.user
    m = get_membership(g.user_id)
    ws = None
    if m:
        ws = workspaces_collection.find_one({"_id": ObjectId(m["workspace_id"])})

    return {
        "id": g.user_id,
        "name": user.get("name", ""),
        "email": user["email"],
        "email_notifications": user.get("email_notifications", True),
        "email_digest": user.get("email_digest", True),
        "email_verified": verification.is_verified(user),
        "has_password": bool(user.get("password")),
        "google_linked": bool(user.get("google_sub")),
        "totp_enabled": bool(user.get("totp_enabled")),
        "recovery_codes_left": twofa.recovery_left(user),
        "role": m["role"] if m else None,
        "workspace": {"id": m["workspace_id"], "name": ws["name"] if ws else ""} if m else None,
    }


@auth_bp.route("/me", methods=["PATCH"])
@login_required
def update_me():

    data = json_body()
    changes = {}

    if "name" in data:
        name = text(data, "name")
        if not name:
            return {"error": "Name is required"}, 400
        changes["name"] = name

    if "email_notifications" in data:
        changes["email_notifications"] = bool(data["email_notifications"])

    if "email_digest" in data:
        changes["email_digest"] = bool(data["email_digest"])

    if not changes:
        return {"error": "Nothing to update"}, 400

    users_collection.update_one({"email": g.user_email}, {"$set": changes})

    return {"message": "updated", **changes}


@auth_bp.route("/password", methods=["POST"])
@login_required
@rate_limit("password", 10)
def change_password():

    data = json_body()
    current = raw_text(data, "current_password")
    new = raw_text(data, "new_password")

    problem = password_problem(new)
    if problem:
        return {"error": problem.replace("Password", "New password", 1)}, 400

    # a Google-only account has no password yet: it may create one without a "current" one
    if g.user.get("password") and not password_matches(g.user, current):
        return {"error": "Current password is incorrect"}, 401

    users_collection.update_one(
        {"email": g.user_email},
        {"$set": {"password": bcrypt.hashpw(new.encode(), bcrypt.gensalt()), "pwd_changed_at": int(datetime.now(timezone.utc).timestamp())}}
    )

    # every older session stops working; this one continues with a fresh token
    fresh = users_collection.find_one({"_id": g.user["_id"]})
    return {"message": "Password updated", "token": generate_token(fresh)}


# ---------------------------------------------------------------------------
# Forgot / reset password
# ---------------------------------------------------------------------------

@auth_bp.route("/forgot", methods=["POST"])
@rate_limit("forgot", 5)
def forgot_password():
    """Always answers the same way, so it cannot be used to find out which emails are registered."""
    generic = {"message": "If that email has an account, a reset link is on its way."}
    email = text(json_body(), "email").lower()
    if not EMAIL_RE.match(email):
        return generic

    user = users_collection.find_one({"email": email})
    if not user:
        return generic

    uid = str(user["_id"])
    recent = password_resets_collection.find_one(
        {"user_id": uid, "status": "pending", "created_at": {"$gt": (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()}}
    )
    if recent:               # at most one email per minute per account (stops mail-bombing someone)
        return generic

    password_resets_collection.update_many({"user_id": uid, "status": "pending"}, {"$set": {"status": "revoked"}})
    token = secrets.token_urlsafe(32)
    password_resets_collection.insert_one({
        "user_id": uid, "token_hash": hash_token(token), "status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=Config.PASSWORD_RESET_TTL_MINUTES)).isoformat(),
    })
    mailer.send_email(
        email, "Reset your AI Meeting Tracker password",
        f"Someone asked to reset the password for this account.\n\nChoose a new password: {Config.FRONTEND_URL}/reset?token={token}\n\n"
        f"The link works once and expires in {Config.PASSWORD_RESET_TTL_MINUTES} minutes. If this was not you, ignore this email: your password stays the same.",
    )
    return generic


@auth_bp.route("/reset", methods=["POST"])
@rate_limit("reset", 10)
def reset_password():
    data = json_body()
    token = text(data, "token")
    new = raw_text(data, "new_password")

    problem = password_problem(new)
    if problem:
        return {"error": problem.replace("Password", "New password", 1)}, 400

    row = password_resets_collection.find_one({"token_hash": hash_token(token)}) if token else None
    if not row or row.get("status") != "pending" or row["expires_at"] < datetime.now(timezone.utc).isoformat():
        return {"error": "This reset link is invalid or has expired"}, 400

    # single use: only one request can flip pending -> used
    claimed = password_resets_collection.update_one({"_id": row["_id"], "status": "pending"}, {"$set": {"status": "used"}})
    if claimed.modified_count != 1:
        return {"error": "This reset link is invalid or has expired"}, 400

    from bson.objectid import ObjectId
    users_collection.update_one({"_id": ObjectId(row["user_id"])}, {"$set": {
        "password": bcrypt.hashpw(new.encode(), bcrypt.gensalt()),
        "pwd_changed_at": int(datetime.now(timezone.utc).timestamp()),    # logs out every old session
    }})
    password_resets_collection.update_many({"user_id": row["user_id"], "status": "pending"}, {"$set": {"status": "revoked"}})
    verification.mark_verified(row["user_id"])     # the link reached their inbox, so the address is theirs
    return {"message": "Password updated. You can sign in now."}


# ---------------------------------------------------------------------------
# Your data: export and delete
# ---------------------------------------------------------------------------

@auth_bp.route("/export", methods=["GET"])
@login_required
def export_my_data():
    m = get_membership(g.user_id)
    ws = workspaces_collection.find_one({"_id": ObjectId(m["workspace_id"])}) if m else None

    def clean(doc, drop=("_id", "workspace_id", "user_id")):
        return {k: v for k, v in doc.items() if k not in drop}

    payload = {
        "exported_at": now(),
        "profile": {"id": g.user_id, "name": g.user.get("name"), "email": g.user_email, "created_at": g.user.get("created_at"),
                    "email_notifications": g.user.get("email_notifications", True)},
        "workspace": {"name": ws["name"] if ws else None, "role": m["role"] if m else None},
        "tasks_assigned_to_me": [clean(a, ("_id", "workspace_id", "assignee_id", "created_by")) for a in actions_collection.find({"assignee_id": g.user_id})],
        "my_comments": [clean(c, ("_id", "workspace_id", "author_id")) for c in comments_collection.find({"author_id": g.user_id})],
        "my_notifications": [clean(n) for n in notifications_collection.find({"user_id": g.user_id})],
    }
    return Response(json.dumps(payload, indent=2, default=str), mimetype="application/json",
                    headers={"Content-Disposition": 'attachment; filename="my-data.json"'})


@auth_bp.route("/me", methods=["DELETE"])
@login_required
@rate_limit("delete-account", 5)
def delete_account():
    """Permanently delete your account. Needs your password. An owner with teammates must hand over
    ownership first (otherwise their team would lose everything)."""
    password = raw_text(json_body(), "password")
    if not g.user.get("password"):
        return {"error": "Create a password first (Profile, Password), then you can delete the account."}, 400
    if not password_matches(g.user, password):
        return {"error": "Password is incorrect"}, 401

    m = get_membership(g.user_id)
    if m and m["role"] == "owner":
        if memberships_collection.count_documents({"workspace_id": m["workspace_id"]}) > 1:
            return {"error": "You own a workspace that has other people in it. Transfer ownership (Team page) or remove them first."}, 409
        ws = m["workspace_id"]                       # solo owner: the whole workspace goes with the account
        for coll in (meetings_collection, actions_collection, comments_collection, activity_collection,
                     invites_collection, memberships_collection):
            coll.delete_many({"workspace_id": ws})
        workspaces_collection.delete_one({"_id": ObjectId(ws)})
    elif m:
        detach_user_data(m["workspace_id"], g.user_id)
        memberships_collection.delete_one({"_id": m["_id"]})

    google_calendar.disconnect(g.user)                      # revoke the Calendar permission at Google too
    comments_collection.delete_many({"author_id": g.user_id})
    notifications_collection.delete_many({"user_id": g.user_id})
    password_resets_collection.delete_many({"user_id": g.user_id})
    activity_collection.update_many({"actor_id": g.user_id}, {"$set": {"actor_name": "Deleted user"}})
    users_collection.delete_one({"_id": g.user["_id"]})
    return {"message": "Account deleted"}


# ---------------------------------------------------------------------------
# Email verification
# ---------------------------------------------------------------------------

@auth_bp.route("/verify", methods=["POST"])
@rate_limit("verify", 10)
def verify_email():
    token = text(json_body(), "token")
    if not verification.confirm(token):
        return {"error": "This confirmation link is invalid or has expired"}, 400
    return {"message": "Email confirmed. Thank you!"}


@auth_bp.route("/verify/resend", methods=["POST"])
@login_required
@rate_limit("verify-resend", 5)
def resend_verification():
    if verification.is_verified(g.user):
        return {"message": "Your email is already confirmed.", "already_verified": True}
    if verification.recently_sent(g.user):
        return {"error": "A link was just sent. Please wait a minute before asking again."}, 429
    verification.issue(g.user)
    return {"message": "We sent you a new confirmation link."}


# ---------------------------------------------------------------------------
# Two-factor login (authenticator app)
# ---------------------------------------------------------------------------

_TWOFA_FIELDS = {"totp_secret_enc": "", "totp_pending_enc": "", "totp_last_step": "", "recovery_codes": ""}


def _end_other_sessions(user_id):
    """Turning 2FA on or off signs every OTHER device out; the caller gets a fresh token."""
    users_collection.update_one({"_id": user_id}, {"$set": {"pwd_changed_at": int(datetime.now(timezone.utc).timestamp())}})
    return generate_token(users_collection.find_one({"_id": user_id}))


def _needs_password_and_code():
    """Shared check for the sensitive actions. Returns an error response or None."""
    data = json_body()
    if not password_matches(g.user, data.get("password")):
        return {"error": "Password is incorrect"}, 401
    if not g.user.get("totp_enabled"):
        return {"error": "Two-factor login is not turned on"}, 400
    if twofa.too_many_failures(g.user):
        return {"error": "Too many wrong codes. Try again in 15 minutes."}, 429
    if not twofa.check_code(g.user, data.get("code")):
        return {"error": "That code is not right."}, 401
    return None


@auth_bp.route("/login/2fa", methods=["POST"])
@rate_limit("login2fa", 10)
def login_second_step():
    data = json_body()
    user, err = twofa.finish_challenge(data.get("challenge"), data.get("code"))
    if err == "expired":
        return {"error": "This sign-in expired. Please sign in again."}, 401
    if err == "locked":
        return {"error": "Too many wrong codes. Try again in 15 minutes."}, 429
    if err == "too_many":
        return {"error": "Too many wrong codes. Please sign in again."}, 401
    if err:
        return {"error": "That code is not right."}, 401
    return {"token": generate_token(user)}


@auth_bp.route("/2fa/setup", methods=["POST"])
@login_required
@rate_limit("2fa-setup", 5)
def twofa_setup():
    if not g.user.get("password"):
        return {"error": "Create a password first (Profile, Password). Two-step verification asks for it."}, 400
    if not password_matches(g.user, (json_body()).get("password")):
        return {"error": "Password is incorrect"}, 401
    if g.user.get("totp_enabled"):
        return {"error": "Two-factor login is already on"}, 409
    secret = twofa.new_secret()
    users_collection.update_one({"_id": g.user["_id"]}, {"$set": {"totp_pending_enc": twofa.encrypt(secret)}})
    return {"secret": secret, "otpauth_uri": twofa.otpauth_uri(secret, g.user_email)}


@auth_bp.route("/2fa/enable", methods=["POST"])
@login_required
@rate_limit("2fa-enable", 10)
def twofa_enable():
    pending = twofa.decrypt(g.user.get("totp_pending_enc", ""))
    if not pending:
        return {"error": "Start the setup first"}, 400
    if twofa.too_many_failures(g.user):
        return {"error": "Too many wrong codes. Try again in 15 minutes."}, 429
    step = twofa.matching_step(pending, (json_body()).get("code"))
    if step is None:
        twofa.record_failure(g.user)
        return {"error": "That code is not right. Check the time on your phone and try the newest code."}, 400

    codes = twofa.new_recovery_codes()
    users_collection.update_one({"_id": g.user["_id"]}, {
        "$set": {"totp_secret_enc": twofa.encrypt(pending), "totp_enabled": True, "totp_last_step": step},
        "$unset": {"totp_pending_enc": ""}})
    twofa.store_recovery_codes(g.user["_id"], codes)
    return {"message": "Two-factor login is on", "recovery_codes": codes, "token": _end_other_sessions(g.user["_id"])}


@auth_bp.route("/2fa/disable", methods=["POST"])
@login_required
@rate_limit("2fa-disable", 5)
def twofa_disable():
    denied = _needs_password_and_code()
    if denied:
        return denied
    users_collection.update_one({"_id": g.user["_id"]}, {"$set": {"totp_enabled": False}, "$unset": _TWOFA_FIELDS})
    return {"message": "Two-factor login is off", "token": _end_other_sessions(g.user["_id"])}


@auth_bp.route("/2fa/recovery-codes", methods=["POST"])
@login_required
@rate_limit("2fa-codes", 5)
def twofa_new_recovery_codes():
    denied = _needs_password_and_code()
    if denied:
        return denied
    codes = twofa.new_recovery_codes()
    twofa.store_recovery_codes(g.user["_id"], codes)          # the old codes stop working
    return {"recovery_codes": codes}


# ---------------------------------------------------------------------------
# Sign in with Google
# ---------------------------------------------------------------------------

@auth_bp.route("/google", methods=["POST"])
@rate_limit("google", 10)
def google_sign_in():
    """body {credential, invite_token?}. One endpoint for both "sign in" and "sign up".

    Linking rules (they matter for security):
      * the Google account is identified by its stable `sub`, then by its verified email;
      * an existing account whose email was NEVER confirmed may have been registered by an impostor who
        does not own the address: when the real owner signs in with Google we delete that password, end
        every old session and wipe any 2FA that was set up on it, then link;
      * an existing CONFIRMED account is linked as it is (password and 2FA stay);
      * if that account has app 2FA on, Google sign-in still asks for the code.
    """
    data = json_body()
    try:
        who = google_auth.verify_id_token(data.get("credential"))
    except google_auth.GoogleUnavailable:
        return {"error": "Could not reach Google to check your sign-in. Please try again."}, 503
    except google_auth.GoogleAuthError as e:
        status = 404 if str(e) == "Google sign-in is not set up" else 401
        return {"error": str(e)}, status

    invite_token = text(data, "invite_token")
    stamp = int(datetime.now(timezone.utc).timestamp())
    new_account = False

    user = users_collection.find_one({"google_sub": who["sub"]})
    if not user:
        user = users_collection.find_one({"email": who["email"]})
        if user and user.get("google_sub") and user["google_sub"] != who["sub"]:
            return {"error": "This email is already linked to a different Google account"}, 409

        if user:                                                # link Google to the existing account
            changes = {"google_sub": who["sub"], "email_verified": True, "email_verified_at": now()}
            unset = {}
            if user.get("email_verified") is False:             # never confirmed: could belong to an impostor
                changes.update({"password": None, "pwd_changed_at": stamp, "totp_enabled": False})
                unset = {"totp_secret_enc": "", "totp_pending_enc": "", "totp_last_step": "", "recovery_codes": ""}
                password_resets_collection.update_many({"user_id": str(user["_id"]), "status": "pending"}, {"$set": {"status": "revoked"}})
            update = {"$set": changes}
            if unset:
                update["$unset"] = unset
            users_collection.update_one({"_id": user["_id"]}, update)
            user = users_collection.find_one({"_id": user["_id"]})
        else:                                                   # brand new person
            invite = None
            if invite_token:
                invite, err = find_valid_invite(invite_token)
                if err:
                    return {"error": err}, 400
                if invite["email"] != who["email"]:
                    return {"error": "This invite was sent to a different email address"}, 400
            try:
                inserted = users_collection.insert_one({
                    "name": who["name"], "email": who["email"], "password": None, "google_sub": who["sub"],
                    "created_at": now(), "email_verified": True, "email_verified_at": now(),
                })
            except DuplicateKeyError:
                return {"error": "Please try again"}, 409
            user = users_collection.find_one({"_id": inserted.inserted_id})
            new_account = True
            joined = False
            if invite:
                claimed = invites_collection.update_one({"_id": invite["_id"], "status": "pending"},
                    {"$set": {"status": "accepted", "accepted_by": str(user["_id"]), "accepted_at": now()}})
                if claimed.modified_count == 1:
                    add_member(invite["workspace_id"], user["_id"], invite["role"])
                    joined = True
            if not joined:
                create_personal_workspace(user)

    if user.get("totp_enabled"):                                # the user asked for a second step: honour it
        return {"requires_2fa": True, "challenge": twofa.start_challenge(user)}

    return {"token": generate_token(user), "new_account": new_account}
