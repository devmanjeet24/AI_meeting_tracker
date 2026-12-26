import csv
import io
from datetime import datetime, timezone
from flask import Blueprint, jsonify, request, g, Response
from utils.payload import json_body, text
from database.db import actions_collection, meetings_collection, comments_collection
from bson.objectid import ObjectId
from bson.errors import InvalidId
from middleware.auth_middleware import require_perm
from services import activity
from services.notify import notify_here
from services.workspace_service import workspace_members, member_ids
from utils.access import action_scope, meeting_scope
from datetime import date
from utils.dates import is_overdue, parse_deadline
from utils.rbac import can

action_bp = Blueprint("actions", __name__)

MANAGER_FIELDS = {"status", "priority", "deadline", "owner", "task", "assignee_id"}
STATUSES = ("Pending", "In Progress", "Done")
PRIORITIES = ("High", "Medium", "Low")


def _oid(value):
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


def _validate(changes):
    if "status" in changes and changes["status"] not in STATUSES:
        return "Invalid status"
    if "priority" in changes and changes["priority"] not in PRIORITIES:
        return "Invalid priority"
    for key, limit in (("task", 500), ("owner", 120), ("deadline", 60)):
        if key in changes and not isinstance(changes[key], str):
            return f"{key} must be text"
        if key in changes and len(changes[key]) > limit:
            return f"{key} is too long (max {limit} characters)"
    if "task" in changes and not changes["task"].strip():
        return "Task cannot be empty"
    return None


def _titles():
    # titles are not sensitive; the link is only offered when the meeting is visible
    return {
        str(m["_id"]): m.get("title")
        for m in meetings_collection.find({"workspace_id": g.workspace_id}, {"title": 1})
    }


def _resolve_assignee(changes):
    """Validate assignee_id and keep the display `owner` in sync. Returns error or None."""
    if "assignee_id" not in changes:
        return None
    aid = changes["assignee_id"]
    if aid is not None and not isinstance(aid, str):
        return "assignee must be a member of your workspace"
    if aid in (None, ""):
        changes["assignee_id"] = None
        return None
    members = {m["user_id"]: m for m in workspace_members(g.workspace_id)}
    if aid not in members:
        return "assignee must be a member of your workspace"
    if members[aid]["role"] == "viewer":
        return "viewers cannot be assigned tasks"
    changes["owner"] = members[aid]["name"]
    return None


@action_bp.route("", methods=["GET"])
@require_perm("action.read")
def get_actions():

    query = action_scope()
    if request.args.get("mine") in ("1", "true"):
        query["assignee_id"] = g.user_id   # "My Tasks": only what is assigned to me, whatever my role
    actions = list(actions_collection.find(query).sort("_id", -1))
    titles = _titles()
    names = {m["user_id"]: m["name"] for m in workspace_members(g.workspace_id)}

    if g.role in ("member", "viewer"):
        visible = {str(m["_id"]) for m in meetings_collection.find(meeting_scope(), {"_id": 1})}
    else:
        visible = None

    counts = {}
    for c in comments_collection.find({"workspace_id": g.workspace_id, "object_type": "action"}, {"object_id": 1}):
        counts[c["object_id"]] = counts.get(c["object_id"], 0) + 1

    for a in actions:
        a["_id"] = str(a["_id"])
        a["comment_count"] = counts.get(a["_id"], 0)
        a["meeting_title"] = titles.get(a.get("meeting_id"))
        a["meeting_accessible"] = visible is None or a.get("meeting_id") in visible
        a["assignee_name"] = names.get(a.get("assignee_id"))
        a["overdue"] = is_overdue(a)
        d = parse_deadline(a.get("deadline"))
        a["due_in_days"] = (d - date.today()).days if d else None

    return jsonify(actions)


@action_bp.route("", methods=["POST"])
@require_perm("action.create")
def create_action():

    data = json_body()
    task = text(data, "task")

    if not task:
        return {"error": "Task is required"}, 400

    extra = {"assignee_id": data.get("assignee_id"), "owner": data.get("owner") or "", "deadline": data.get("deadline") or "", "task": task}
    err = _validate(extra) or _resolve_assignee(extra)
    if err:
        return {"error": err}, 400

    meeting_id = data.get("meeting_id")
    if meeting_id is not None:
        oid = _oid(meeting_id) if isinstance(meeting_id, str) else None
        if not oid or not meetings_collection.find_one({**meeting_scope(), "_id": oid}, {"_id": 1}):
            return {"error": "Meeting not found"}, 404

    doc = {
        "task": task,
        "owner": extra["owner"],
        "assignee_id": extra["assignee_id"],
        "priority": data.get("priority") if data.get("priority") in PRIORITIES else "Medium",
        "deadline": extra["deadline"],
        "status": "Pending",
        "meeting_id": meeting_id,
        "workspace_id": g.workspace_id,
        "created_by": g.user_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    result = actions_collection.insert_one(doc)
    doc["_id"] = str(result.inserted_id)
    activity.log("created", "action", doc["_id"], after={"task": task, "assignee_id": doc["assignee_id"]}, label=task)
    if doc["assignee_id"]:
        notify_here(doc["assignee_id"], "task_assigned", "New task assigned to you",
                    f"{task}\nDue: {doc['deadline'] or 'no deadline'}")

    return jsonify(doc), 201


def _csv_safe(value):
    """Spreadsheet apps run cells that start with = + - @ as formulas: neutralise them."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


@action_bp.route("/export", methods=["GET"])
@require_perm("action.read")
def export_actions():

    titles = _titles()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Task", "Owner", "Priority", "Deadline", "Status", "Meeting"])

    for a in actions_collection.find(action_scope()).sort("_id", -1):
        writer.writerow([_csv_safe(v) for v in (
            a.get("task"), a.get("owner"), a.get("priority"), a.get("deadline"),
            a.get("status"), titles.get(a.get("meeting_id"), ""),
        )])

    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": 'attachment; filename="action-items.csv"'},
    )


@action_bp.route("/<id>", methods=["PATCH"])
@require_perm("action.status")
def update_action(id):

    data = json_body()
    changes = {k: v for k, v in data.items() if k in MANAGER_FIELDS}

    if not changes:
        return {"error": "Nothing to update"}, 400

    oid = _oid(id)
    if not oid:
        return {"error": "Invalid id"}, 400

    # action_scope() already limits a member to tasks assigned to them (others look like 404)
    action = actions_collection.find_one({**action_scope(), "_id": oid})
    if not action:
        return {"error": "Action not found"}, 404

    if not can(g.role, "action.edit"):
        # members may change the status of their own task, nothing else
        if set(changes) != {"status"}:
            return {"error": "You can only update the status of your own tasks"}, 403
        if action.get("status") == "Done" and changes["status"] != "Done":
            return {"error": "Only a manager can reopen a completed task"}, 403

    problem = _validate(changes) or _resolve_assignee(changes)
    if problem:
        return {"error": problem}, 400

    update = {"$set": changes}
    if "status" in changes and changes["status"] != action.get("status"):
        if changes["status"] == "Done":
            changes["completed_at"] = datetime.now(timezone.utc).isoformat()
        else:
            update["$unset"] = {"completed_at": ""}

    actions_collection.update_one({"_id": oid}, update)

    before = {k: action.get(k) for k in changes if k != "completed_at"}
    after = {k: v for k, v in changes.items() if k != "completed_at"}
    if before != after:
        verb = "status_changed" if set(after) == {"status"} else "updated"
        activity.log(verb, "action", id, before=before, after=after, label=action.get("task"))

    new_assignee = changes.get("assignee_id")
    if new_assignee and new_assignee != action.get("assignee_id"):
        notify_here(new_assignee, "task_assigned", "New task assigned to you", action.get("task", ""))

    if "status" in changes and changes["status"] != action.get("status"):
        if changes["status"] == "Done":
            notify_here(action.get("created_by"), "task_done", f"{g.user_name} completed a task", action.get("task", ""), link="/actions")
        elif action.get("status") == "Done":
            notify_here(action.get("assignee_id"), "task_reopened", f"{g.user_name} reopened a task", action.get("task", ""))

    return {"message": "updated"}


@action_bp.route("/<id>", methods=["DELETE"])
@require_perm("action.delete")
def delete_action(id):

    oid = _oid(id)
    if not oid:
        return {"error": "Invalid id"}, 400

    existing = actions_collection.find_one({**action_scope(), "_id": oid})
    result = actions_collection.delete_one({**action_scope(), "_id": oid})

    if result.deleted_count == 0:
        return {"error": "Action not found"}, 404

    comments_collection.delete_many({"workspace_id": g.workspace_id, "object_type": "action", "object_id": id})
    activity.log("deleted", "action", id, label=(existing or {}).get("task"))
    return {"message": "deleted"}
