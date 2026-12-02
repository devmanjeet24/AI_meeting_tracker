import re
import secrets
from datetime import datetime, timedelta, timezone
from bson.objectid import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, request, jsonify, g
from utils.payload import json_body, text
from config import Config
from database.db import (
    workspaces_collection, memberships_collection, invites_collection, users_collection,
)
from middleware.auth_middleware import login_required, require_perm
from routes.auth_routes import hash_token, find_valid_invite, EMAIL_RE
from services import activity, mailer, verification
from services.notify import notify_here
from services.workspace_service import (
    workspace_members, add_member, get_membership, create_personal_workspace,
    workspace_is_empty_and_solo, detach_user_data, now,
)
from utils.rbac import assignable_roles, can_manage_target, can
from utils.ratelimit import rate_limit

workspace_bp = Blueprint("workspace", __name__)


def _oid(value):
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


def _member(user_id):
    return memberships_collection.find_one({"workspace_id": g.workspace_id, "user_id": str(user_id)})


def _name(user_id):
    u = users_collection.find_one({"_id": _oid(user_id)}, {"name": 1, "email": 1}) if _oid(user_id) else None
    return (u or {}).get("name") or (u or {}).get("email")


def _invite_view(i):
    return {
        "id": str(i["_id"]), "email": i["email"], "role": i["role"],
        "expires_at": i["expires_at"], "created_at": i.get("created_at"),
        "email_status": i.get("email_status", "disabled"),
    }


@workspace_bp.route("", methods=["GET"])
@require_perm("team.view")
def get_workspace():

    ws = workspaces_collection.find_one({"_id": _oid(g.workspace_id)})
    out = {
        "id": g.workspace_id,
        "name": ws["name"] if ws else "",
        "role": g.role,
        "members": workspace_members(g.workspace_id),
        "invites": [],
    }

    if not can(g.role, "team.manage"):
        for m in out["members"]:
            m.pop("two_factor", None)        # who uses 2FA is only for the people who manage the team

    if can(g.role, "team.invite"):
        pending = invites_collection.find(
            {"workspace_id": g.workspace_id, "status": "pending", "expires_at": {"$gt": now()}}
        ).sort("_id", -1)
        out["invites"] = [_invite_view(i) for i in pending]

    return jsonify(out)


@workspace_bp.route("", methods=["PATCH"])
@require_perm("workspace.rename")
def rename_workspace():

    name = text(json_body(), "name")
    if not name or len(name) > 60:
        return {"error": "Name must be 1-60 characters"}, 400

    workspaces_collection.update_one({"_id": _oid(g.workspace_id)}, {"$set": {"name": name}})
    return {"message": "updated", "name": name}


# ---------- invites (link based: the owner copies the link and sends it) ----------

@workspace_bp.route("/invites", methods=["POST"])
@require_perm("team.invite")
@rate_limit("invite-create", 20, per_user=True)
def create_invite():

    data = json_body()
    email = text(data, "email").lower()
    role = data.get("role") or "member"
    if not isinstance(role, str):
        return {"error": "You cannot invite someone with that role"}, 403

    if not EMAIL_RE.match(email):
        return {"error": "A valid email is required"}, 400

    if not verification.is_verified(g.user):
        return {"error": "Confirm your own email address first (check your inbox, or use Resend on the dashboard), then you can invite people."}, 403

    if role not in assignable_roles(g.role):
        return {"error": "You cannot invite someone with that role"}, 403

    existing = users_collection.find_one({"email": email}, {"_id": 1})
    if existing:
        m = get_membership(existing["_id"])
        if m and m["workspace_id"] == g.workspace_id:
            return {"error": "This person is already in your workspace"}, 409
        if m and not workspace_is_empty_and_solo(m["workspace_id"], str(existing["_id"])):
            return {"error": "This person already belongs to another team with data, so they cannot be moved. Ask them to use a different email."}, 409

    # a newer invite replaces an older pending one for the same email
    invites_collection.update_many(
        {"workspace_id": g.workspace_id, "email": email, "status": "pending"},
        {"$set": {"status": "revoked"}},
    )

    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=Config.INVITE_TTL_DAYS)
    doc = {
        "workspace_id": g.workspace_id, "email": email, "role": role,
        "token_hash": hash_token(token), "invited_by": g.user_id, "status": "pending",
        "created_at": now(), "expires_at": expires.isoformat(),
        "email_status": "queued" if mailer.enabled() else "disabled",
    }
    res = invites_collection.insert_one(doc)
    doc["_id"] = res.inserted_id

    activity.log("invited", "invite", res.inserted_id, after={"email": email, "role": role}, label=email)

    # The raw token is shown only now; only its hash is stored.
    invite_url = f"{Config.FRONTEND_URL}/register?invite={token}"
    ws = workspaces_collection.find_one({"_id": _oid(g.workspace_id)})
    ws_name = mailer.one_line((ws or {}).get("name", "a workspace"))
    inviter = mailer.one_line(g.user_name)
    inv_id = res.inserted_id
    mailer.send_email(
        email,
        f"{inviter} invited you to {ws_name}",
        f"{inviter} invited you to join {ws_name} on AI Meeting Tracker as {role}.\n\n"
        f"Join here: {invite_url}\n\n"
        f"Use this email address ({email}) when you sign up. The link works once and expires in {Config.INVITE_TTL_DAYS} days.",
        on_done=lambda ok: invites_collection.update_one({"_id": inv_id}, {"$set": {"email_status": "sent" if ok else "failed"}}),
    )

    view = _invite_view(doc)
    view["invite_url"] = invite_url
    view["email_enabled"] = mailer.enabled()
    return jsonify(view), 201


@workspace_bp.route("/invites/<invite_id>", methods=["DELETE"])
@require_perm("team.invite")
def revoke_invite(invite_id):

    oid = _oid(invite_id)
    if not oid:
        return {"error": "Invalid id"}, 400

    r = invites_collection.update_one(
        {"_id": oid, "workspace_id": g.workspace_id, "status": "pending"},
        {"$set": {"status": "revoked"}},
    )
    if r.matched_count == 0:
        return {"error": "Invite not found"}, 404
    return {"message": "revoked"}


@workspace_bp.route("/invites/accept", methods=["POST"])
@login_required
@rate_limit("invite-accept", 10)
def accept_invite():
    """For someone who ALREADY has an account and opens an invite link."""

    token = text(json_body(), "token")
    inv, err = find_valid_invite(token)
    if err:
        return {"error": err}, 400
    if inv["email"] != g.user_email:
        return {"error": "This invite was sent to a different email address"}, 403

    current = get_membership(g.user_id)
    if current and current["workspace_id"] == inv["workspace_id"]:
        return {"error": "You are already in this workspace"}, 409

    if current:
        if not workspace_is_empty_and_solo(current["workspace_id"], g.user_id):
            return {"error": "Your account already has a team with data. Leave it first or use another email."}, 409
        # discard the empty personal workspace
        memberships_collection.delete_one({"_id": current["_id"]})
        workspaces_collection.delete_one({"_id": _oid(current["workspace_id"])})

    claimed = invites_collection.update_one(
        {"_id": inv["_id"], "status": "pending"},
        {"$set": {"status": "accepted", "accepted_by": g.user_id, "accepted_at": now()}},
    )
    if claimed.modified_count != 1:
        create_personal_workspace(g.user)
        return {"error": "Invite is invalid or has expired"}, 400

    add_member(inv["workspace_id"], g.user_id, inv["role"])
    return {"message": "joined", "role": inv["role"]}


# ---------- members ----------

@workspace_bp.route("/members/<user_id>", methods=["PATCH"])
@require_perm("team.manage")
def change_role(user_id):

    role = json_body().get("role")
    if not isinstance(role, str) or role not in assignable_roles(g.role):
        return {"error": "You cannot give that role"}, 403

    target = _member(user_id)
    if not target:
        return {"error": "Member not found"}, 404
    if str(user_id) == g.user_id:
        return {"error": "You cannot change your own role"}, 400
    if not can_manage_target(g.role, target["role"]):
        return {"error": "You cannot change this member"}, 403

    memberships_collection.update_one({"_id": target["_id"]}, {"$set": {"role": role}})
    activity.log("role_changed", "member", user_id, before={"role": target["role"]}, after={"role": role}, label=_name(user_id))
    notify_here(user_id, "role_changed", "Your role was changed", f"{g.user_name} made you {role}.", link="/team")
    return {"message": "updated", "role": role}


@workspace_bp.route("/members/<user_id>/reset-2fa", methods=["POST"])
@require_perm("team.manage")
def reset_member_2fa(user_id):
    """For a teammate who lost their phone and recovery codes. Same hierarchy as removing someone."""
    target = _member(user_id)
    if not target:
        return {"error": "Member not found"}, 404
    if not can_manage_target(g.role, target["role"]):
        return {"error": "You cannot change this member"}, 403
    user = users_collection.find_one({"_id": _oid(user_id)})
    if not user or not user.get("totp_enabled"):
        return {"error": "This person does not use two-factor login"}, 400

    users_collection.update_one({"_id": user["_id"]}, {
        "$set": {"totp_enabled": False, "pwd_changed_at": int(datetime.now(timezone.utc).timestamp())},
        "$unset": {"totp_secret_enc": "", "totp_pending_enc": "", "totp_last_step": "", "recovery_codes": ""}})
    activity.log("2fa_reset", "member", user_id, label=user.get("name"))
    notify_here(user_id, "security", "Your two-factor login was reset", f"{g.user_name} turned off two-factor login for your account. You can turn it on again in Profile.", link="/profile")
    return {"message": "Two-factor login was reset"}


def _release(user_id):
    """Remove a membership; the person keeps their account in a fresh personal workspace."""
    memberships_collection.delete_one({"workspace_id": g.workspace_id, "user_id": str(user_id)})
    detach_user_data(g.workspace_id, str(user_id))
    user = users_collection.find_one({"_id": _oid(user_id)})
    if user:
        create_personal_workspace(user)


@workspace_bp.route("/members/<user_id>", methods=["DELETE"])
@require_perm("team.manage")
def remove_member(user_id):

    target = _member(user_id)
    if not target:
        return {"error": "Member not found"}, 404
    if str(user_id) == g.user_id:
        return {"error": "Use 'leave workspace' to remove yourself"}, 400
    if not can_manage_target(g.role, target["role"]):
        return {"error": "You cannot remove this member"}, 403

    label = _name(user_id)
    _release(user_id)
    activity.log("removed", "member", user_id, before={"role": target["role"]}, label=label)
    return {"message": "removed"}


@workspace_bp.route("/leave", methods=["POST"])
@require_perm("team.view")
def leave_workspace():

    if g.role == "owner":
        return {"error": "Owners cannot leave. Transfer ownership first."}, 400

    activity.log("left", "member", g.user_id, before={"role": g.role}, label=g.user_name)
    _release(g.user_id)
    return {"message": "left"}


@workspace_bp.route("/transfer", methods=["POST"])
@require_perm("workspace.transfer")
def transfer_ownership():

    target_id = (json_body()).get("user_id")
    target = _member(target_id) if target_id else None
    if not target or str(target_id) == g.user_id:
        return {"error": "Choose another member of this workspace"}, 400

    memberships_collection.update_one({"_id": target["_id"]}, {"$set": {"role": "owner"}})
    memberships_collection.update_one(
        {"workspace_id": g.workspace_id, "user_id": g.user_id}, {"$set": {"role": "admin"}}
    )
    workspaces_collection.update_one({"_id": _oid(g.workspace_id)}, {"$set": {"owner_id": str(target_id)}})
    activity.log("ownership_transferred", "workspace", g.workspace_id, after={"new_owner": str(target_id)}, label=_name(target_id))
    notify_here(target_id, "role_changed", "You are now the owner", f"{g.user_name} transferred ownership to you.", link="/team")
    return {"message": "transferred"}
