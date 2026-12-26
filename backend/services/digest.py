"""Weekly digest email: one short, personal summary per person. Only people with something to report get one."""
from datetime import datetime, timedelta, timezone
from config import Config
from database.db import users_collection, memberships_collection, actions_collection, meetings_collection
from services import mailer
from utils.dates import is_overdue, parse_deadline
from utils.timeutil import iso, fmt_when, parse_when

GAP_DAYS = 6      # never send the same person two digests within 6 days
SHOW = 8          # lines per section; the rest become "...and N more"


def _lines(items, fmt):
    out = [f"- {fmt(i)}" for i in items[:SHOW]]
    if len(items) > SHOW:
        out.append(f"- ...and {len(items) - SHOW} more")
    return out


def build_digest(name, tasks, meetings, done_last_week, today):
    one = mailer.one_line
    overdue = [t for t in tasks if is_overdue(t, today)]
    soon = [t for t in tasks if t not in overdue and (parse_deadline(t.get("deadline")) or today + timedelta(days=99)) <= today + timedelta(days=7)]
    later = [t for t in tasks if t not in overdue and t not in soon]
    task_line = lambda t: f"{one(t.get('task'))}" + (f" (due {one(t['deadline'])})" if t.get("deadline") else "")

    parts = [f"Hi {one(name)},", "", "Here is your week in AI Meeting Tracker.", ""]
    if overdue:
        parts += [f"Overdue ({len(overdue)})"] + _lines(overdue, task_line) + [""]
    if soon:
        parts += [f"Due in the next 7 days ({len(soon)})"] + _lines(soon, task_line) + [""]
    if later:
        parts += [f"Other open tasks ({len(later)})"] + _lines(later, task_line) + [""]
    if meetings:
        parts += [f"Meetings in the next 7 days ({len(meetings)})"]
        parts += _lines(meetings, lambda m: f"{one(m.get('title'))}: {fmt_when(m['scheduled_at'], m.get('timezone', 'UTC'))}"
                        + (f" - {one(m['meet_link'])}" if m.get("meet_link") else ""))
        parts += [""]
    if done_last_week:
        parts += [f"You finished {done_last_week} task{'s' if done_last_week != 1 else ''} in the last 7 days. Nice work.", ""]
    parts += [f"Open your tasks: {Config.FRONTEND_URL}/my-tasks", "",
              "You can turn this weekly email off on your Profile page."]
    return "Your week: " + (f"{len(overdue)} overdue, " if overdue else "") + f"{len(tasks)} open", "\n".join(parts)


def run_digest(now=None):
    now = now or datetime.now(timezone.utc)
    result = {"sent": 0, "skipped_recently": 0, "nothing_to_report": 0, "no_email_configured": 0}

    for user in users_collection.find({"email_digest": {"$ne": False}, "email_notifications": {"$ne": False}, "email_verified": {"$ne": False}}):
        last = parse_when(user.get("last_digest_at") or "")
        if last and now - last < timedelta(days=GAP_DAYS):
            result["skipped_recently"] += 1
            continue

        uid = str(user["_id"])
        member = memberships_collection.find_one({"user_id": uid})
        if not member:
            continue
        ws = member["workspace_id"]

        tasks = list(actions_collection.find({"workspace_id": ws, "assignee_id": uid, "status": {"$ne": "Done"}}))
        meetings = list(meetings_collection.find({
            "workspace_id": ws, "status": "scheduled",
            "scheduled_at": {"$gte": iso(now), "$lte": iso(now + timedelta(days=7))},
            "$or": [{"organizer_id": uid}, {"attendee_ids": uid}],
        }).sort("scheduled_at", 1))
        done = sum(1 for a in actions_collection.find({"workspace_id": ws, "assignee_id": uid, "status": "Done"})
                   if (parse_when(a.get("completed_at") or "") or datetime.min.replace(tzinfo=timezone.utc)) >= now - timedelta(days=7))

        if not tasks and not meetings and not done:
            result["nothing_to_report"] += 1
            continue
        if not mailer.enabled():
            result["no_email_configured"] += 1
            continue

        subject, body = build_digest(user.get("name") or "there", tasks, meetings, done, now.date())
        mailer.send_email(user["email"], subject, body)
        users_collection.update_one({"_id": user["_id"]}, {"$set": {"last_digest_at": now.isoformat()}})
        result["sent"] += 1

    return result
