"""Speech to text through Groq's Whisper models (uses the Groq SDK that the AI features already use).

The audio is held in memory (or by the web framework's temporary upload file) only while the request runs.
It is never kept, and neither the audio nor the transcript is written to the logs."""
import re
from config import Config

ALLOWED_EXT = (".mp3", ".m4a", ".wav", ".webm", ".ogg", ".flac", ".mp4", ".mpeg", ".mpga")   # Groq's documented list


class TranscribeError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def sniff(data):
    """Which audio container the first bytes belong to, or None. The file name and the browser's
    content-type are not trusted: a renamed text file or executable is refused here."""
    head = bytes(data[:16])
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"\x1a\x45\xdf\xa3":          # EBML: webm / matroska
        return "webm"
    if head[4:8] == b"ftyp":                      # mp4 / m4a
        return "mp4"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):   # mp3 tag or frame sync
        return "mp3"
    return None


def _clean(text):
    text = "".join(ch for ch in str(text or "") if ch in "\n\t" or ch.isprintable())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(" ".join(l.split()) for l in text.split("\n"))).strip()


def _seconds(resp, size_bytes):
    """Audio length from Groq's answer; if it is missing assume a low bitrate (4 KB/s) so we over-count rather than under-count."""
    value = getattr(resp, "duration", None)
    if value is None:
        value = (getattr(resp, "model_extra", None) or {}).get("duration")
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return size_bytes / 4000


def transcribe_audio(data, filename, language=None):
    """Returns {"text", "seconds"}. Raises TranscribeError with a message that is safe to show."""
    import groq
    from services.ai_service import client

    kwargs = {"model": Config.STT_MODEL, "file": (filename, bytes(data)), "response_format": "verbose_json",
              "temperature": 0.0, "timeout": 100}
    if language:
        kwargs["language"] = language
    try:
        resp = client.audio.transcriptions.create(**kwargs)
    except groq.RateLimitError:
        raise TranscribeError(429, "The speech service is busy right now. Please try again in a minute.")
    except (groq.BadRequestError, groq.UnprocessableEntityError):
        raise TranscribeError(400, "The speech service could not read this audio. Try mp3, m4a or wav.")
    except (groq.APIConnectionError, groq.APITimeoutError):
        raise TranscribeError(502, "Could not reach the speech service. Please try again.")
    except Exception as e:                          # auth problems, outages, anything else: log the type only, never details
        print("transcription failed:", type(e).__name__)
        raise TranscribeError(502, "Transcription failed. Please try again.")
    return {"text": _clean(getattr(resp, "text", "")), "seconds": _seconds(resp, len(data))}
