import re
from datetime import datetime, timezone, timedelta
from config import Config
from urllib.parse import urlparse
from flask import Blueprint, request, jsonify, g, Response
from utils.payload import json_body, text
from database.db import meetings_collection, actions_collection, users_collection, comments_collection
from services.ai_service import process_meeting_notes, ask_about_meeting
from services.workspace_service import workspace_members, member_ids
from services import activity
from services.notify import notify_here
from middleware.auth_middleware import require_perm
from utils.access import meeting_scope, action_scope
from utils.rbac import is_manager_up
from utils.ratelimit import rate_limit
from utils import ics as icsutil
from utils.timeutil import parse_when, fmt_when, iso, end_of, TZ_RE, FREQUENCIES, occurrences, valid_zone
from services import google_calendar as gcal
import uuid
from bson.objectid import ObjectId
from bson.errors import InvalidId

meeting_bp = Blueprint("meeting", __name__)

EDITABLE = {"title", "type", "participants", "tags", "pinned", "notes", "summary", "decisions", "attendee_ids",
            "scheduled_at", "timezone", "duration_min", "meet_link", "agenda"}
SCHEDULE_FIELDS = {"scheduled_at", "timezone", "duration_min"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _oid(value):
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        return None


def _serialize(doc, keep_rsvp=False):
    doc["_id"] = str(doc["_id"])
    if not keep_rsvp:
        doc.pop("rsvp", None)       # answers are shown only on the meeting page, and only as allowed there
    return doc


def _rsvp_view(meeting):
    """Managers see everyone's answer; an attendee only sees their own."""
    answers = meeting.get("rsvp") or {}
    if is_manager_up(g.role):
        return answers
    return {g.user_id: answers[g.user_id]} if g.user_id in answers else {}


def _get_visible(meeting_id):
    """The meeting only if it is in this workspace AND this role may see it."""
    oid = _oid(meeting_id)
    if not oid:
        return None
    return meetings_collection.find_one({**meeting_scope(), "_id": oid})


def _clean_list(value):
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def _clean_attendees(value):
    """Keep only ids of real members of this workspace. Returns (ids, error)."""
    ids = _clean_list(value)
    valid = member_ids(g.workspace_id)
    bad = [i for i in ids if i not in valid]
    if bad:
        return None, "attendee_ids must be members of your workspace"
    return list(dict.fromkeys(ids)), None


def _match_assignee(owner_name, members):
    """Exact (case-insensitive) match of the AI's owner name to a member's full name or email.
    Anything fuzzier is left unassigned for a person to choose: never guess who gets a task."""
    n = (owner_name or "").strip().lower()
    if not n:
        return None
    hits = [m for m in members if m["name"].strip().lower() == n or m["email"].lower() == n]
    return hits[0]["user_id"] if len(hits) == 1 else None


def _notify_attendees(ids, meeting_id, title):
    for uid in ids:
        notify_here(uid, "meeting_added", "You were added to a meeting", title or "Untitled meeting", link=f"/meetings/{meeting_id}")


def _save_actions(items, meeting_id):
    members = workspace_members(g.workspace_id)
    for a in items or []:
        if not isinstance(a, dict) or not a.get("task"):
            continue
        assignee = _match_assignee(a.get("owner"), members)
        actions_collection.insert_one({
            "task": a.get("task", ""),
            "owner": a.get("owner", ""),
            "assignee_id": assignee,
            "priority": a.get("priority") if a.get("priority") in ("High", "Medium", "Low") else "Medium",
            "deadline": a.get("deadline", ""),
            "status": "Pending",
            "meeting_id": meeting_id,
            "workspace_id": g.workspace_id,
            "created_by": g.user_id,
            "created_at": _now(),
        })
        if assignee:
            notify_here(assignee, "task_assigned", "New task assigned to you", a.get("task", ""))


def _new_meeting_doc(data, attendee_ids, extra=None):
    doc = {
        "title": text(data, "title") or None,
        "notes": text(data, "notes"),
        "participants": _clean_list(data.get("participants")),
        "tags": _clean_list(data.get("tags")),
        "type": text(data, "type") or None,
        "pinned": False,
        "workspace_id": g.workspace_id,
        "organizer_id": g.user_id,
        "attendee_ids": attendee_ids,
        "created_at": _now(),
    }
    doc.update(extra or {})
    return doc


@meeting_bp.route("/create", methods=["POST"])
@require_perm("meeting.create")
def create_meeting():

    data = json_body()

    if not text(data, "title") or not text(data, "notes"):
        return {"error": "title and notes are required"}, 400

    attendees, err = _clean_attendees(data.get("attendee_ids"))
    if err:
        return {"error": err}, 400

    meeting = _new_meeting_doc(data, attendees)
    result = meetings_collection.insert_one(meeting)
    meeting["_id"] = str(result.inserted_id)
    activity.log("created", "meeting", meeting["_id"], after={"title": meeting["title"]}, label=meeting["title"])
    _notify_attendees(attendees, meeting["_id"], meeting["title"])

    return jsonify(meeting)


@meeting_bp.route("/process", methods=["POST"])
@require_perm("meeting.create")
@rate_limit("ai", 20, per_user=True)
def process_meeting():

    data = json_body()
    notes = text(data, "notes")

    if not notes:
        return {"error": "notes are required"}, 400
    if len(notes) > Config.MAX_NOTES_CHARS:
        return {"error": f"Notes are too long (max {Config.MAX_NOTES_CHARS:,} characters)"}, 400

    attendees, err = _clean_attendees(data.get("attendee_ids"))
    if err:
        return {"error": err}, 400

    ai_result = process_meeting_notes(notes)

    if ai_result is None:
        return {"error": "AI processing failed, please try again"}, 502

    meeting_data = _new_meeting_doc({**data, "notes": notes}, attendees, {
        "summary": ai_result.get("summary"),
        "decisions": ai_result.get("decisions", []),
        "topics": ai_result.get("topics", []),
        "sentiment": ai_result.get("sentiment"),
        "risks": ai_result.get("risks", []),
        "follow_up_email": ai_result.get("follow_up_email"),
    })

    result = meetings_collection.insert_one(meeting_data)
    meeting_id = str(result.inserted_id)

    _save_actions(ai_result.get("action_items"), meeting_id)
    activity.log("created", "meeting", meeting_id, after={"title": meeting_data["title"]}, label=meeting_data["title"])
    _notify_attendees(attendees, meeting_id, meeting_data["title"])

    return jsonify({
        "meeting_id": meeting_id,
        "summary": ai_result.get("summary"),
        "decisions": ai_result.get("decisions"),
        "action_items": ai_result.get("action_items"),
    })


@meeting_bp.route("", methods=["GET"])
@require_perm("meeting.read")
def get_meetings():

    query = meeting_scope()

    q = request.args.get("q", "").strip()
    if q:
        rx = {"$regex": re.escape(q), "$options": "i"}
        search = [{"title": rx}, {"summary": rx}, {"notes": rx}, {"tags": rx}, {"participants": rx}]
        # keep the visibility $or intact: combine both with $and
        query = {"$and": [query, {"$or": search}]}

    if request.args.get("type"):
        query["type"] = request.args["type"]

    if request.args.get("pinned") == "true":
        query["pinned"] = True

    meetings = list(meetings_collection.find(query).sort([("pinned", -1), ("_id", -1)]))

    return jsonify([_serialize(m) for m in meetings])


@meeting_bp.route("/search", methods=["GET"])
@require_perm("meeting.read")
def search_meetings():

    keyword = request.args.get("q", "")

    meetings = list(meetings_collection.find({
        "$and": [meeting_scope(), {"title": {"$regex": re.escape(keyword), "$options": "i"}}]
    }).sort("_id", -1))

    return jsonify([_serialize(m) for m in meetings])


@meeting_bp.route("/<meeting_id>", methods=["GET"])
@require_perm("meeting.read")
def get_meeting(meeting_id):

    meeting = _get_visible(meeting_id)
    if not meeting:
        return {"error": "Meeting not found"}, 404

    actions = list(actions_collection.find({"meeting_id": meeting_id, "workspace_id": g.workspace_id}))
    meeting["actions"] = [_serialize(a) for a in actions]
    meeting["rsvp"] = _rsvp_view(meeting)

    return jsonify(_serialize(meeting, keep_rsvp=True))


@meeting_bp.route("/<meeting_id>", methods=["PATCH"])
@require_perm("meeting.edit")
def update_meeting(meeting_id):

    data = json_body()
    changes = {k: v for k, v in data.items() if k in EDITABLE}

    for key in ("participants", "tags", "decisions"):
        if key in changes:
            changes[key] = _clean_list(changes[key])

    if "attendee_ids" in changes:
        changes["attendee_ids"], err = _clean_attendees(changes["attendee_ids"])
        if err:
            return {"error": err}, 400

    if "pinned" in changes:
        changes["pinned"] = bool(changes["pinned"])

    for key in ("title", "type", "notes", "summary"):      # text fields must be text: a list/object here broke the page
        if key in changes and not isinstance(changes[key], str):
            return {"error": f"{key} must be text"}, 400
    for key, limit in (("title", 300), ("type", 60), ("notes", Config.MAX_NOTES_CHARS), ("summary", 20000)):
        if key in changes and len(changes[key]) > limit:
            return {"error": f"{key} is too long (max {limit:,} characters)"}, 400

    if "title" in changes and not str(changes["title"]).strip():
        return {"error": "Title cannot be empty"}, 400

    if not changes:
        return {"error": "Nothing to update"}, 400

    oid = _oid(meeting_id)
    if not oid:
        return {"error": "Invalid id"}, 400

    existing = meetings_collection.find_one({**meeting_scope(), "_id": oid})
    if not existing:
        return {"error": "Meeting not found"}, 404

    scheduled = existing.get("status") == "scheduled"
    if (SCHEDULE_FIELDS & set(changes)) and not scheduled:
        return {"error": "Only an upcoming meeting can be rescheduled"}, 400

    err = _clean_schedule(changes, existing)
    if err:
        return {"error": err}, 400

    relevant = {"scheduled_at", "duration_min", "meet_link", "title", "agenda"}
    time_changed = scheduled and any(k in changes and changes[k] != existing.get(k) for k in relevant)
    if time_changed:
        changes["ics_sequence"] = int(existing.get("ics_sequence") or 0) + 1

    meetings_collection.update_one({**meeting_scope(), "_id": oid}, {"$set": changes})

    if "attendee_ids" in changes:
        added = [u for u in changes["attendee_ids"] if u not in (existing.get("attendee_ids") or [])]
        _notify_attendees(added, meeting_id, existing.get("title"))

    if time_changed:
        updated = {**existing, **changes}
        old = set(existing.get("attendee_ids") or [])
        _send_invites(updated, "meeting_updated", "Meeting updated", "REQUEST",
                      only=[u for u in (updated.get("attendee_ids") or []) if u in old])

    google_sync = None
    if existing.get("google_event_id") and (time_changed or "title" in changes or "agenda" in changes):
        google_sync = _google_sync_update({**existing, **changes})

    return {"message": "updated", **({"google_sync": google_sync} if google_sync else {})}


@meeting_bp.route("/<meeting_id>/regenerate", methods=["POST"])
@require_perm("meeting.edit")
@rate_limit("ai", 20, per_user=True)
def regenerate(meeting_id):

    meeting = _get_visible(meeting_id)
    if not meeting:
        return {"error": "Meeting not found"}, 404

    if not (meeting.get("notes") or "").strip():
        return {"error": "This meeting has no notes yet. Add notes first."}, 400

    ai_result = process_meeting_notes(meeting.get("notes", ""))
    if ai_result is None:
        return {"error": "AI processing failed, please try again"}, 502

    meetings_collection.update_one({"_id": meeting["_id"]}, {"$set": {
        "summary": ai_result.get("summary"),
        "decisions": ai_result.get("decisions", []),
        "topics": ai_result.get("topics", []),
        "sentiment": ai_result.get("sentiment"),
        "risks": ai_result.get("risks", []),
        "follow_up_email": ai_result.get("follow_up_email"),
    }})

    return {"message": "regenerated"}


@meeting_bp.route("/<meeting_id>/ask", methods=["POST"])
@require_perm("meeting.ask")
@rate_limit("ai", 20, per_user=True)
def ask(meeting_id):

    meeting = _get_visible(meeting_id)
    if not meeting:
        return {"error": "Meeting not found"}, 404

    if not (meeting.get("notes") or "").strip():
        return {"error": "This meeting has no notes yet, so there is nothing to ask about."}, 400

    data = json_body()
    question = text(data, "question")
    if not question:
        return {"error": "question is required"}, 400

    answer = ask_about_meeting(
        meeting.get("notes", ""), meeting.get("summary"), question, data.get("history")
    )
    if answer is None:
        return {"error": "AI request failed, please try again"}, 502

    return {"answer": answer}


@meeting_bp.route("/<meeting_id>/export", methods=["GET"])
@require_perm("meeting.read")
def export_meeting(meeting_id):

    meeting = _get_visible(meeting_id)
    if not meeting:
        return {"error": "Meeting not found"}, 404

    actions = list(actions_collection.find({"meeting_id": meeting_id, "workspace_id": g.workspace_id}))

    lines = [f"# {meeting.get('title') or 'Untitled meeting'}", ""]
    lines.append(f"- **Date:** {meeting.get('created_at', '')[:10]}")
    if meeting.get("type"):
        lines.append(f"- **Type:** {meeting['type']}")
    if meeting.get("participants"):
        lines.append(f"- **Participants:** {', '.join(meeting['participants'])}")
    lines += ["", "## Summary", "", meeting.get("summary") or "_No summary_", ""]

    if meeting.get("decisions"):
        lines += ["## Decisions", ""] + [f"- {d}" for d in meeting["decisions"]] + [""]
    if meeting.get("risks"):
        lines += ["## Risks", ""] + [f"- {r}" for r in meeting["risks"]] + [""]
    if actions:
        lines += ["## Action items", ""]
        for a in actions:
            box = "x" if a.get("status") == "Done" else " "
            lines.append(
                f"- [{box}] {a.get('task')} — {a.get('owner') or 'Unassigned'}"
                f" ({a.get('priority')}, due {a.get('deadline') or 'n/a'})"
            )
        lines.append("")
    lines += ["## Original notes", "", meeting.get("notes", "")]

    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", meeting.get("title") or "meeting")[:50]

    return Response(
        "\n".join(lines),
        mimetype="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{safe}.md"'},
    )


@meeting_bp.route("/<meeting_id>", methods=["DELETE"])
@require_perm("meeting.delete")
def delete_meeting(meeting_id):

    oid = _oid(meeting_id)
    if not oid:
        return {"error": "Invalid id"}, 400

    existing = meetings_collection.find_one({**meeting_scope(), "_id": oid})
    result = meetings_collection.delete_one({**meeting_scope(), "_id": oid})

    if result.deleted_count == 0:
        return {"error": "Meeting not found"}, 404

    gone = [str(a["_id"]) for a in actions_collection.find({"meeting_id": meeting_id, "workspace_id": g.workspace_id}, {"_id": 1})]
    _google_drop_event(existing or {})
    actions_collection.delete_many({"meeting_id": meeting_id, "workspace_id": g.workspace_id})
    comments_collection.delete_many({"workspace_id": g.workspace_id, "$or": [
        {"object_type": "meeting", "object_id": meeting_id},
        {"object_type": "action", "object_id": {"$in": gone}},
    ]})
    activity.log("deleted", "meeting", meeting_id, label=(existing or {}).get("title"))

    return jsonify({"message": "Meeting deleted successfully"})


# ---------------------------------------------------------------------------
# Scheduling (Phase 4): a meeting can exist BEFORE it happens.
# status: "scheduled" -> "completed" (after notes + AI) or "cancelled".
# Meetings created before this phase have no status and count as completed.
# ---------------------------------------------------------------------------

def _valid_link(value):
    if value in (None, ""):
        return True
    if not isinstance(value, str) or len(value) > 500 or re.search(r"\s", value):
        return False
    u = urlparse(value)
    return u.scheme in ("http", "https") and bool(u.netloc)   # blocks javascript:, data:, file: ...


def _clean_schedule(changes, existing=None):
    """Validate/normalise schedule fields in-place. Returns an error string or None."""
    if "scheduled_at" in changes:
        dt = parse_when(changes["scheduled_at"])
        if not dt:
            return "scheduled_at must be a date-time with a timezone offset, e.g. 2026-12-01T15:00:00+05:30"
        now = datetime.now(timezone.utc)
        unchanged = existing and existing.get("scheduled_at") == iso(dt)
        if not unchanged and dt < now - timedelta(minutes=5):
            return "The meeting time is in the past"
        if dt > now + timedelta(days=730):
            return "The meeting time is too far in the future"
        changes["scheduled_at"] = iso(dt)

    if "duration_min" in changes:
        try:
            d = int(changes["duration_min"])
        except (TypeError, ValueError):
            return "duration_min must be a number"
        if not 5 <= d <= 480:
            return "Duration must be between 5 and 480 minutes"
        changes["duration_min"] = d

    if "timezone" in changes:
        if not isinstance(changes["timezone"], str) or not TZ_RE.match(changes["timezone"]):
            return "Invalid timezone"

    if "meet_link" in changes:
        link = (changes["meet_link"] or "").strip() if isinstance(changes["meet_link"], str) else changes["meet_link"]
        if not _valid_link(link):
            return "Meeting link must be a valid http(s) URL"
        changes["meet_link"] = link or ""

    if "agenda" in changes:
        agenda = str(changes["agenda"] or "").strip()
        if len(agenda) > 2000:
            return "Agenda is too long (max 2000 characters)"
        changes["agenda"] = agenda
    return None


def _people(meeting):
    """(organizer, attendees) as [{name, email}] for the calendar file."""
    members = {m["user_id"]: m for m in workspace_members(g.workspace_id)}
    org = members.get(meeting.get("organizer_id"))
    atts = [members[u] for u in (meeting.get("attendee_ids") or []) if u in members]
    return org, atts


def _send_invites(meeting, ntype, title, method, only=None):
    """Notify (in-app + email with an .ics attached) every attendee except the person acting."""
    org, atts = _people(meeting)
    data = icsutil.build_ics(meeting, org, atts, method)
    when = fmt_when(meeting["scheduled_at"], meeting.get("timezone", "UTC"))
    link = meeting.get("meet_link") or ""
    body = f"{meeting.get('title') or 'Meeting'}\n{when}" + (f"\nJoin: {link}" if link else "")
    attach = [{"filename": "invite.ics", "content": data, "mimetype": "text/calendar",
               "params": {"method": method, "charset": "utf-8"}}]
    for uid in (only if only is not None else (meeting.get("attendee_ids") or [])):
        notify_here(uid, ntype, f"{title}: {meeting.get('title') or 'Meeting'}", body,
                    link=f"/meetings/{meeting['_id']}", attachments=attach)


def _send_series_invite(meetings, method, title_prefix):
    """ONE notification and ONE email (with every date in one calendar file) per attendee,
    instead of a separate email for each meeting of the series."""
    first = meetings[0]
    org, atts = _people(first)
    data = icsutil.build_ics_many(meetings, org, atts, method)
    tz = first.get("timezone", "UTC")
    dates = [fmt_when(m["scheduled_at"], tz) for m in meetings]
    shown = "\n".join(f"- {d}" for d in dates[:6]) + (f"\n- ... and {len(dates) - 6} more" if len(dates) > 6 else "")
    link = first.get("meet_link") or ""
    body = f"{first.get('title') or 'Meeting'} ({len(meetings)} meetings)\n{shown}" + (f"\nJoin: {link}" if link else "")
    attach = [{"filename": "series.ics", "content": data, "mimetype": "text/calendar",
               "params": {"method": method, "charset": "utf-8"}}]
    for uid in first.get("attendee_ids") or []:
        notify_here(uid, "meeting_scheduled" if method != "CANCEL" else "meeting_cancelled",
                    f"{title_prefix}: {first.get('title') or 'Meeting'}", body,
                    link=f"/meetings/{first['_id']}", attachments=attach)


def _clean_recurrence(value):
    if value in (None, {}, ""):
        return None, None
    if not isinstance(value, dict) or value.get("freq") not in FREQUENCIES:
        return None, "Repeat must be one of: " + ", ".join(FREQUENCIES)
    try:
        count = int(value.get("count"))
    except (TypeError, ValueError):
        return None, "Number of meetings must be a number"
    if not 2 <= count <= 26:
        return None, "A series can have between 2 and 26 meetings"
    return {"freq": value["freq"], "count": count}, None


def _google_sync_update(meeting):
    """Keep the Google event in step with a reschedule. Only the ORGANISER's calendar holds the event, so only the
    organiser's own change touches it. Returns "ok" | "failed" | "skipped"."""
    if not meeting.get("google_event_id") or meeting.get("google_owner_id") != g.user_id:
        return "skipped"
    try:
        gcal.update_event(g.user, meeting["google_event_id"], meeting.get("title"), meeting.get("agenda"),
                          parse_when(meeting["scheduled_at"]), int(meeting.get("duration_min") or 30), valid_zone(meeting.get("timezone", "UTC")))
        return "ok"
    except gcal.CalendarError:
        return "failed"


def _google_drop_event(meeting):
    if meeting.get("google_event_id") and meeting.get("google_owner_id") == g.user_id:
        gcal.delete_event(g.user, meeting["google_event_id"])



@meeting_bp.route("/schedule", methods=["POST"])
@require_perm("meeting.create")
def schedule_meeting():

    data = json_body()
    title = text(data, "title")
    if not title:
        return {"error": "title is required"}, 400
    if "scheduled_at" not in data:
        return {"error": "scheduled_at is required"}, 400

    fields = {k: data[k] for k in ("scheduled_at", "timezone", "duration_min", "meet_link", "agenda") if k in data}
    err = _clean_schedule(fields)
    if err:
        return {"error": err}, 400

    recurrence, err = _clean_recurrence(data.get("recurrence"))
    if err:
        return {"error": err}, 400

    attendees, err = _clean_attendees(data.get("attendee_ids"))
    if err:
        return {"error": err}, 400

    tz = fields.get("timezone", "UTC")
    first_at = parse_when(fields["scheduled_at"])
    times = occurrences(first_at, tz, recurrence["freq"], recurrence["count"]) if recurrence else [first_at]
    series_id = uuid.uuid4().hex if recurrence else None

    meet_link, meet_extra, meet_error = fields.get("meet_link", ""), {}, None
    if data.get("create_meet"):
        if meet_link:
            return {"error": "Either paste a meeting link or ask for a Google Meet link, not both"}, 400
        if not gcal.is_connected(g.user):
            return {"error": "Connect Google Calendar in your Profile first to create a Google Meet link"}, 400
        try:
            made = gcal.create_meet_event(g.user, title, fields.get("agenda", ""), first_at,
                                          fields.get("duration_min", 30), valid_zone(tz))
            meet_link = made["meet_link"]
            meet_extra = {"meet_provider": "google", "google_owner_id": g.user_id}
            if not recurrence:                      # a repeating series shares one link; its anchor event is left alone
                meet_extra["google_event_id"] = made["event_id"]
        except gcal.CalendarError as e:             # never block the meeting: it is scheduled, just without a link
            meet_error = e.message

    docs = []
    for i, when in enumerate(times):
        doc = _new_meeting_doc({**data, "title": title, "notes": ""}, attendees, {
            "status": "scheduled",
            "scheduled_at": iso(when),
            "timezone": tz,
            "duration_min": fields.get("duration_min", 30),
            "meet_link": meet_link,
            "agenda": fields.get("agenda", ""),
            "ics_sequence": 0,
            **meet_extra,
            **({"series_id": series_id, "series_index": i + 1, "series_total": len(times),
                "recurrence": recurrence} if recurrence else {}),
        })
        docs.append(doc)

    result = meetings_collection.insert_many(docs)
    for d, oid in zip(docs, result.inserted_ids):
        d["_id"] = str(oid)

    activity.log("scheduled", "meeting", docs[0]["_id"], after={"title": title, "at": docs[0]["scheduled_at"],
                 "series": len(docs) if recurrence else None}, label=title)
    if recurrence:
        _send_series_invite(docs, "REQUEST", "Recurring meeting scheduled")
    else:
        _send_invites(docs[0], "meeting_scheduled", "Meeting scheduled", "REQUEST")

    out = _serialize(dict(docs[0]))
    out.pop("google_owner_id", None)
    if recurrence:
        out["occurrence_ids"] = [d["_id"] for d in docs]
    if meet_error:
        out["meet_error"] = meet_error
    return jsonify(out), 201


@meeting_bp.route("/<meeting_id>/cancel", methods=["POST"])
@require_perm("meeting.edit")
def cancel_meeting(meeting_id):
    """body {"scope": "one" | "future"}: "future" also cancels every LATER meeting of the same series."""

    meeting = _get_visible(meeting_id)
    if not meeting:
        return {"error": "Meeting not found"}, 404
    if meeting.get("status") != "scheduled":
        return {"error": "Only an upcoming meeting can be cancelled"}, 400

    scope = (json_body()).get("scope", "one")
    if scope not in ("one", "future"):
        return {"error": "scope must be 'one' or 'future'"}, 400

    targets = [meeting]
    if scope == "future" and meeting.get("series_id"):
        targets = list(meetings_collection.find({
            **meeting_scope(), "series_id": meeting["series_id"], "status": "scheduled",
            "scheduled_at": {"$gte": meeting["scheduled_at"]},
        }).sort("scheduled_at", 1))

    cancelled = []
    for m in targets:
        changes = {"status": "cancelled", "cancelled_at": _now(), "ics_sequence": int(m.get("ics_sequence") or 0) + 1}
        meetings_collection.update_one({"_id": m["_id"]}, {"$set": changes})
        cancelled.append({**m, **changes, "_id": str(m["_id"])})
        _google_drop_event(m)

    activity.log("cancelled", "meeting", meeting_id, label=meeting.get("title"),
                 after={"count": len(cancelled)} if len(cancelled) > 1 else None)
    if len(cancelled) > 1:
        _send_series_invite(cancelled, "CANCEL", "Meetings cancelled")
    else:
        _send_invites(cancelled[0], "meeting_cancelled", "Meeting cancelled", "CANCEL")

    return {"message": "cancelled", "cancelled": len(cancelled)}


@meeting_bp.route("/<meeting_id>/rsvp", methods=["POST"])
@require_perm("meeting.read")
def rsvp(meeting_id):
    """An invited person answers yes / maybe / no. Only people on the attendee list can answer."""

    meeting = _get_visible(meeting_id)
    if not meeting:
        return {"error": "Meeting not found"}, 404
    if g.user_id not in (meeting.get("attendee_ids") or []):
        return {"error": "You were not invited to this meeting"}, 403
    if meeting.get("status") != "scheduled":
        return {"error": "You can only answer for an upcoming meeting"}, 400

    answer = (json_body()).get("response")
    if answer not in ("yes", "maybe", "no"):
        return {"error": "response must be yes, maybe or no"}, 400

    previous = ((meeting.get("rsvp") or {}).get(g.user_id) or {}).get("response")
    meetings_collection.update_one({"_id": meeting["_id"]}, {"$set": {f"rsvp.{g.user_id}": {"response": answer, "at": _now()}}})

    if previous != answer:   # tell the organiser only when the answer actually changed
        words = {"yes": "is going to", "maybe": "might come to", "no": "cannot attend"}
        notify_here(meeting.get("organizer_id"), "rsvp", f"{g.user_name} {words[answer]}", meeting.get("title") or "Meeting",
                    link=f"/meetings/{meeting_id}", email=False)
    return {"message": "saved", "response": answer}


@meeting_bp.route("/<meeting_id>/brief", methods=["GET"])
@require_perm("meeting.read")
def pre_meeting_brief(meeting_id):
    """For a meeting in a series: what the previous meeting decided and which of its tasks are still open."""

    meeting = _get_visible(meeting_id)
    if not meeting:
        return {"error": "Meeting not found"}, 404
    if not meeting.get("series_id"):
        return {"previous": None, "open_tasks": []}

    prev = meetings_collection.find_one(
        {**meeting_scope(), "series_id": meeting["series_id"], "status": "completed",
         "scheduled_at": {"$lt": meeting["scheduled_at"]}},
        sort=[("scheduled_at", -1)],
    )
    if not prev:
        return {"previous": None, "open_tasks": []}

    tasks = actions_collection.find({**action_scope(), "meeting_id": str(prev["_id"]), "status": {"$ne": "Done"}})
    return {
        "previous": {"id": str(prev["_id"]), "title": prev.get("title"), "date": (prev.get("scheduled_at") or "")[:10],
                     "summary": prev.get("summary"), "decisions": prev.get("decisions") or []},
        "open_tasks": [{"id": str(t["_id"]), "task": t.get("task"), "owner": t.get("owner"),
                        "deadline": t.get("deadline"), "status": t.get("status")} for t in tasks],
    }


@meeting_bp.route("/<meeting_id>/notes", methods=["POST"])
@require_perm("meeting.edit")
@rate_limit("ai", 20, per_user=True)
def add_notes(meeting_id):
    """After the meeting: add notes, run the AI, and mark it completed."""

    meeting = _get_visible(meeting_id)
    if not meeting:
        return {"error": "Meeting not found"}, 404
    if meeting.get("status") != "scheduled":
        return {"error": "Notes can only be added to an upcoming meeting. Use Regenerate on finished ones."}, 400

    notes = text(json_body(), "notes")
    if not notes:
        return {"error": "notes are required"}, 400
    if len(notes) > Config.MAX_NOTES_CHARS:
        return {"error": f"Notes are too long (max {Config.MAX_NOTES_CHARS:,} characters)"}, 400

    ai_result = process_meeting_notes(notes)
    if ai_result is None:
        return {"error": "AI processing failed, please try again"}, 502

    meetings_collection.update_one({"_id": meeting["_id"]}, {"$set": {
        "notes": notes,
        "status": "completed",
        "completed_at": _now(),
        "summary": ai_result.get("summary"),
        "decisions": ai_result.get("decisions", []),
        "topics": ai_result.get("topics", []),
        "sentiment": ai_result.get("sentiment"),
        "risks": ai_result.get("risks", []),
        "follow_up_email": ai_result.get("follow_up_email"),
    }})

    _save_actions(ai_result.get("action_items"), meeting_id)
    activity.log("completed", "meeting", meeting_id, label=meeting.get("title"))

    return {"meeting_id": meeting_id, "summary": ai_result.get("summary"),
            "decisions": ai_result.get("decisions"), "action_items": ai_result.get("action_items")}


@meeting_bp.route("/upcoming", methods=["GET"])
@require_perm("meeting.read")
def upcoming_meetings():
    """Scheduled meetings that have not ended yet, soonest first (Members: only their own)."""
    horizon = iso(datetime.now(timezone.utc) - timedelta(hours=8))
    docs = meetings_collection.find(
        {**meeting_scope(), "status": "scheduled", "scheduled_at": {"$gte": horizon}}
    ).sort("scheduled_at", 1).limit(100)
    now = datetime.now(timezone.utc)
    out = [m for m in docs if (end_of(m) or now) >= now]
    return jsonify([_serialize(m) for m in out[:50]])


@meeting_bp.route("/calendar", methods=["GET"])
@require_perm("meeting.read")
def calendar_meetings():
    """Meetings with a time inside [from, to] for the month grid."""
    start, end = parse_when(request.args.get("from")), parse_when(request.args.get("to"))
    if not start or not end or end < start or (end - start) > timedelta(days=62):
        return {"error": "from and to are required (ISO times with offset, at most 62 days apart)"}, 400
    docs = meetings_collection.find(
        {"$and": [meeting_scope(), {"scheduled_at": {"$gte": iso(start), "$lte": iso(end)}}]}
    ).sort("scheduled_at", 1).limit(300)
    return jsonify([_serialize(m) for m in docs])


@meeting_bp.route("/<meeting_id>/ics", methods=["GET"])
@require_perm("meeting.read")
def download_ics(meeting_id):

    meeting = _get_visible(meeting_id)
    if not meeting:
        return {"error": "Meeting not found"}, 404
    if not meeting.get("scheduled_at"):
        return {"error": "This meeting has no scheduled time"}, 400

    data = icsutil.build_ics(_serialize(dict(meeting)), method="PUBLISH")
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", meeting.get("title") or "meeting")[:50]
    return Response(data, mimetype="text/calendar",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.ics"'})
