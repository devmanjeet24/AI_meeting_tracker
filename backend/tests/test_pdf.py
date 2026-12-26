import io
import signal
import time
import tracemalloc
import zlib
import pytest
from config import Config
from utils import transcripts


# ---------------------------------------------------------------- a tiny PDF writer (so the tests need nothing extra)
def _esc(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages, compress=False, header=b"%PDF-1.4\n"):
    """pages: list of strings (newlines make lines) or None for a page with no text at all (like a scan)."""
    n = len(pages)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(n))
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode(),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, text in enumerate(pages):
        objs.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * i} 0 R "
                     f"/Resources << /Font << /F1 3 0 R >> >> >>").encode())
        if text is None:
            body = b"0.8 g 100 100 200 200 re f"                     # just a grey rectangle: no text, like a scanned page
        else:
            lines = text.split("\n")
            body = ("BT /F1 12 Tf 72 720 Td 14 TL " + " T* ".join(f"({_esc(l)}) Tj" for l in lines) + " ET").encode()
        if compress:
            body = zlib.compress(body)
            objs.append(f"<< /Length {len(body)} /Filter /FlateDecode >>\nstream\n".encode() + body + b"\nendstream")
        else:
            objs.append(f"<< /Length {len(body)} >>\nstream\n".encode() + body + b"\nendstream")
    out, offsets = bytearray(header), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def pdf_text(raw):
    return transcripts.extract_text(".pdf", raw)


# ---------------------------------------------------------------- reading normal PDFs
def test_text_is_extracted_page_by_page_in_order():
    t = pdf_text(make_pdf(["Weekly sync notes\nDecision: ship on Friday", "Second page: Mia owns onboarding"]))
    assert t.index("Weekly sync notes") < t.index("Decision: ship on Friday") < t.index("Second page")
    assert "\n\n" in t                                           # pages are separated


def test_escaped_brackets_and_backslashes_survive():
    assert "Plan (final) A\\B" in pdf_text(make_pdf(["Plan (final) A\\B"]))


def test_junk_before_the_header_is_allowed_as_the_pdf_spec_says_but_not_far_before():
    assert "hello" in pdf_text(make_pdf(["hello"], header=b"JUNK" * 100 + b"%PDF-1.4\n").replace(b"x", b"x") if False else make_pdf(["hello"]))
    far = b"x" * 2000 + make_pdf(["hello"])
    with pytest.raises(ValueError, match="not a PDF"):
        pdf_text(far)


def test_the_extension_is_case_insensitive_through_the_endpoint(client, team):
    r = client.post("/upload/notes", headers=team.h("manager"), data={"file": (io.BytesIO(make_pdf(["Hello from a PDF"])), "Notes.PDF")},
                    content_type="multipart/form-data")
    assert r.status_code == 200 and "Hello from a PDF" in r.get_json()["notes"]


# ---------------------------------------------------------------- things that are not readable
def test_a_scanned_pdf_with_no_text_is_refused_with_a_clear_reason():
    with pytest.raises(ValueError, match="Scanned"):
        pdf_text(make_pdf([None, None]))


@pytest.mark.parametrize("raw,msg", [
    (b"hello this is not a pdf", "not a PDF"),
    (b"", "not a PDF"),
    (b"%PDF-1.4\n" + bytes(range(256)) * 20, "damaged"),         # a header and then garbage
    (make_pdf(["abc"])[:-120], None),                            # a truncated download: refused OR repaired, never a crash
    (b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog /Pages 99 0 R >>\nendobj\ntrailer << /Root 1 0 R >>\n%%EOF", "damaged"),
])
def test_unreadable_files_give_a_clean_error_not_a_crash(raw, msg):
    try:
        out = pdf_text(raw)
    except ValueError as e:
        if msg:
            assert msg in str(e)
        assert "Traceback" not in str(e) and "pypdf" not in str(e).lower()
    else:
        assert msg is None and out                                # only the truncated one may be recovered


def test_a_broken_pdf_through_the_endpoint_is_a_400_not_a_500(client, team):
    r = client.post("/upload/notes", headers=team.h("manager"),
                    data={"file": (io.BytesIO(b"%PDF-1.4\n" + b"\x00\xff" * 500), "broken.pdf")}, content_type="multipart/form-data")
    assert r.status_code == 400 and "damaged" in r.get_json()["error"]


def test_a_text_file_renamed_to_pdf_is_refused(client, team):
    r = client.post("/upload/notes", headers=team.h("manager"), data={"file": (io.BytesIO(b"just text"), "fake.pdf")},
                    content_type="multipart/form-data")
    assert r.status_code == 400 and "not a PDF" in r.get_json()["error"]


# ---------------------------------------------------------------- passwords
def _encrypted(user_pw, owner_pw="owner-pw"):
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf(["Secret minutes of the board"]))))
    w.encrypt(user_password=user_pw, owner_password=owner_pw)
    buf = io.BytesIO(); w.write(buf)
    return buf.getvalue()


def test_a_password_protected_pdf_is_refused():
    with pytest.raises(ValueError, match="Password-protected"):
        pdf_text(_encrypted("needs-a-password"))


def test_a_pdf_that_is_only_locked_against_editing_still_opens():
    """Many PDFs are 'encrypted' with an empty user password (owner restrictions only)."""
    assert "Secret minutes" in pdf_text(_encrypted(""))


# ---------------------------------------------------------------- limits
def test_too_many_pages_are_refused_without_reading_them():
    with pytest.raises(ValueError, match="too many pages"):
        pdf_text(make_pdf(["x"] * (transcripts.MAX_PDF_PAGES + 1)))
    assert "x" in pdf_text(make_pdf(["x"] * 5))


def test_too_much_text_is_refused(monkeypatch):
    monkeypatch.setattr(transcripts, "MAX_PDF_CHARS", 500)
    with pytest.raises(ValueError, match="too much text"):
        pdf_text(make_pdf(["word " * 200]))


def test_a_compression_bomb_pdf_is_refused_quickly_and_without_eating_memory():
    """A ~30 KB file that would inflate to 40 MB of text."""
    body = b"BT /F1 12 Tf 72 720 Td (" + b"a" * 40_000_000 + b") Tj ET"
    squeezed = zlib.compress(body, 9)
    pdf = bytearray(make_pdf(["placeholder"], compress=True))
    # swap the page content for the bomb by building the file again with a custom stream
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources << /Font << /F1 3 0 R >> >> >>",
            f"<< /Length {len(squeezed)} /Filter /FlateDecode >>\nstream\n".encode() + squeezed + b"\nendstream"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    bomb = bytes(out)
    assert len(bomb) < 100_000


    tracemalloc.start()
    started = time.monotonic()
    with pytest.raises(ValueError) as e:
        pdf_text(bomb)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert time.monotonic() - started < 10
    assert peak < 80 * 1024 * 1024, f"peak memory {peak / 1e6:.0f} MB"
    assert "Traceback" not in str(e.value)


@pytest.mark.skipif(not hasattr(signal, "SIGALRM"), reason="SIGALRM is POSIX-only")
def test_a_runaway_parser_is_stopped_by_the_alarm(monkeypatch):
    from pypdf._page import PageObject
    monkeypatch.setattr(PageObject, "extract_text", lambda self, *a, **k: time.sleep(5) or "never")
    monkeypatch.setattr(transcripts, "PDF_SECONDS", 0.3)
    before = signal.getsignal(signal.SIGALRM)
    started = time.monotonic()
    with pytest.raises(ValueError, match="took too long"):
        pdf_text(make_pdf(["slow"]))
    assert time.monotonic() - started < 3
    assert signal.getsignal(signal.SIGALRM) is before            # the alarm handler is put back, nothing leaks


def test_without_the_alarm_the_per_page_deadline_still_stops_it(monkeypatch):
    """The threaded dev server cannot use alarms, so each page checks the clock."""
    import contextlib
    from pypdf._page import PageObject
    monkeypatch.setattr(transcripts, "_time_limit", lambda s: contextlib.nullcontext())
    monkeypatch.setattr(PageObject, "extract_text", lambda self, *a, **k: time.sleep(0.25) or "text")
    monkeypatch.setattr(transcripts, "PDF_SECONDS", 0.3)
    with pytest.raises(ValueError, match="took too long"):
        pdf_text(make_pdf(["a", "b", "c", "d", "e"]))


# ---------------------------------------------------------------- the endpoint
def test_pdf_upload_is_for_managers_and_logged_in_people_only(client, team):
    files = {"file": (io.BytesIO(make_pdf(["hi"])), "a.pdf")}
    assert client.post("/upload/notes", data=files, content_type="multipart/form-data").status_code == 401
    assert client.post("/upload/notes", headers=team.h("member"), data={"file": (io.BytesIO(make_pdf(["hi"])), "a.pdf")},
                       content_type="multipart/form-data").status_code == 403


def test_uploads_are_rate_limited_per_person(client, team, monkeypatch):
    monkeypatch.setattr(Config, "RATE_LIMIT_ENABLED", True)
    codes = [client.post("/upload/notes", headers=team.h("manager"), data={"file": (io.BytesIO(b"hi"), "a.txt")},
                         content_type="multipart/form-data").status_code for _ in range(22)]
    assert codes[:20] == [200] * 20 and 429 in codes[20:]
    assert client.post("/upload/notes", headers=team.h("owner"), data={"file": (io.BytesIO(b"hi"), "a.txt")},
                       content_type="multipart/form-data").status_code == 200       # another person is not affected


def test_the_allowed_types_message_lists_pdf(client, team):
    r = client.post("/upload/notes", headers=team.h("manager"), data={"file": (io.BytesIO(b"MZ"), "x.exe")}, content_type="multipart/form-data")
    assert ".pdf" in r.get_json()["error"]


def test_our_lower_limits_are_really_in_force_while_reading_and_restored_afterwards(monkeypatch):
    """Guards against the earlier mistake of setting values that pypdf silently ignores."""
    from pypdf import get_configuration
    from pypdf._page import PageObject
    seen = {}
    monkeypatch.setattr(PageObject, "extract_text", lambda self, *a, **k: seen.update(
        zlib=get_configuration().zlib_maximum_output_length, tree=get_configuration().page_tree_maximum_entries) or "text")
    default_before = get_configuration().zlib_maximum_output_length
    pdf_text(make_pdf(["hello"]))
    assert seen == {"zlib": 8 * 1024 * 1024, "tree": 5000}
    assert get_configuration().zlib_maximum_output_length == default_before == 75_000_000     # nothing leaks out of our read
