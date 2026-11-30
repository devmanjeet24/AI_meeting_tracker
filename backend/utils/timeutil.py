import re
from datetime import datetime, timezone, timedelta

TZ_RE = re.compile(r"^[A-Za-z0-9_+\-/]{1,64}$")


def iso(dt):
    """Canonical UTC string used everywhere (sortable, no microseconds)."""
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def parse_when(value):
    """Parse an ISO-8601 time. An explicit offset/'Z' is REQUIRED so a naive
    time can never be misread in the wrong timezone. Returns aware UTC or None."""
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def fmt_when(iso_value, tz="UTC"):
    """Human text for emails, in the organiser's timezone when it is known."""
    dt = parse_when(iso_value)
    if not dt:
        return str(iso_value)
    try:
        from zoneinfo import ZoneInfo
        local = dt.astimezone(ZoneInfo(tz))
        return local.strftime("%a %d %b %Y, %I:%M %p ") + (local.tzname() or tz)
    except Exception:
        return dt.strftime("%a %d %b %Y, %I:%M %p UTC")


def end_of(meeting):
    start = parse_when(meeting.get("scheduled_at"))
    if not start:
        return None
    return start + timedelta(minutes=int(meeting.get("duration_min") or 30))
