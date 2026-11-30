import hashlib
import re
from datetime import datetime, timezone
import bcrypt
from bson.objectid import ObjectId
from flask import Blueprint, request, jsonify, g
from pymongo.errors import DuplicateKeyError
from database.db import users_collection, workspaces_collection, invites_collection
from utils.jwt_handler import generate_token
from utils.ratelimit import rate_limit
from middleware.auth_middleware import login_required
from services.workspace_service import (
    create_personal_workspace, add_member, get_membership, now,
)

auth_bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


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

    data = request.get_json(silent=True) or {}

    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    invite_token = (data.get("invite_token") or "").strip()

    if not name or not EMAIL_RE.match(email):
        return {"error": "Valid name and email are required"}, 400

    if len(password) < 6:
        return {"error": "Password must be at least 6 characters"}, 400

    invite = None
    if invite_token:
        invite, err = find_valid_invite(invite_token)
        if err:
            return {"error": err}, 400
        if invite["email"] != email:
            return {"error": "This invite was sent to a different email address"}, 400

    if users_collection.find_one({"email": email}):
        return {"error": "Email already registered"}, 409

    try:
        result = users_collection.insert_one({
            "name": name,
            "email": email,
            "password": bcrypt.hashpw(password.encode(), bcrypt.gensalt()),
            "created_at": now(),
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

    return jsonify({"message": "User created"})


@auth_bp.route("/login", methods=["POST"])
@rate_limit("login", 10)
def login():

    data = request.get_json(silent=True) or {}

    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    user = users_collection.find_one({"email": email})

    # One message for both cases so the API cannot be used to discover registered emails.
    if not user or not bcrypt.checkpw(password.encode(), user["password"]):
        return {"error": "Invalid email or password"}, 401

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
        "role": m["role"] if m else None,
        "workspace": {"id": m["workspace_id"], "name": ws["name"] if ws else ""} if m else None,
    }


@auth_bp.route("/me", methods=["PATCH"])
@login_required
def update_me():

    data = request.get_json(silent=True) or {}
    changes = {}

    if "name" in data:
        name = (data.get("name") or "").strip()
        if not name:
            return {"error": "Name is required"}, 400
        changes["name"] = name

    if "email_notifications" in data:
        changes["email_notifications"] = bool(data["email_notifications"])

    if not changes:
        return {"error": "Nothing to update"}, 400

    users_collection.update_one({"email": g.user_email}, {"$set": changes})

    return {"message": "updated", **changes}


@auth_bp.route("/password", methods=["POST"])
@login_required
@rate_limit("password", 10)
def change_password():

    data = request.get_json(silent=True) or {}
    current = data.get("current_password") or ""
    new = data.get("new_password") or ""

    if len(new) < 6:
        return {"error": "New password must be at least 6 characters"}, 400

    if not bcrypt.checkpw(current.encode(), g.user["password"]):
        return {"error": "Current password is incorrect"}, 401

    users_collection.update_one(
        {"email": g.user_email},
        {"$set": {"password": bcrypt.hashpw(new.encode(), bcrypt.gensalt())}}
    )

    return {"message": "Password updated"}
