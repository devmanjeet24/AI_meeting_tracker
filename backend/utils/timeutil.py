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


FREQUENCIES = ("daily", "weekly", "biweekly", "monthly")


def _add_months(d, months):
    import calendar
    y, m = divmod(d.year * 12 + (d.month - 1) + months, 12)
    return d.replace(year=y, month=m + 1, day=min(d.day, calendar.monthrange(y, m + 1)[1]))


def occurrences(first_utc, tz, freq, count):
    """UTC start times of a repeating meeting. Steps are taken in the meeting's LOCAL time so a
    09:00 meeting stays at 09:00 across daylight-saving changes (a plain +7 days in UTC would not)."""
    try:
        from zoneinfo import ZoneInfo
        zone = ZoneInfo(tz)
    except Exception:
        zone = timezone.utc
    local0 = first_utc.astimezone(zone)
    out = []
    for i in range(count):
        if freq == "daily":
            local = local0 + timedelta(days=i)
        elif freq == "weekly":
            local = local0 + timedelta(weeks=i)
        elif freq == "biweekly":
            local = local0 + timedelta(weeks=2 * i)
        else:
            local = _add_months(local0, i)
        # re-attach the zone to the same wall-clock time so the UTC offset is recomputed
        wall = local.replace(tzinfo=None)
        out.append(wall.replace(tzinfo=zone).astimezone(timezone.utc))
    return out


def valid_zone(tz):
    """An IANA zone name the calendar services accept, else UTC (a plain regex is not enough for Google)."""
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(tz)
        return tz
    except Exception:
        return "UTC"
