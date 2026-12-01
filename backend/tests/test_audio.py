import io
import inspect
import httpx
import groq
import pytest
from config import Config
from database.db import audio_usage_collection
from services import transcribe

REQ = httpx.Request("POST", "https://api.groq.com/openai/v1/audio/transcriptions")


def _resp(status):
    return httpx.Response(status, request=REQ)


def wav(n=1500):
    return b"RIFF" + (n + 28).to_bytes(4, "little") + b"WAVE" + b"\x00" * n


FORMATS = {
    "wav": wav(), "ogg": b"OggS" + b"\x00" * 600, "flac": b"fLaC" + b"\x00" * 600,
    "webm": b"\x1a\x45\xdf\xa3" + b"\x00" * 600, "mp4": b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 600,
    "mp3-tag": b"ID3\x03\x00" + b"\x00" * 600, "mp3-frame": b"\xff\xfb\x90\x00" + b"\x00" * 600,
}


@pytest.fixture()
def stt(monkeypatch):
    """Replace Groq: records what was sent and answers with a fixed transcript."""
    calls = []
    state = {"text": "We agreed to launch on Friday.", "seconds": 90.0, "raise": None}

    def fake(data, filename, language=None):
        calls.append({"size": len(data), "filename": filename, "language": language})
        if state["raise"]:
            raise state["raise"]
        return {"text": state["text"], "seconds": state["seconds"]}

    monkeypatch.setattr(transcribe, "transcribe_audio", fake)
    return type("S", (), {"calls": calls, "state": state})


def send(client, team, who="manager", name="meeting.wav", data=None, language=None, field="file"):
    form = {field: (io.BytesIO(wav() if data is None else data), name)}
    if language is not None:
        form["language"] = language
    return client.post("/upload/audio", headers=team.h(who), data=form, content_type="multipart/form-data")


# ======================= the happy path =======================
def test_audio_becomes_notes_text_and_usage_is_recorded(client, team, stt):
    r = send(client, team, language="hi")
    assert r.status_code == 200 and r.get_json() == {"notes": "We agreed to launch on Friday.", "seconds": 90}
    assert stt.calls == [{"size": len(wav()), "filename": "audio.wav", "language": "hi"}]      # our own safe name, not the user's
    row = audio_usage_collection.find_one({})
    assert row["workspace_id"] == team.ws and row["seconds"] == 90 and row["count"] == 1


def test_the_language_is_optional(client, team, stt):
    assert send(client, team).status_code == 200 and stt.calls[0]["language"] is None


@pytest.mark.parametrize("kind", list(FORMATS))
def test_every_supported_container_is_recognised(client, team, stt, kind):
    assert send(client, team, name="a.mp3", data=FORMATS[kind]).status_code == 200


# ======================= who and what =======================
def test_only_managers_and_up_can_upload_audio(client, team, stt):
    assert client.post("/upload/audio", data={"file": (io.BytesIO(wav()), "a.wav")}, content_type="multipart/form-data").status_code == 401
    assert send(client, team, "member").status_code == 403
    for who in ("owner", "admin", "manager"):
        assert send(client, team, who).status_code == 200
    assert stt.calls and len(stt.calls) == 3


@pytest.mark.parametrize("name", ["notes.txt", "run.exe", "song.aac", "noext", "x.mp3.php", "a.pdf"])
def test_other_file_types_are_refused_before_anything_is_sent(client, team, stt, name):
    r = send(client, team, name=name)
    assert r.status_code == 400 and "Allowed audio files" in r.get_json()["error"] and stt.calls == []


@pytest.mark.parametrize("data", [b"just some text, not audio at all" * 20, b"MZ\x90\x00" + b"\x00" * 600, b"%PDF-1.4" + b"\x00" * 600, b"<html>" * 100])
def test_a_renamed_file_is_caught_by_its_first_bytes(client, team, stt, data):
    r = send(client, team, name="meeting.mp3", data=data)
    assert r.status_code == 400 and "does not look like an audio file" in r.get_json()["error"] and stt.calls == []


def test_empty_missing_and_oversized_files(client, team, stt, monkeypatch):
    assert send(client, team, data=b"").status_code == 400
    assert send(client, team, data=b"RIFF").status_code == 400                       # too short to be real audio
    assert client.post("/upload/audio", headers=team.h("manager"), data={}, content_type="multipart/form-data").status_code == 400
    assert send(client, team, field="other").status_code == 400                      # wrong form field
    monkeypatch.setattr(Config, "MAX_AUDIO_BYTES", 2000)
    r = send(client, team, data=wav(5000))
    assert r.status_code == 400 and "too large" in r.get_json()["error"] and stt.calls == []


@pytest.mark.parametrize("lang", ["EN", "english", "e", "en-US", "e1", "../"])
def test_language_must_be_a_two_letter_code(client, team, stt, lang):
    r = send(client, team, language=lang)
    if lang == "EN":
        assert r.status_code == 200 and stt.calls[0]["language"] == "en"            # case is forgiven
    else:
        assert r.status_code == 400 and stt.calls == []


# ======================= the body-size limit is per route =======================
def test_only_the_audio_route_may_receive_a_big_body(client, team, stt, monkeypatch):
    monkeypatch.setattr(Config, "MAX_AUDIO_BYTES", 1_000_000)
    r = send(client, team, data=b"RIFF\x00\x00\x00\x00WAVE" + b"\x00" * 3_000_000)           # 3 MB > 1 MB + 1 MB of overhead room
    assert r.status_code == 413 and "Audio file too large" in r.get_json()["error"]

    # With the real audio allowance, the SAME size is fine on the audio route but refused everywhere else.
    monkeypatch.setattr(Config, "MAX_AUDIO_BYTES", 25 * 1024 * 1024)
    body = b"RIFF\x00\x00\x00\x00WAVE" + b"\x00" * (Config.MAX_REQUEST_BYTES + 500_000)       # about 3.5 MB
    assert send(client, team, data=body).status_code == 200
    for path in ("/meetings/process", "/auth/login", "/upload/notes", "/actions"):
        r = client.post(path, headers=team.h("manager"), data=body, content_type="application/json")
        assert r.status_code == 413 and r.get_json() == {"error": "Request is too large"}, path


# ======================= protecting the shared free quota =======================
def test_one_person_gets_six_uploads_an_hour(client, team, stt, monkeypatch):
    monkeypatch.setattr(Config, "RATE_LIMIT_ENABLED", True)
    codes = [send(client, team).status_code for _ in range(8)]
    assert codes[:6] == [200] * 6 and codes[6:] == [429, 429]
    assert send(client, team, "owner").status_code == 200                              # somebody else is not affected


def test_a_workspace_has_a_daily_audio_allowance(client, team, stt):
    from routes.upload_routes import _day
    audio_usage_collection.insert_one({"day": _day(), "workspace_id": team.ws, "seconds": Config.AUDIO_SECONDS_PER_DAY_WORKSPACE, "count": 3})
    r = send(client, team)
    assert r.status_code == 429 and "workspace reached its daily audio limit" in r.get_json()["error"] and stt.calls == []
    audio_usage_collection.update_many({}, {"$set": {"day": "2000-01-01"}})              # yesterday's use does not count
    assert send(client, team).status_code == 200


def test_the_whole_app_has_a_daily_allowance_too(client, team, stt):
    from routes.upload_routes import _day
    audio_usage_collection.insert_one({"day": _day(), "workspace_id": "some-other-workspace", "seconds": Config.AUDIO_SECONDS_PER_DAY_TOTAL, "count": 9})
    r = send(client, team)
    assert r.status_code == 429 and "daily limit for this app" in r.get_json()["error"] and stt.calls == []


def test_usage_adds_up_and_failed_attempts_are_free(client, team, stt):
    send(client, team); send(client, team)
    assert audio_usage_collection.find_one({})["seconds"] == 180 and audio_usage_collection.find_one({})["count"] == 2
    stt.state["raise"] = transcribe.TranscribeError(502, "down")
    assert send(client, team).status_code == 502
    assert audio_usage_collection.find_one({})["seconds"] == 180                      # nothing was charged for the failure


# ======================= what comes back from Groq =======================
def test_silence_gives_a_clear_message_and_costs_nothing(client, team, stt):
    stt.state["text"] = ""
    r = send(client, team)
    assert r.status_code == 400 and "No speech was found" in r.get_json()["error"] and audio_usage_collection.count_documents({}) == 0


@pytest.mark.parametrize("error,status,text", [
    (transcribe.TranscribeError(429, "The speech service is busy right now. Please try again in a minute."), 429, "busy"),
    (transcribe.TranscribeError(400, "The speech service could not read this audio. Try mp3, m4a or wav."), 400, "could not read"),
    (transcribe.TranscribeError(502, "Could not reach the speech service. Please try again."), 502, "Could not reach"),
])
def test_speech_service_errors_reach_the_user_as_readable_messages(client, team, stt, error, status, text):
    stt.state["raise"] = error
    r = send(client, team)
    assert r.status_code == status and text in r.get_json()["error"]


# ======================= the real SDK wrapper (Groq replaced by a fake client) =======================
class FakeResponse:
    def __init__(self, text="  Hello   team\n\n\n\nbye  ", duration=12.5): self.text, self.duration = text, duration


def fake_client(monkeypatch, behaviour):
    seen = {}

    class T:
        def create(self, **kw):
            seen.update(kw)
            if isinstance(behaviour, Exception):
                raise behaviour
            return behaviour

    monkeypatch.setattr("services.ai_service.client", type("C", (), {"audio": type("A", (), {"transcriptions": T()})()})())
    return seen


def test_the_sdk_call_has_the_right_shape(monkeypatch):
    seen = fake_client(monkeypatch, FakeResponse())
    out = transcribe.transcribe_audio(b"RIFF....WAVE" + b"\x00" * 300, "audio.wav", "hi")
    assert seen["model"] == Config.STT_MODEL == "whisper-large-v3-turbo" and seen["response_format"] == "verbose_json"
    assert seen["temperature"] == 0.0 and seen["language"] == "hi" and seen["timeout"] == 100
    assert seen["file"][0] == "audio.wav" and isinstance(seen["file"][1], bytes)
    assert out == {"text": "Hello team\n\nbye", "seconds": 12.5}                       # whitespace tidied


def test_language_is_not_sent_when_not_chosen(monkeypatch):
    seen = fake_client(monkeypatch, FakeResponse())
    transcribe.transcribe_audio(b"x" * 300, "audio.mp3", None)
    assert "language" not in seen


def test_a_missing_duration_is_estimated_on_the_safe_side(monkeypatch):
    class NoDuration:
        text = "hi"
    fake_client(monkeypatch, NoDuration())
    assert transcribe.transcribe_audio(b"x" * 8000, "a.mp3")["seconds"] == 2.0         # 8000 bytes at the assumed 4 KB/s


@pytest.mark.parametrize("exc,status,fragment", [
    (groq.RateLimitError("rl", response=_resp(429), body=None), 429, "busy"),
    (groq.BadRequestError("bad", response=_resp(400), body=None), 400, "could not read"),
    (groq.UnprocessableEntityError("bad", response=_resp(422), body=None), 400, "could not read"),
    (groq.APIConnectionError(request=REQ), 502, "Could not reach"),
    (groq.APITimeoutError(request=REQ), 502, "Could not reach"),
    (groq.AuthenticationError("SECRET-KEY-gsk_123 invalid", response=_resp(401), body=None), 502, "Transcription failed"),
    (groq.InternalServerError("boom", response=_resp(500), body=None), 502, "Transcription failed"),
    (RuntimeError("internal detail /Users/x/secret.py"), 502, "Transcription failed"),
])
def test_every_kind_of_groq_failure_becomes_a_safe_message(monkeypatch, exc, status, fragment):
    fake_client(monkeypatch, exc)
    with pytest.raises(transcribe.TranscribeError) as e:
        transcribe.transcribe_audio(b"x" * 300, "a.wav")
    assert e.value.status == status and fragment in e.value.message
    assert "SECRET" not in e.value.message and "/Users" not in e.value.message and "gsk_" not in e.value.message


def test_the_installed_groq_sdk_still_has_the_parameters_we_use():
    """Guards against an SDK upgrade silently changing the call."""
    params = inspect.signature(groq.Groq(api_key="x").audio.transcriptions.create).parameters
    for needed in ("model", "file", "language", "response_format", "temperature", "timeout"):
        assert needed in params


def test_sniffing_is_strict_about_the_first_bytes():
    assert transcribe.sniff(b"") is None and transcribe.sniff(b"\xff") is None and transcribe.sniff(b"RIFF\x00\x00\x00\x00AVI ") is None
    assert transcribe.sniff(b"\xff\xe0\x00\x00") == "mp3" and transcribe.sniff(b"\xff\x00") is None
