"""SPIKE: can THIS Google account create a Google Meet link through the Calendar API?

It creates one test event on your primary calendar WITH a Meet link, prints what Google answered, then deletes
the event again. It never prints your token and never invites anybody (sendUpdates=none).

How to run (about 5 minutes, no Google Cloud setup needed):
  1. Open https://developers.google.com/oauthplayground/
  2. Step 1: in the list pick "Google Calendar API v3" -> tick  https://www.googleapis.com/auth/calendar.events
     -> press "Authorize APIs" -> choose your Gmail -> Allow.
  3. Step 2: press "Exchange authorization code for tokens" and copy the "Access token".
  4. From the backend folder run (the token lives for about an hour):
        GOOGLE_ACCESS_TOKEN='<paste the token>' python scripts/meet_spike.py
"""
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import requests

BASE = os.environ.get("CALENDAR_API_BASE", "https://www.googleapis.com/calendar/v3")


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _reason(resp):
    try:
        err = resp.json().get("error", {})
        why = err.get("errors", [{}])[0].get("reason", "")
        return f"{err.get('message', '')} ({why})".strip() if err else resp.text[:200]
    except Exception:
        return resp.text[:200]


def run(token, sleep=time.sleep):
    """Returns (ok, message, meet_url). Always tries to delete the test event."""
    headers = {"Authorization": f"Bearer {token}"}
    start = datetime.now(timezone.utc) + timedelta(hours=1)
    body = {
        "summary": "AI Meeting Tracker test (safe to delete)",
        "start": {"dateTime": _iso(start), "timeZone": "UTC"},
        "end": {"dateTime": _iso(start + timedelta(minutes=30)), "timeZone": "UTC"},
        "conferenceData": {"createRequest": {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}},
    }
    event_id = None
    try:
        r = requests.post(f"{BASE}/calendars/primary/events", headers=headers, timeout=30,
                          params={"conferenceDataVersion": 1, "sendUpdates": "none"}, json=body)
        if r.status_code >= 300:
            hint = " Check that the token was made with the calendar.events scope." if r.status_code in (401, 403) else ""
            return False, f"Google refused (HTTP {r.status_code}): {_reason(r)}.{hint}", None
        event = r.json()
        event_id = event.get("id")

        for _ in range(10):                                    # the link is made asynchronously: wait for it
            status = ((event.get("conferenceData") or {}).get("createRequest") or {}).get("status", {}).get("statusCode")
            if event.get("hangoutLink") or status in ("success", "failure"):
                break
            sleep(2)
            g = requests.get(f"{BASE}/calendars/primary/events/{event_id}", headers=headers, timeout=30, params={"conferenceDataVersion": 1})
            if g.status_code < 300:
                event = g.json()

        link = event.get("hangoutLink") or next((e.get("uri") for e in (event.get("conferenceData") or {}).get("entryPoints", [])
                                                 if e.get("entryPointType") == "video"), None)
        status = ((event.get("conferenceData") or {}).get("createRequest") or {}).get("status", {}).get("statusCode")
        if link:
            return True, "Google created a Meet link for this account.", link
        return False, f"The event was created but Google did not add a Meet link (conference status: {status or 'none'}).", None
    except requests.RequestException as e:
        return False, f"Could not reach Google: {type(e).__name__}", None
    finally:
        if event_id:                                           # always clean up the test event
            try:
                requests.delete(f"{BASE}/calendars/primary/events/{event_id}", headers=headers, timeout=30, params={"sendUpdates": "none"})
            except requests.RequestException:
                print("(could not delete the test event; delete 'AI Meeting Tracker test' from your calendar by hand)")


def main():
    token = os.environ.get("GOOGLE_ACCESS_TOKEN", "").strip()
    if not token:
        sys.exit(__doc__)
    ok, message, link = run(token)
    print("RESULT:", "YES" if ok else "NO")
    print("DETAIL:", message)
    if link:
        print("MEET LINK (it is deleted with the event):", link)
    print("(Any test event this created has been deleted again.)")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
