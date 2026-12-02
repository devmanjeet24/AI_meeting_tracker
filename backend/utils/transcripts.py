"""Turn an uploaded file into plain meeting text. Supported: .txt .md .vtt .srt .docx .pdf.
Every file is untrusted input: size limits, no XML entities, no zip or PDF decompression bombs, a time limit
for PDFs, and any parser failure becomes a clean "could not read this file" message."""
import contextlib
import html
import io
import re
import signal
import threading
import time
import zipfile
import xml.etree.ElementTree as ET
import zlib

ALLOWED = (".txt", ".md", ".vtt", ".srt", ".docx", ".pdf")
MAX_XML_BYTES = 8 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000

_TS = re.compile(r"^\s*(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3}\s*-->\s*(?:\d{1,2}:)?\d{2}:\d{2}[.,]\d{3}")
_VOICE = re.compile(r"<v(?:\.[^\s>]*)?\s+([^>]+)>")
_TAG = re.compile(r"<[^>]+>")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

MAX_PDF_PAGES = 200
MAX_PDF_CHARS = 1_000_000
PDF_SECONDS = 10
PDF_STREAM_LIMIT = 8 * 1024 * 1024      # pypdf's own default is 75 MB, too much for a small free server


class _Refuse(ValueError):
    """A reason that is safe to show to the user."""


# pypdf's defaults assume a big server (75 MB per stream, 300 MB of decoding work). A tiny hostile PDF can inflate to
# hundreds of MB, so while WE read a PDF we cap everything near what a meeting transcript needs. pypdf's configuration
# is scoped to the current request (a ContextVar), so this affects nothing else and is safe with several threads.
PDF_LIMITS = {
    "zlib_maximum_output_length": PDF_STREAM_LIMIT, "lzw_maximum_output_length": PDF_STREAM_LIMIT,
    "run_length_maximum_output_length": PDF_STREAM_LIMIT, "array_based_stream_maximum_output_length": PDF_STREAM_LIMIT,
    "brotli_maximum_output_length": PDF_STREAM_LIMIT, "jbig2_maximum_output_length": PDF_STREAM_LIMIT,
    "maximum_declared_stream_length": PDF_STREAM_LIMIT, "image_maximum_buffer_size": PDF_STREAM_LIMIT,
    "stream_decoding_work_maximum_length": 4 * PDF_STREAM_LIMIT,
    "page_tree_maximum_entries": 5000, "annotations_maximum_per_page": 2000,
}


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


@contextlib.contextmanager
def _time_limit(seconds):
    """Hard stop for a runaway parser. Works in a normal server worker (main thread, POSIX); elsewhere (the
    threaded dev server) the per-page deadline below is the fallback."""
    usable = hasattr(signal, "SIGALRM") and threading.current_thread() is threading.main_thread()
    if not usable:
        yield
        return

    def _boom(signum, frame):
        raise TimeoutError()

    previous = signal.signal(signal.SIGALRM, _boom)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def _tidy(text):
    text = "".join(ch for ch in text if ch in "\n\t" or ch.isprintable())
    lines = [" ".join(line.split()) for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def pdf_to_text(raw):
    """Text of a normal (text-based) PDF. Scanned/image-only and password-protected PDFs are refused."""
    try:
        from pypdf import PdfReader, apply_configuration
    except ImportError:
        raise _Refuse("PDF support is not installed on this server")
    if raw[:1024].find(b"%PDF-") < 0:
        raise _Refuse("This is not a PDF file")

    parts, total = [], 0
    try:
        with _time_limit(PDF_SECONDS), apply_configuration(**PDF_LIMITS):
            started = time.monotonic()
            reader = PdfReader(io.BytesIO(raw))
            if reader.is_encrypted:
                try:
                    opened = reader.decrypt("")           # many PDFs are 'encrypted' with an empty password
                except Exception:
                    opened = 0
                if not opened:
                    raise _Refuse("Password-protected PDFs are not supported")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise _Refuse(f"This PDF has too many pages (max {MAX_PDF_PAGES})")
            for page in reader.pages:
                if time.monotonic() - started > PDF_SECONDS:
                    raise TimeoutError()
                text = _tidy(page.extract_text() or "")
                total += len(text)
                if total > MAX_PDF_CHARS:
                    raise _Refuse("This PDF contains too much text")
                if text:
                    parts.append(text)
    except _Refuse:
        raise
    except TimeoutError:
        raise _Refuse("This PDF took too long to read")
    except Exception:                                      # corrupt, truncated, hostile, exotic: never a crash, never a stack trace
        raise _Refuse("This PDF looks damaged or could not be read")

    if not parts:
        raise _Refuse("No text found. Scanned (image-only) PDFs are not supported")
    return "\n\n".join(parts)


def extract_text(ext, raw):
    ext = ext.lower()
    if ext == ".pdf":
        text = pdf_to_text(raw)
    elif ext == ".docx":
        text = docx_to_text(raw)
    elif ext in (".vtt", ".srt"):
        text = subtitles_to_text(_decode(raw))
    elif ext in (".txt", ".md"):
        text = _decode(raw)
    else:
        raise ValueError("Allowed files: .txt, .md, .vtt, .srt, .docx, .pdf")
    if not text.strip():
        raise ValueError("No text found in this file")
    return text
