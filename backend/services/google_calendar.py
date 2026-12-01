"""Google Calendar, used for one thing: creating a Google Meet link when a meeting is scheduled.

Security notes
  * "Connect" is the OAuth authorization-code flow run by the SERVER (client secret never reaches the browser),
    with a one-time `state` bound to the user (CSRF protection) and PKCE.
  * Only the narrow scope `calendar.events` is requested.
  * The refresh token is stored ENCRYPTED and is never sent to the browser or written to logs.
  * Events are created on the organiser's own calendar with sendUpdates=none and no guests: Google never emails anybody;
    invitations still go out through the app's own emails.
  * A Google problem must never stop a meeting from being scheduled: callers treat CalendarError as "no link, say so"."""
import base64
import hashlib
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
import requests
from cryptography.fernet import Fernet, InvalidToken
from config import Config
from database.db import users_collection

SCOPE = "https://www.googleapis.com/auth/calendar.events"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CAL = "https://www.googleapis.com/calendar/v3"
TIMEOUT = 15


class CalendarError(Exception):
    """message is safe to show. reconnect=True means the stored permission is gone (revoked, expired)."""

    def __init__(self, message, reconnect=False):
        super().__init__(message)
        self.message, self.reconnect = message, reconnect


def configured():
    return bool(Config.GOOGLE_CLIENT_ID and Config.GOOGLE_CLIENT_SECRET)


def _http(method, url, **kw):
    """The ONE place that talks to Google (tests replace it)."""
    return requests.request(method, url, timeout=TIMEOUT, **kw)


# ---------------------------------------------------------------- storage of the refresh token
def _fernet():
    seed = (Config.DATA_ENCRYPTION_KEY or Config.JWT_SECRET) + "|google-calendar"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed.encode()).digest()))


def _encrypt(text):
    return _fernet().encrypt(text.encode()).decode()


def _decrypt(token):
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, AttributeError):
        return None


def is_connected(user):
    gc = user.get("google_calendar") or {}
    return bool(gc.get("refresh_token_enc")) and gc.get("status", "connected") == "connected"


# ---------------------------------------------------------------- OAuth
def new_state_material():
    """(state, verifier, challenge). Only the HASH of the state is stored."""
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return state, verifier, challenge


def hash_state(state):
    return hashlib.sha256(str(state).encode()).hexdigest()


def auth_url(state, challenge):
    return AUTH_URL + "?" + urlencode({
        "client_id": Config.GOOGLE_CLIENT_ID, "redirect_uri": Config.GOOGLE_REDIRECT_URI, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })


def exchange_code(code, verifier):
    try:
        r = _http("POST", TOKEN_URL, data={
            "code": code, "client_id": Config.GOOGLE_CLIENT_ID, "client_secret": Config.GOOGLE_CLIENT_SECRET,
            "redirect_uri": Config.GOOGLE_REDIRECT_URI, "grant_type": "authorization_code", "code_verifier": verifier})
    except requests.RequestException:
        raise CalendarError("Could not reach Google. Please try again.")
    if r.status_code != 200:
        raise CalendarError("Google did not accept the sign-in. Please try connecting again.")
    return r.json()


def calendar_owner_email(access_token):
    """The primary calendar's id IS the Google account's email: shows 'Connected as ...' (best effort)."""
    try:
        r = _http("GET", f"{CAL}/calendars/primary", headers={"Authorization": f"Bearer {access_token}"})
        return r.json().get("id") if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None


def store_connection(user_id, refresh_token, scope, email):
    users_collection.update_one({"_id": user_id}, {"$set": {"google_calendar": {
        "refresh_token_enc": _encrypt(refresh_token), "scope": scope, "email": email, "status": "connected",
        "connected_at": datetime.now(timezone.utc).isoformat()}}})


def mark_needs_reconnect(user_id):
    users_collection.update_one({"_id": user_id}, {"$set": {"google_calendar.status": "reconnect"}})


def access_token_for(user):
    """A fresh access token from the stored refresh token. Raises CalendarError(reconnect=True) if permission is gone."""
    gc = user.get("google_calendar") or {}
    refresh = _decrypt(gc.get("refresh_token_enc", ""))
    if not refresh or gc.get("status", "connected") != "connected":
        raise CalendarError("Google Calendar is not connected. Connect it in your Profile.", reconnect=True)
    try:
        r = _http("POST", TOKEN_URL, data={"client_id": Config.GOOGLE_CLIENT_ID, "client_secret": Config.GOOGLE_CLIENT_SECRET,
                                           "refresh_token": refresh, "grant_type": "refresh_token"})
    except requests.RequestException:
        raise CalendarError("Could not reach Google. Please try again.")
    if r.status_code == 200 and r.json().get("access_token"):
        return r.json()["access_token"]
    if r.status_code in (400, 401) and "invalid_grant" in r.text:       # revoked, expired (7 days in Google's testing mode), password changed
        mark_needs_reconnect(user["_id"])
        raise CalendarError("Google Calendar access has expired. Reconnect it in your Profile.", reconnect=True)
    raise CalendarError("Google could not give calendar access right now. Please try again.")


def disconnect(user):
    """Revoke at Google (best effort) and forget the token."""
    refresh = _decrypt((user.get("google_calendar") or {}).get("refresh_token_enc", ""))
    if refresh:
        try:
            _http("POST", REVOKE_URL, data={"token": refresh})
        except requests.RequestException:
            pass
    users_collection.update_one({"_id": user["_id"]}, {"$unset": {"google_calendar": ""}})


# ---------------------------------------------------------------- events
def _rfc3339(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _event_body(title, agenda, start_utc, minutes, tz):
    return {
        "summary": title, "description": agenda or "",
        "start": {"dateTime": _rfc3339(start_utc), "timeZone": tz},
        "end": {"dateTime": _rfc3339(start_utc + timedelta(minutes=minutes)), "timeZone": tz},
    }


def _failure(r):
    if r.status_code in (401,):
        return CalendarError("Google Calendar access has expired. Reconnect it in your Profile.", reconnect=True)
    if r.status_code == 403:
        return CalendarError("Google refused calendar access for this account.")
    if r.status_code == 429 or r.status_code >= 500:
        return CalendarError("Google is busy right now. Please try again in a minute.")
    return CalendarError("Google could not create the Meet link for this meeting.")


def create_meet_event(user, title, agenda, start_utc, minutes, tz="UTC", sleep=time.sleep):
    """Returns {"event_id", "meet_link"}. The link is made asynchronously by Google, so wait for it briefly."""
    token = access_token_for(user)
    headers = {"Authorization": f"Bearer {token}"}
    body = _event_body(title, agenda, start_utc, minutes, tz)
    body["conferenceData"] = {"createRequest": {"requestId": secrets.token_hex(16), "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
    try:
        r = _http("POST", f"{CAL}/calendars/primary/events", headers=headers, json=body,
                  params={"conferenceDataVersion": 1, "sendUpdates": "none"})
        if r.status_code >= 300:
            raise _failure(r)
        event = r.json()
        for _ in range(8):
            status = ((event.get("conferenceData") or {}).get("createRequest") or {}).get("status", {}).get("statusCode")
            if event.get("hangoutLink") or status in ("success", "failure"):
                break
            sleep(1.5)
            g = _http("GET", f"{CAL}/calendars/primary/events/{event['id']}", headers=headers, params={"conferenceDataVersion": 1})
            if g.status_code < 300:
                event = g.json()
    except requests.RequestException:
        raise CalendarError("Could not reach Google. Please try again.")
    link = event.get("hangoutLink")
    if not link:
        delete_event(user, event.get("id"))                     # do not leave a stray event behind
        raise CalendarError("Google did not add a Meet link to this meeting.")
    return {"event_id": event["id"], "meet_link": link}


def update_event(user, event_id, title, agenda, start_utc, minutes, tz="UTC"):
    token = access_token_for(user)
    try:
        r = _http("PATCH", f"{CAL}/calendars/primary/events/{event_id}", headers={"Authorization": f"Bearer {token}"},
                  json=_event_body(title, agenda, start_utc, minutes, tz), params={"sendUpdates": "none"})
    except requests.RequestException:
        raise CalendarError("Could not reach Google. Please try again.")
    if r.status_code >= 300 and r.status_code != 404:
        raise _failure(r)


def delete_event(user, event_id):
    """Best effort: a meeting must still be cancellable when Google is unreachable. Returns True if removed."""
    if not event_id:
        return False
    try:
        token = access_token_for(user)
        r = _http("DELETE", f"{CAL}/calendars/primary/events/{event_id}", headers={"Authorization": f"Bearer {token}"},
                  params={"sendUpdates": "none"})
        return r.status_code in (200, 204, 404, 410)
    except (CalendarError, requests.RequestException):
        return False
