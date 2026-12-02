from functools import wraps
from flask import request, jsonify, g
from utils.jwt_handler import verify_token
from utils.rbac import can
from database.db import users_collection, workspaces_collection
from services.workspace_service import ensure_membership


def _read_token():
    token = request.headers.get("Authorization") or ""
    if token.lower().startswith("bearer "):  # both "Bearer <t>" and the raw token work
        token = token[7:]
    return token.strip()


def _authenticate():
    """Fill flask.g from the token. Returns an error response or None."""
    token = _read_token()
    if not token:
        return jsonify({"error": "Token missing"}), 401

    data = verify_token(token)
    if not data or "email" not in data or data.get("purpose"):
        return jsonify({"error": "Invalid token"}), 401

    user = users_collection.find_one({"email": data["email"]})
    if not user:
        return jsonify({"error": "Invalid token"}), 401

    # a password change/reset logs out every older session
    changed = user.get("pwd_changed_at")
    if changed and int(data.get("iat", 0)) < int(changed):
        return jsonify({"error": "Invalid token"}), 401

    g.user = user
    g.user_email = user["email"]
    g.user_id = str(user["_id"])
    g.user_name = user.get("name", "")
    return None


def login_required(f):
    """Identity only (no workspace/role needed), e.g. /auth/me, change password."""

    @wraps(f)
    def decorated(*args, **kwargs):
        err = _authenticate()
        if err:
            return err
        return f(*args, **kwargs)

    return decorated


def require_perm(permission):
    """Identity + workspace role + permission. The role is read from the database
    on every request so removals/demotions apply immediately. Deny by default."""

    def deco(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            err = _authenticate()
            if err:
                return err

            membership = ensure_membership(g.user)
            g.workspace_id = membership["workspace_id"]
            g.role = membership["role"]

            if not can(g.role, permission):
                return jsonify({"error": "You do not have permission to do this"}), 403

            return f(*args, **kwargs)

        return decorated

    return deco
