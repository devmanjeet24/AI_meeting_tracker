"""Minimal RFC 5545 (iCalendar) writer. User text is escaped so a title like
"x\\nEND:VEVENT" cannot inject calendar lines."""
import re
from datetime import datetime, timezone, timedelta
from utils.timeutil import parse_when

_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _esc(value):
    s = _CTRL.sub("", str(value or ""))
    s = s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return s.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")


def _cn(name):
    return '"' + re.sub(r'[\x00-\x1f"\;:,]', "", str(name or "")) + '"'


def _fold(line):
    """Lines must be <= 75 octets; continuation lines start with one space."""
    raw, parts, limit = line.encode("utf-8"), [], 75
    while len(raw) > limit:
        cut = limit
        while cut > 0 and (raw[cut] & 0xC0) == 0x80:   # never split a UTF-8 character
            cut -= 1
        parts.append(raw[:cut])
        raw, limit = raw[cut:], 74
    parts.append(raw)
    return "\r\n ".join(p.decode("utf-8") for p in parts)


def _stamp(dt):
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _vevent(meeting, organizer, attendees, method):
    start = parse_when(meeting["scheduled_at"])
    end = start + timedelta(minutes=int(meeting.get("duration_min") or 30))
    cancelled = method == "CANCEL" or meeting.get("status") == "cancelled"

    desc = meeting.get("agenda") or ""
    link = meeting.get("meet_link") or ""
    if link:
        desc = (desc + "\n\n" if desc else "") + f"Join: {link}"

    lines = [
        "BEGIN:VEVENT",
        f"UID:{meeting['_id']}@ai-meeting-tracker",
        f"DTSTAMP:{_stamp(datetime.now(timezone.utc))}",
        f"DTSTART:{_stamp(start)}", f"DTEND:{_stamp(end)}",
        f"SEQUENCE:{int(meeting.get('ics_sequence') or 0)}",
        f"SUMMARY:{_esc(meeting.get('title') or 'Meeting')}",
        f"STATUS:{'CANCELLED' if cancelled else 'CONFIRMED'}",
    ]
    if desc:
        lines.append(f"DESCRIPTION:{_esc(desc)}")
    if link:
        lines += [f"LOCATION:{_esc(link)}", f"URL:{_esc(link)}"]
    if organizer and method != "PUBLISH":
        lines.append(f"ORGANIZER;CN={_cn(organizer['name'])}:mailto:{organizer['email']}")
        for a in attendees:
            lines.append(f"ATTENDEE;CN={_cn(a['name'])};ROLE=REQ-PARTICIPANT:mailto:{a['email']}")
    lines.append("END:VEVENT")
    return lines


def build_ics_many(meetings, organizer=None, attendees=(), method="REQUEST"):
    """One calendar file holding several events (used for a recurring series: one email, N events)."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AI Meeting Tracker//EN", "CALSCALE:GREGORIAN", f"METHOD:{method}"]
    for m in meetings:
        lines += _vevent(m, organizer, attendees, method)
    lines.append("END:VCALENDAR")
    return ("\r\n".join(_fold(l) for l in lines) + "\r\n").encode("utf-8")


def build_ics(meeting, organizer=None, attendees=(), method="REQUEST"):
    """method: REQUEST (invite/update), CANCEL, or PUBLISH (plain download)."""
    return build_ics_many([meeting], organizer, attendees, method)
