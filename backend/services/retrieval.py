"""Keyword retrieval over meetings the caller is ALLOWED to see.
No embeddings (free, no extra service). Visibility filtering happens before this runs."""
import re

_STOP = set("""the a an and or of to in on for with about what who when where why how is are was were be been do did does
we our us you your it this that these those from by at as can could should would will shall may might have has had not
no yes please tell me show list any all give find which there their them they his her its""".split())


def _stem(w):
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def terms(question):
    words = re.findall(r"[a-z0-9]{3,}", (question or "").lower())
    return [_stem(w) for w in dict.fromkeys(words) if w not in _STOP]


def _text(value):
    if isinstance(value, (list, tuple)):
        return " ".join(str(v) for v in value)
    return str(value or "")


_WEIGHTS = (("title", 5), ("tags", 3), ("topics", 3), ("summary", 3), ("decisions", 3), ("risks", 2), ("notes", 1))


def score(meeting, ts):
    total = 0
    for field, weight in _WEIGHTS:
        text = _text(meeting.get(field)).lower()
        for t in ts:
            total += weight * min(text.count(t), 5)
    return total


def snippet(notes, ts, size=1200):
    notes = notes or ""
    low = notes.lower()
    pos = min((p for p in (low.find(t) for t in ts) if p >= 0), default=0)
    start = max(0, pos - size // 4)
    return notes[start:start + size]


def retrieve(meetings, question, limit=6):
    ts = terms(question)
    if not ts:
        return [], ts
    scored = [(score(m, ts), m) for m in meetings]
    scored = [x for x in scored if x[0] > 0]
    scored.sort(key=lambda x: str(x[1].get("created_at", "")), reverse=True)   # newest first...
    scored.sort(key=lambda x: -x[0])                                           # ...then best score (stable)
    return [m for _, m in scored[:limit]], ts
