import os
import re
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify, g
from middleware.auth_middleware import require_perm
from utils.file_handler import read_uploaded_file
from utils.ratelimit import rate_limit
from config import Config
from database.db import audio_usage_collection
from services import transcribe

upload_bp = Blueprint("upload", __name__)


@upload_bp.route("/notes", methods=["POST"])
@require_perm("meeting.create")
@rate_limit("upload", 20, per_user=True)
def upload_notes():

    file = request.files.get("file")

    if not file or not file.filename:
        return {"error": "No file uploaded"}, 400

    try:
        text = read_uploaded_file(file)
    except ValueError as e:
        return {"error": str(e)}, 400

    return jsonify({"notes": text})


def _day():
    return datetime.now(timezone.utc).date().isoformat()


def _seconds_used_today():
    """(this workspace, the whole app): the Groq key and its free quota are shared by everybody."""
    rows = list(audio_usage_collection.find({"day": _day()}))
    mine = sum(r["seconds"] for r in rows if r.get("workspace_id") == g.workspace_id)
    return mine, sum(r["seconds"] for r in rows)


@upload_bp.route("/audio", methods=["POST"])
@require_perm("meeting.create")
@rate_limit("audio", Config.AUDIO_UPLOADS_PER_HOUR, window=3600, per_user=True)
def upload_audio():
    """Audio file (or a recording made in the browser) -> transcript text to review and edit before analysing."""

    file = request.files.get("file")
    if not file or not file.filename:
        return {"error": "No audio file uploaded"}, 400

    ext = os.path.splitext(file.filename.lower())[1]
    if ext not in transcribe.ALLOWED_EXT:
        return {"error": "Allowed audio files: " + ", ".join(transcribe.ALLOWED_EXT)}, 400

    language = (request.form.get("language") or "").strip().lower() or None
    if language and not re.fullmatch(r"[a-z]{2}", language):
        return {"error": "language must be a two-letter code such as en or hi"}, 400

    limit_mb = Config.MAX_AUDIO_BYTES // (1024 * 1024)
    raw = file.read(Config.MAX_AUDIO_BYTES + 1)
    if len(raw) > Config.MAX_AUDIO_BYTES:
        return {"error": f"Audio file too large (max {limit_mb} MB). Record at lower quality or split it."}, 400
    if len(raw) < 200:
        return {"error": "This audio file is empty or too short"}, 400
    if transcribe.sniff(raw) is None:
        return {"error": "This does not look like an audio file"}, 400

    mine, total = _seconds_used_today()
    if total >= Config.AUDIO_SECONDS_PER_DAY_TOTAL:
        return {"error": "Audio transcription reached its daily limit for this app. Please try again tomorrow."}, 429
    if mine >= Config.AUDIO_SECONDS_PER_DAY_WORKSPACE:
        return {"error": f"Your workspace reached its daily audio limit ({Config.AUDIO_SECONDS_PER_DAY_WORKSPACE // 3600} hours). Please try again tomorrow."}, 429

    try:
        result = transcribe.transcribe_audio(raw, "audio" + ext, language)
    except transcribe.TranscribeError as e:                      # failed attempts do not use up the daily allowance
        return {"error": e.message}, e.status

    if not result["text"]:
        return {"error": "No speech was found in this audio"}, 400

    audio_usage_collection.update_one(
        {"day": _day(), "workspace_id": g.workspace_id},
        {"$inc": {"seconds": result["seconds"], "count": 1}}, upsert=True)

    return jsonify({"notes": result["text"], "seconds": round(result["seconds"])})
