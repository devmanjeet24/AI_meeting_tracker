from datetime import datetime, timedelta, timezone
from bson.objectid import ObjectId
from flask import Blueprint, g, redirect, request
from config import Config
from database.db import users_collection, oauth_states_collection
from middleware.auth_middleware import login_required
from services import google_calendar as gcal
from utils.ratelimit import rate_limit

google_calendar_bp = Blueprint("google_calendar", __name__)


def _back(outcome):
    """The browser always lands on a FIXED page with a FIXED word: nothing from the query string is reflected."""
    return redirect(f"{Config.FRONTEND_URL}/profile?google_calendar={outcome}")


@google_calendar_bp.route("/calendar/status", methods=["GET"])
@login_required
def status():
    gc = g.user.get("google_calendar") or {}
    connected = gcal.is_connected(g.user)
    return {
        "available": gcal.configured(),
        "connected": connected,
        "needs_reconnect": gc.get("status") == "reconnect",
        "email": gc.get("email") if connected else None,
    }


@google_calendar_bp.route("/calendar/connect", methods=["POST"])
@login_required
@rate_limit("gcal-connect", 10)
def connect():
    if not gcal.configured():
        return {"error": "Google Calendar is not set up on this server"}, 404
    state, verifier, challenge = gcal.new_state_material()
    oauth_states_collection.insert_one({
        "state_hash": gcal.hash_state(state), "user_id": g.user_id, "verifier": verifier,
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
    })
    return {"url": gcal.auth_url(state, challenge)}


@google_calendar_bp.route("/oauth/callback", methods=["GET"])
@rate_limit("gcal-callback", 20)
def callback():
    """Google sends the browser here after the person said yes or no. There is no login header on this request, so
    the one-time, 10-minute `state` created by /calendar/connect is what ties it to the right user."""
    if request.args.get("error"):
        return _back("denied")
    code = request.args.get("code", "")
    row = oauth_states_collection.find_one_and_delete({"state_hash": gcal.hash_state(request.args.get("state", ""))})   # single use
    if not row or not code or row["expires_at"] < datetime.now(timezone.utc).isoformat():
        return _back("error")

    user = users_collection.find_one({"_id": ObjectId(row["user_id"])})
    if not user:
        return _back("error")
    try:
        tokens = gcal.exchange_code(code, row["verifier"])
    except gcal.CalendarError:
        return _back("error")

    if gcal.SCOPE not in str(tokens.get("scope", "")).split():            # they unticked the calendar permission
        return _back("scope")
    if not tokens.get("refresh_token"):
        return _back("error")

    email = gcal.calendar_owner_email(tokens.get("access_token", ""))
    gcal.store_connection(user["_id"], tokens["refresh_token"], tokens["scope"], email)
    return _back("connected")


@google_calendar_bp.route("/calendar/disconnect", methods=["POST"])
@login_required
def disconnect():
    gcal.disconnect(g.user)
    return {"message": "Google Calendar disconnected"}
