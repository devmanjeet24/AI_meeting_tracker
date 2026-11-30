from collections import Counter
from services.workspace_service import workspace_members
from datetime import datetime, timedelta, timezone
from flask import Blueprint, jsonify, g
from database.db import actions_collection, meetings_collection
from middleware.auth_middleware import require_perm
from utils.access import meeting_scope, action_scope
from utils.dates import is_overdue, parse_deadline

stats_bp = Blueprint("stats", __name__)


@stats_bp.route("/overview", methods=["GET"])
@require_perm("stats.view")
def overview():

    # scheduled / cancelled meetings have no outcome yet, so they are not counted
    meetings = list(meetings_collection.find({"$and": [meeting_scope(), {"status": {"$nin": ["scheduled", "cancelled"]}}]}))
    actions = list(actions_collection.find(action_scope()))

    by_status = Counter(a.get("status", "Pending") for a in actions)
    by_priority = Counter(a.get("priority", "Medium") for a in actions)
    by_type = Counter(m.get("type") or "Other" for m in meetings)
    sentiment = Counter(m.get("sentiment") for m in meetings if m.get("sentiment"))

    owners = Counter(a.get("owner") for a in actions if a.get("owner") and a.get("status") != "Done")

    topics = Counter()
    for m in meetings:
        for t in m.get("topics", []) or []:
            topics[str(t).lower()] += 1

    # meetings per week for the last 8 weeks (oldest first)
    today = datetime.now(timezone.utc).date()
    week_start = today - timedelta(days=today.weekday())
    weeks = []
    for i in range(7, -1, -1):
        start = week_start - timedelta(weeks=i)
        weeks.append({"week": start.isoformat(), "meetings": 0})
    index = {w["week"]: w for w in weeks}
    for m in meetings:
        try:
            d = datetime.fromisoformat(m["created_at"]).date()
        except (KeyError, ValueError):
            continue
        key = (d - timedelta(days=d.weekday())).isoformat()
        if key in index:
            index[key]["meetings"] += 1

    upcoming = []
    for a in actions:
        d = parse_deadline(a.get("deadline"))
        if d and a.get("status") != "Done" and 0 <= (d - today).days <= 7:
            upcoming.append({"_id": str(a["_id"]), "task": a.get("task"), "deadline": a.get("deadline")})

    total = len(actions)

    return jsonify({
        "meetings": len(meetings),
        "actions": total,
        "pending": by_status.get("Pending", 0),
        "in_progress": by_status.get("In Progress", 0),
        "done": by_status.get("Done", 0),
        "overdue": sum(1 for a in actions if is_overdue(a)),
        "completion_rate": round(by_status.get("Done", 0) / total * 100) if total else 0,
        "by_priority": dict(by_priority),
        "by_type": dict(by_type),
        "sentiment": dict(sentiment),
        "top_owners": [{"owner": o, "open": c} for o, c in owners.most_common(5)],
        "top_topics": [{"topic": t, "count": c} for t, c in topics.most_common(8)],
        "weekly": weeks,
        "due_soon": upcoming[:5],
    })


def _dt(value):
    try:
        d = datetime.fromisoformat(value)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


@stats_bp.route("/team", methods=["GET"])
@require_perm("stats.team")
def team_insights():
    """Who is carrying what. Managers and above only (it shows everyone's workload)."""
    now = datetime.now(timezone.utc)
    members = [m for m in workspace_members(g.workspace_id) if m["role"] != "viewer"]
    per = {m["user_id"]: {
        "user_id": m["user_id"], "name": m["name"], "role": m["role"],
        "open": 0, "in_progress": 0, "overdue": 0, "done_30d": 0, "done_total": 0, "_days": [],
    } for m in members}

    unassigned = 0
    week_start = (now - timedelta(days=now.weekday())).date()
    weeks = {(week_start - timedelta(weeks=i)).isoformat(): 0 for i in range(7, -1, -1)}

    for a in actions_collection.find({"workspace_id": g.workspace_id}):
        row = per.get(a.get("assignee_id"))
        done = a.get("status") == "Done"
        completed = _dt(a.get("completed_at")) if done else None

        if done and completed:
            key = (completed.date() - timedelta(days=completed.weekday())).isoformat()
            if key in weeks:
                weeks[key] += 1

        if not row:
            if not done:
                unassigned += 1
            continue

        if done:
            row["done_total"] += 1
            if completed and (now - completed).days <= 30:
                row["done_30d"] += 1
            created = _dt(a.get("created_at"))
            if completed and created and completed >= created:
                row["_days"].append((completed - created).total_seconds() / 86400)
        else:
            row["open"] += 1
            if a.get("status") == "In Progress":
                row["in_progress"] += 1
            if is_overdue(a):
                row["overdue"] += 1

    out = []
    for r in per.values():
        days = r.pop("_days")
        r["avg_days_to_complete"] = round(sum(days) / len(days), 1) if days else None
        out.append(r)
    out.sort(key=lambda r: (-r["open"], r["name"].lower()))

    return jsonify({
        "members": out,
        "unassigned_open": unassigned,
        "completed_by_week": [{"week": k, "completed": v} for k, v in weeks.items()],
        "totals": {
            "open": sum(r["open"] for r in out) + unassigned,
            "overdue": sum(r["overdue"] for r in out),
            "done_30d": sum(r["done_30d"] for r in out),
        },
    })
