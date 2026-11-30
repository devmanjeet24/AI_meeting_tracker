"""Turn an uploaded file into plain meeting text. Supported: .txt .md .vtt .srt .docx (no extra libraries).
Every file is untrusted input: size limits, no XML entities, no zip bombs."""
import html
import io
import re
import zipfile
import xml.etree.ElementTree as ET
import zlib

ALLOWED = (".txt", ".md", ".vtt", ".srt", ".docx")
MAX_XML_BYTES = 8 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000

_TS = re.compile(r"^\s*(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3}\s*-->\s*(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3}")
_VOICE = re.compile(r"<v(?:\.[^\s>]*)?\s+([^>]+)>")
_TAG = re.compile(r"<[^>]+>")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _decode(raw):
    return raw.decode("utf-8-sig", errors="replace")


def subtitles_to_text(text):
    """WebVTT / SRT -> 'Speaker: sentence' lines. Drops headers, cue numbers, timestamps, styling and
    repeated lines (auto-captions often repeat each line)."""
    out, in_cue, skip_block = [], False, False
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        s = line.strip()
        if not s:
            in_cue = skip_block = False
            continue
        if skip_block:
            continue
        if not in_cue:
            if s.upper().startswith("WEBVTT"):
                continue
            if re.match(r"^(NOTE|STYLE|REGION)\b", s):
                skip_block = True
                continue
            if _TS.match(s):
                in_cue = True
            continue                      # cue number / cue label lines before the timestamp
        if _TS.match(s):
            continue
        s = _VOICE.sub(lambda m: m.group(1).strip() + ": ", s)
        s = " ".join(html.unescape(_TAG.sub("", s)).split())
        if s and (not out or out[-1] != s):
            out.append(s)
    return "\n".join(out)


def docx_to_text(raw):
    damaged = ValueError("This .docx file looks damaged or is not a Word document")
    if not zipfile.is_zipfile(io.BytesIO(raw)):
        raise damaged
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist()) > MAX_ZIP_ENTRIES:
                raise ValueError("This .docx file has too many parts")
            try:
                info = z.getinfo("word/document.xml")
            except KeyError:
                raise ValueError("This is not a Word document")
            if info.file_size > MAX_XML_BYTES:
                raise ValueError("This document is too large")
            with z.open(info) as f:
                xml = f.read(MAX_XML_BYTES + 1)         # read with a hard cap: never trust the declared size
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error, EOFError):
        raise damaged                                    # corrupt, encrypted or exotic zip: a clean 400, never a crash
    if len(xml) > MAX_XML_BYTES:
        raise ValueError("This document is too large")
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:   # blocks entity-expansion ("billion laughs") attacks
        raise ValueError("This document contains unsupported content")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise ValueError("This .docx file looks damaged")

    lines = []
    for p in root.iter(_W + "p"):
        parts = []
        for node in p.iter():
            if node.tag == _W + "t":
                parts.append(node.text or "")
            elif node.tag in (_W + "tab", _W + "br"):
                parts.append(" ")
        line = " ".join("".join(parts).split())
        if line:
            lines.append(line)
    return "\n".join(lines)


def extract_text(ext, raw):
    ext = ext.lower()
    if ext == ".docx":
        text = docx_to_text(raw)
    elif ext in (".vtt", ".srt"):
        text = subtitles_to_text(_decode(raw))
    elif ext in (".txt", ".md"):
        text = _decode(raw)
    else:
        raise ValueError("Allowed files: .txt, .md, .vtt, .srt, .docx")
    if not text.strip():
        raise ValueError("No text found in this file")
    return text
