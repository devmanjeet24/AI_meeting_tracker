from datetime import datetime, timezone
from bson.objectid import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, jsonify, request, g
from utils.payload import json_body, text
from database.db import comments_collection, actions_collection, meetings_collection
from middleware.auth_middleware import require_perm
from services import activity
from services.notify import notify_here
from services.workspace_service import workspace_members
from utils.access import action_scope, meeting_scope
from utils.rbac import is_manager_up
from utils.ratelimit import rate_limit

comment_bp = Blueprint("comments", __name__)

TYPES = ("action", "meeting")
MAX_LEN = 2000


def _oid(v):
    try:
        return ObjectId(v)
    except (InvalidId, TypeError):
        return None


def _load(object_type, object_id):
    """The object, only if the CURRENT user may see it. Same scopes as everywhere else."""
    oid = _oid(object_id)
    if object_type not in TYPES or not oid:
        return None
    if object_type == "action":
        return actions_collection.find_one({**action_scope(), "_id": oid})
    return meetings_collection.find_one({**meeting_scope(), "_id": oid})


def _can_see(member, object_type, obj):
    """Could this other member see the object? (so a mention never leaks it)"""
    if is_manager_up(member["role"]):
        return True
    uid = member["user_id"]
    if object_type == "action":
        return obj.get("assignee_id") == uid
    return uid in (obj.get("attendee_ids") or []) or obj.get("organizer_id") == uid


def _view(c):
    c = dict(c)
    c["_id"] = str(c["_id"])
    c.pop("workspace_id", None)
    return c


@comment_bp.route("", methods=["GET"])
@require_perm("comment.read")
def list_comments():
    obj = _load(request.args.get("object_type"), request.args.get("object_id"))
    if not obj:
        return {"error": "Not found"}, 404
    rows = comments_collection.find({
        "workspace_id": g.workspace_id,
        "object_type": request.args["object_type"],
        "object_id": request.args["object_id"],
    }).sort("created_at", 1).limit(500)
    return jsonify([_view(c) for c in rows])


@comment_bp.route("", methods=["POST"])
@require_perm("comment.write")
@rate_limit("comment", 30, per_user=True)
def add_comment():
    data = json_body()
    object_type, object_id = data.get("object_type"), data.get("object_id")
    obj = _load(object_type, object_id)
    if not obj:
        return {"error": "Not found"}, 404

    body = text(data, "body")
    if not body:
        return {"error": "Comment cannot be empty"}, 400
    if len(body) > MAX_LEN:
        return {"error": f"Comment is too long (max {MAX_LEN} characters)"}, 400

    members = {m["user_id"]: m for m in workspace_members(g.workspace_id)}
    mentions = []
    wanted = data.get("mentions")
    for uid in wanted if isinstance(wanted, list) else []:
        if isinstance(uid, str) and uid in members and uid != g.user_id and uid not in mentions:
            mentions.append(uid)

    doc = {
        "workspace_id": g.workspace_id, "object_type": object_type, "object_id": str(object_id),
        "author_id": g.user_id, "author_name": g.user_name, "body": body, "mentions": mentions,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    doc["_id"] = comments_collection.insert_one(doc).inserted_id

    label = obj.get("task") if object_type == "action" else obj.get("title")
    link = "/actions" if object_type == "action" else f"/meetings/{object_id}"
    snippet = body if len(body) <= 140 else body[:140] + "..."

    # mentioned people first (only if they can actually see the thing), then the people who own it
    told = set()
    for uid in mentions:
        if _can_see(members[uid], object_type, obj):
            notify_here(uid, "mention", f"{g.user_name} mentioned you", f"{label}\n{snippet}", link=link)
            told.add(uid)
    owners = [obj.get("assignee_id"), obj.get("created_by")] if object_type == "action" else [obj.get("organizer_id")]
    for uid in owners:
        if uid and uid not in told and uid in members:
            notify_here(uid, "comment", f"New comment from {g.user_name}", f"{label}\n{snippet}", link=link)
            told.add(uid)

    activity.log("commented", object_type, object_id, label=label)
    return jsonify(_view(doc)), 201


@comment_bp.route("/<comment_id>", methods=["DELETE"])
@require_perm("comment.write")
def delete_comment(comment_id):
    oid = _oid(comment_id)
    if not oid:
        return {"error": "Invalid id"}, 400
    c = comments_collection.find_one({"_id": oid, "workspace_id": g.workspace_id})
    if not c:
        return {"error": "Not found"}, 404
    # the author may delete their own comment; managers and above may delete any
    if c["author_id"] != g.user_id and not is_manager_up(g.role):
        return {"error": "You can only delete your own comments"}, 403
    comments_collection.delete_one({"_id": oid})
    return {"message": "deleted"}
