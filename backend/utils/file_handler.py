import os
from config import Config
from utils.transcripts import ALLOWED, extract_text


def read_uploaded_file(file):
    """Read an uploaded notes/transcript file in memory (nothing is saved to disk)."""

    ext = os.path.splitext(file.filename.lower())[1]
    if ext not in ALLOWED:
        raise ValueError("Allowed files: .txt, .md, .vtt, .srt, .docx, .pdf")

    raw = file.read(Config.MAX_UPLOAD_BYTES + 1)

    if len(raw) > Config.MAX_UPLOAD_BYTES:
        raise ValueError("File too large (max 2 MB)")

    return extract_text(ext, raw)
