import hmac
from datetime import date
from bson.objectid import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, jsonify, request, g
from config import Config
from database.db import notifications_collection, activity_collection, actions_collection, meetings_collection
from middleware.auth_middleware import login_required, require_perm
from services.notify import notify
from utils.dates import parse_deadline
from utils.timeutil import parse_when, iso, fmt_when
from datetime import datetime, timezone, timedelta

notifications_bp = Blueprint("notifications", __name__)
activity_bp = Blueprint("activity", __name__)
jobs_bp = Blueprint("jobs", __name__)


# ---------- in-app notifications (each user sees only their own) ----------

@notifications_bp.route("", methods=["GET"])
@login_required
def list_notifications():
    items = list(notifications_collection.find({"user_id": g.user_id}).sort("_id", -1).limit(30))
    for n in items:
        n["_id"] = str(n["_id"])
        n.pop("user_id", None)
    unread = notifications_collection.count_documents({"user_id": g.user_id, "read": False})
    return jsonify({"items": items, "unread": unread})


@notifications_bp.route("/read-all", methods=["POST"])
@login_required
def read_all():
    notifications_collection.update_many({"user_id": g.user_id, "read": False}, {"$set": {"read": True}})
    return {"message": "ok"}


@notifications_bp.route("/<nid>/read", methods=["POST"])
@login_required
def read_one(nid):
    try:
        oid = ObjectId(nid)
    except (InvalidId, TypeError):
        return {"error": "Invalid id"}, 400
    r = notifications_collection.update_one({"_id": oid, "user_id": g.user_id}, {"$set": {"read": True}})
    if r.matched_count == 0:
        return {"error": "Not found"}, 404
    return {"message": "ok"}


# ---------- activity log (managers and above) ----------

@activity_bp.route("", methods=["GET"])
@require_perm("activity.view")
def list_activity():
    try:
        limit = min(max(int(request.args.get("limit", 100)), 1), 200)
    except ValueError:
        limit = 100
    rows = list(activity_collection.find({"workspace_id": g.workspace_id}).sort("_id", -1).limit(limit))
    for r in rows:
        r["_id"] = str(r["_id"])
        r.pop("workspace_id", None)
    return jsonify(rows)


# ---------- reminders: called by a free external cron (Render free sleeps) ----------

def _cron_guard():
    """None when the caller presented the right secret, otherwise the error response."""
    secret = Config.CRON_SECRET
    if not secret:
        return {"error": "Scheduled jobs are disabled (CRON_SECRET not set)"}, 404
    if not hmac.compare_digest(request.headers.get("X-Cron-Secret", ""), secret):
        return {"error": "Unauthorized"}, 401
    return None


@jobs_bp.route("/digest", methods=["POST"])
def weekly_digest():
    denied = _cron_guard()
    if denied:
        return denied
    from services.digest import run_digest
    return run_digest()


@jobs_bp.route("/reminders", methods=["POST"])
def send_reminders():
    denied = _cron_guard()
    if denied:
        return denied

    today = date.today()
    sent = {"due_soon": 0, "overdue": 0, "meeting_soon": 0}

    # each (task, deadline) gets at most one "due soon" and one "overdue" reminder
    for a in actions_collection.find({"status": {"$ne": "Done"}, "assignee_id": {"$ne": None}}):
        d = parse_deadline(a.get("deadline"))
        if not d:
            continue
        key = a["deadline"]
        if d < today and a.get("reminded_overdue") != key:
            kind, flag, title = "overdue", "reminded_overdue", "Task overdue"
        elif 0 <= (d - today).days <= 1 and a.get("reminded_due") != key:
            kind, flag, title = "due_soon", "reminded_due", "Task due soon"
        else:
            continue
        actions_collection.update_one({"_id": a["_id"]}, {"$set": {flag: key}})
        notify(a["assignee_id"], kind, title, f"{a.get('task')}\nDeadline: {key}",
               workspace_id=a.get("workspace_id"))
        sent[kind] += 1

    # meetings that start within the next hour (once per meeting)
    now = datetime.now(timezone.utc)
    soon = meetings_collection.find({
        "status": "scheduled", "reminded_start": {"$ne": True},
        "scheduled_at": {"$gte": iso(now), "$lte": iso(now + timedelta(hours=1))},
    })
    for m in soon:
        meetings_collection.update_one({"_id": m["_id"]}, {"$set": {"reminded_start": True}})
        body = f"{m.get('title')}\n{fmt_when(m['scheduled_at'], m.get('timezone', 'UTC'))}"
        if m.get("meet_link"):
            body += f"\nJoin: {m['meet_link']}"
        for uid in {m.get("organizer_id"), *(m.get("attendee_ids") or [])}:
            notify(uid, "meeting_soon", "Meeting starting soon", body, link=f"/meetings/{m['_id']}", workspace_id=m.get("workspace_id"))
        sent["meeting_soon"] += 1

    return sent
