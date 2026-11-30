import io
import zipfile
from datetime import datetime, timedelta, timezone
import pytest
from config import Config
from database.db import (
    meetings_collection, actions_collection, notifications_collection, users_collection,
)
from services import mailer
from services.digest import build_digest, run_digest
from utils import transcripts
from utils.timeutil import iso, occurrences, parse_when


def when(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).isoformat()


@pytest.fixture()
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "ASYNC", False)
    monkeypatch.setattr(Config, "SMTP_USER", "me@gmail.com")
    monkeypatch.setattr(Config, "SMTP_APP_PASSWORD", "x" * 16)
    monkeypatch.setattr(mailer, "_deliver", lambda to, subject, body, attachments=(): sent.append((to, subject, body, attachments)))
    return sent


def series(client, team, who="manager", freq="weekly", count=4, **over):
    body = {"title": "Weekly sync", "scheduled_at": when(days=1), "timezone": "UTC", "duration_min": 30,
            "attendee_ids": [team.uid("member")], "recurrence": {"freq": freq, "count": count}}
    body.update(over)
    return client.post("/meetings/schedule", headers=team.h(who), json=body)


# =============================== recurring meetings ===============================
def test_weekly_series_creates_linked_meetings_one_week_apart(client, team):
    r = series(client, team, count=4)
    assert r.status_code == 201 and len(r.get_json()["occurrence_ids"]) == 4
    docs = list(meetings_collection.find({}).sort("scheduled_at", 1))
    assert len({d["series_id"] for d in docs}) == 1
    assert [d["series_index"] for d in docs] == [1, 2, 3, 4] and {d["series_total"] for d in docs} == {4}
    times = [parse_when(d["scheduled_at"]) for d in docs]
    assert all(b - a == timedelta(days=7) for a, b in zip(times, times[1:]))
    assert all(d["status"] == "scheduled" and d["attendee_ids"] == [team.uid("member")] for d in docs)


def test_a_series_sends_one_notification_and_one_email_with_every_date(client, team, outbox):
    series(client, team, count=5)
    assert notifications_collection.count_documents({"user_id": team.uid("member")}) == 1
    assert len(outbox) == 1
    to, subject, body, attachments = outbox[0]
    assert to == "member@t.com" and "Recurring meeting scheduled" in subject and "5 meetings" in body
    ics = attachments[0]["content"]
    assert ics.count(b"BEGIN:VEVENT") == 5 and ics.count(b"BEGIN:VCALENDAR") == 1
    assert len(set(l for l in ics.split(b"\r\n") if l.startswith(b"UID:"))) == 5     # distinct event ids


@pytest.mark.parametrize("rec", [
    {"freq": "yearly", "count": 3}, {"freq": "weekly", "count": 1}, {"freq": "weekly", "count": 27},
    {"freq": "weekly", "count": "x"}, {"freq": "weekly"}, "weekly", 5, ["weekly"],
])
def test_bad_recurrence_is_rejected_and_nothing_is_created(client, team, rec):
    r = client.post("/meetings/schedule", headers=team.h("manager"),
                    json={"title": "x", "scheduled_at": when(days=1), "recurrence": rec})
    assert r.status_code == 400 and meetings_collection.count_documents({}) == 0


def test_no_recurrence_still_makes_a_single_meeting(client, team):
    r = client.post("/meetings/schedule", headers=team.h("manager"), json={"title": "x", "scheduled_at": when(days=1)})
    assert r.status_code == 201 and "occurrence_ids" not in r.get_json()
    assert meetings_collection.count_documents({}) == 1 and "series_id" not in meetings_collection.find_one({})


def test_members_cannot_create_series(client, team):
    assert series(client, team, who="member").status_code == 403


def test_daylight_saving_keeps_the_local_time(client, team):
    # 09:00 in New York on 1 March 2027 (EST). US clocks go forward on 14 March.
    r = series(client, team, count=3, timezone="America/New_York", scheduled_at="2027-03-01T09:00:00-05:00")
    assert r.status_code == 201
    got = [d["scheduled_at"] for d in meetings_collection.find({}).sort("scheduled_at", 1)]
    assert got == ["2027-03-01T14:00:00+00:00", "2027-03-08T14:00:00+00:00", "2027-03-15T13:00:00+00:00"]


def test_occurrence_arithmetic():
    start = datetime(2027, 1, 31, 9, 0, tzinfo=timezone.utc)
    assert [iso(d)[:10] for d in occurrences(start, "UTC", "monthly", 4)] == ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30"]
    assert [iso(d)[:10] for d in occurrences(start, "UTC", "daily", 3)] == ["2027-01-31", "2027-02-01", "2027-02-02"]
    assert [iso(d)[:10] for d in occurrences(start, "UTC", "biweekly", 3)] == ["2027-01-31", "2027-02-14", "2027-02-28"]
    assert iso(occurrences(start, "Not/AZone", "weekly", 2)[1]) == "2027-02-07T09:00:00+00:00"    # unknown zone: falls back to UTC


def _ids(team):
    return [str(d["_id"]) for d in meetings_collection.find({}).sort("scheduled_at", 1)]


def test_cancel_this_meeting_only(client, team):
    series(client, team, count=4)
    ids = _ids(team)
    r = client.post(f"/meetings/{ids[1]}/cancel", headers=team.h("manager"), json={"scope": "one"})
    assert r.get_json()["cancelled"] == 1
    assert [d["status"] for d in meetings_collection.find({}).sort("scheduled_at", 1)] == ["scheduled", "cancelled", "scheduled", "scheduled"]


def test_cancel_this_and_all_following_sends_one_cancellation(client, team, outbox):
    series(client, team, count=5)
    ids = _ids(team); outbox.clear()
    r = client.post(f"/meetings/{ids[2]}/cancel", headers=team.h("manager"), json={"scope": "future"})
    assert r.get_json()["cancelled"] == 3
    assert [d["status"] for d in meetings_collection.find({}).sort("scheduled_at", 1)] == ["scheduled", "scheduled", "cancelled", "cancelled", "cancelled"]
    assert len(outbox) == 1 and outbox[0][3][0]["content"].count(b"STATUS:CANCELLED") == 3 and b"METHOD:CANCEL" in outbox[0][3][0]["content"]


def test_cancel_scope_validation_and_non_series(client, team):
    series(client, team, count=2)
    ids = _ids(team)
    assert client.post(f"/meetings/{ids[0]}/cancel", headers=team.h("manager"), json={"scope": "everything"}).status_code == 400
    single = client.post("/meetings/schedule", headers=team.h("manager"), json={"title": "solo", "scheduled_at": when(days=2)}).get_json()["_id"]
    assert client.post(f"/meetings/{single}/cancel", headers=team.h("manager"), json={"scope": "future"}).get_json()["cancelled"] == 1
    assert client.post(f"/meetings/{ids[0]}/cancel", headers=team.h("member"), json={"scope": "future"}).status_code == 403


def test_future_cancel_never_touches_another_series_or_workspace(client, team):
    series(client, team, count=3, title="A"); series(client, team, count=3, title="B")
    a = meetings_collection.find_one({"title": "A", "series_index": 1})
    client.post(f"/meetings/{a['_id']}/cancel", headers=team.h("manager"), json={"scope": "future"})
    assert meetings_collection.count_documents({"title": "B", "status": "scheduled"}) == 3


# =============================== RSVP ===============================
def _meeting(client, team, attendees=("member",)):
    r = client.post("/meetings/schedule", headers=team.h("manager"),
                    json={"title": "Plan", "scheduled_at": when(days=1), "attendee_ids": [team.uid(a) for a in attendees]})
    return r.get_json()["_id"]


def _rsvp(client, team, who, mid, answer="yes"):
    return client.post(f"/meetings/{mid}/rsvp", headers=team.h(who), json={"response": answer})


def test_invited_person_can_answer_and_organiser_is_told(client, team):
    mid = _meeting(client, team)
    assert _rsvp(client, team, "member", mid, "yes").status_code == 200
    n = notifications_collection.find({"user_id": team.uid("manager"), "type": "rsvp"})
    assert [x["title"] for x in n] == ["Mia Member is going to"]


def test_organiser_is_only_told_when_the_answer_changes(client, team):
    mid = _meeting(client, team)
    _rsvp(client, team, "member", mid, "yes"); _rsvp(client, team, "member", mid, "yes")
    assert notifications_collection.count_documents({"type": "rsvp"}) == 1
    _rsvp(client, team, "member", mid, "no")
    assert notifications_collection.count_documents({"type": "rsvp"}) == 2


@pytest.mark.parametrize("answer", ["", "YES", "nope", None, 1])
def test_invalid_rsvp_answers(client, team, answer):
    assert _rsvp(client, team, "member", _meeting(client, team), answer).status_code == 400


def test_only_invited_people_may_answer(client, team):
    mid = _meeting(client, team)
    assert _rsvp(client, team, "member2", mid).status_code == 404          # cannot even see it
    assert _rsvp(client, team, "outsider", mid).status_code == 404
    assert _rsvp(client, team, "owner", mid).status_code == 403            # can see it, but was not invited
    assert client.post(f"/meetings/{mid}/rsvp", json={"response": "yes"}).status_code == 401


def test_cannot_answer_for_a_finished_or_cancelled_meeting(client, team):
    mid = _meeting(client, team)
    client.post(f"/meetings/{mid}/cancel", headers=team.h("manager"))
    assert _rsvp(client, team, "member", mid).status_code == 400


def test_answers_are_private_to_the_person_and_to_managers(client, team):
    mid = _meeting(client, team, attendees=("member", "member2"))
    _rsvp(client, team, "member", mid, "yes"); _rsvp(client, team, "member2", mid, "no")
    mine = client.get(f"/meetings/{mid}", headers=team.h("member")).get_json()["rsvp"]
    assert list(mine) == [team.uid("member")] and mine[team.uid("member")]["response"] == "yes"
    all_ = client.get(f"/meetings/{mid}", headers=team.h("manager")).get_json()["rsvp"]
    assert set(all_) == {team.uid("member"), team.uid("member2")}
    for path in ("/meetings", "/meetings/upcoming"):
        rows = client.get(path, headers=team.h("manager")).get_json()
        assert rows and all("rsvp" not in r for r in rows)
    cal = client.get("/meetings/calendar", headers=team.h("manager"), query_string={"from": when(days=-1), "to": when(days=5)}).get_json()
    assert cal and all("rsvp" not in r for r in cal)


# =============================== pre-meeting brief ===============================
def _complete(client, team, mid, notes="We agreed."):
    return client.post(f"/meetings/{mid}/notes", headers=team.h("manager"), json={"notes": notes})


def test_brief_shows_previous_summary_and_only_open_tasks(client, team):
    series(client, team, count=3)
    ids = _ids(team)
    assert _complete(client, team, ids[0]).status_code == 200
    tasks = list(actions_collection.find({"meeting_id": ids[0]}))
    assert len(tasks) == 2
    actions_collection.update_one({"_id": tasks[0]["_id"]}, {"$set": {"status": "Done"}})
    b = client.get(f"/meetings/{ids[1]}/brief", headers=team.h("manager")).get_json()
    assert b["previous"]["id"] == ids[0] and b["previous"]["summary"] == "Team agreed to launch."
    assert [t["task"] for t in b["open_tasks"]] == [tasks[1]["task"]]


def test_brief_skips_meetings_that_were_not_held(client, team):
    series(client, team, count=4)
    ids = _ids(team)
    _complete(client, team, ids[0])
    client.post(f"/meetings/{ids[1]}/cancel", headers=team.h("manager"))
    assert client.get(f"/meetings/{ids[3]}/brief", headers=team.h("manager")).get_json()["previous"]["id"] == ids[0]
    assert client.get(f"/meetings/{ids[0]}/brief", headers=team.h("manager")).get_json() == {"previous": None, "open_tasks": []}


def test_brief_for_a_one_off_meeting_is_empty(client, team):
    assert client.get(f"/meetings/{_meeting(client, team)}/brief", headers=team.h("manager")).get_json() == {"previous": None, "open_tasks": []}


def test_brief_respects_who_can_see_what(client, team):
    series(client, team, count=2)
    ids = _ids(team)
    _complete(client, team, ids[0])
    t = list(actions_collection.find({"meeting_id": ids[0]}))
    actions_collection.update_one({"_id": t[0]["_id"]}, {"$set": {"assignee_id": team.uid("member")}})
    actions_collection.update_one({"_id": t[1]["_id"]}, {"$set": {"assignee_id": team.uid("manager")}})
    b = client.get(f"/meetings/{ids[1]}/brief", headers=team.h("member")).get_json()
    assert [x["id"] for x in b["open_tasks"]] == [str(t[0]["_id"])]                        # only her own task
    assert client.get(f"/meetings/{ids[1]}/brief", headers=team.h("member2")).status_code == 404   # not invited
    assert client.get(f"/meetings/{ids[1]}/brief", headers=team.h("outsider")).status_code == 404


# =============================== weekly digest ===============================
def _task(team, assignee, **over):
    d = {"task": "Write report", "assignee_id": team.uid(assignee), "status": "Pending", "deadline": "", "workspace_id": team.ws}
    d.update(over)
    return actions_collection.insert_one(d).inserted_id


def test_digest_text_orders_sections_and_caps_long_lists():
    today = datetime(2026, 12, 1).date()
    tasks = [{"task": "Old one", "deadline": "2026-11-20", "status": "Pending"},
             {"task": "Soon one", "deadline": "2026-12-03", "status": "Pending"}] + \
            [{"task": f"Later {i}", "deadline": "", "status": "Pending"} for i in range(12)]
    subject, body = build_digest("Mia\r\nBcc: x@y.z", tasks, [], 3, today)
    assert subject == "Your week: 1 overdue, 14 open"
    assert body.index("Overdue (1)") < body.index("Due in the next 7 days (1)") < body.index("Other open tasks (12)")
    assert "...and 4 more" in body and "finished 3 tasks" in body and "\r" not in body.split("\n")[0]


def test_digest_goes_only_to_people_with_something_to_report(client, team, outbox):
    _task(team, "member")
    r = run_digest()
    assert r["sent"] == 1 and [m[0] for m in outbox] == ["member@t.com"]
    assert r["nothing_to_report"] >= 4         # everybody else has no tasks or meetings


def test_digest_is_not_repeated_within_six_days(client, team, outbox):
    _task(team, "member")
    run_digest()
    again = run_digest()
    assert again["sent"] == 0 and again["skipped_recently"] == 1 and len(outbox) == 1
    later = run_digest(now=datetime.now(timezone.utc) + timedelta(days=7))
    assert later["sent"] == 1 and len(outbox) == 2


def test_digest_respects_opt_outs(client, team, outbox):
    _task(team, "member"); _task(team, "member2"); _task(team, "manager")
    users_collection.update_one({"email": "member@t.com"}, {"$set": {"email_digest": False}})
    users_collection.update_one({"email": "member2@t.com"}, {"$set": {"email_notifications": False}})
    run_digest()
    assert [m[0] for m in outbox] == ["manager@t.com"]


def test_digest_includes_only_meetings_you_are_part_of(client, team, outbox):
    series_ids = client.post("/meetings/schedule", headers=team.h("manager"),
                             json={"title": "Mine", "scheduled_at": when(days=2), "attendee_ids": [team.uid("member")]}).get_json()
    client.post("/meetings/schedule", headers=team.h("manager"),
                json={"title": "Not Mine", "scheduled_at": when(days=2), "attendee_ids": [team.uid("member2")]})
    outbox.clear()
    run_digest()
    by_user = {m[0]: m[2] for m in outbox}
    assert "Mine" in by_user["member@t.com"] and "Not Mine" not in by_user["member@t.com"]
    assert "Not Mine" in by_user["member2@t.com"] and "Mine:" not in by_user["member2@t.com"].replace("Not Mine", "")
    assert "Mine" in by_user["manager@t.com"]                      # the organiser sees both of theirs


def test_digest_without_email_configured_counts_and_does_not_mark_as_sent(client, team):
    _task(team, "member")
    r = run_digest()
    assert r["sent"] == 0 and r["no_email_configured"] == 1
    assert "last_digest_at" not in users_collection.find_one({"email": "member@t.com"})


def test_digest_endpoint_needs_the_cron_secret(client, team, monkeypatch, outbox):
    assert client.post("/jobs/digest").status_code == 404                          # disabled until a secret is set
    monkeypatch.setattr(Config, "CRON_SECRET", "s3cret-s3cret")
    assert client.post("/jobs/digest").status_code == 401
    assert client.post("/jobs/digest", headers={"X-Cron-Secret": "wrong"}).status_code == 401
    _task(team, "member")
    r = client.post("/jobs/digest", headers={"X-Cron-Secret": "s3cret-s3cret"})
    assert r.status_code == 200 and r.get_json()["sent"] == 1


def test_digest_preference_is_saved_and_returned(client, team):
    assert client.get("/auth/me", headers=team.h("member")).get_json()["email_digest"] is True
    assert client.patch("/auth/me", headers=team.h("member"), json={"email_digest": False}).status_code == 200
    assert client.get("/auth/me", headers=team.h("member")).get_json()["email_digest"] is False


# =============================== transcript import ===============================
VTT = """WEBVTT - generated

NOTE this is a comment
that spans two lines

STYLE
::cue { color: red }

1
00:00:01.000 --> 00:00:04.000 align:start position:0%
<v Alice>Hello everyone, welcome.</v>

2
00:00:04.500 --> 00:00:07.000
<v Bob>Thanks &amp; hi!</v>

3
00:00:07.000 --> 00:00:09.000
<v Bob>Thanks &amp; hi!</v>

00:00:09.000 --> 00:00:12.000
<c.yellow>Plain line</c> with <i>tags</i>
second line of the cue
"""


def test_vtt_becomes_clean_speaker_lines():
    assert transcripts.extract_text(".vtt", VTT.encode()) == (
        "Alice: Hello everyone, welcome.\nBob: Thanks & hi!\nPlain line with tags\nsecond line of the cue")


def test_srt_becomes_clean_lines():
    srt = "1\r\n00:00:01,000 --> 00:00:03,000\r\nShip it Friday.\r\n\r\n2\r\n00:00:03,500 --> 00:00:05,000\r\n<b>Agreed</b>\r\n"
    assert transcripts.extract_text(".srt", srt.encode()) == "Ship it Friday.\nAgreed"


def _docx(body_xml, extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", body_xml)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return buf.getvalue()


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def test_docx_text_is_extracted_paragraph_by_paragraph():
    xml = (f'<w:document {W}><w:body><w:p><w:r><w:t>Decisions</w:t></w:r></w:p>'
           f'<w:p><w:r><w:t>Launch on</w:t></w:r><w:r><w:tab/><w:t>15 Dec</w:t></w:r></w:p><w:p/></w:body></w:document>')
    assert transcripts.extract_text(".docx", _docx(xml)) == "Decisions\nLaunch on 15 Dec"


def _zip_with(name, data=b"<x/>"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, data)
    return buf.getvalue()


def _corrupt_zip():
    raw = bytearray(_docx("<x/>"))
    raw[raw.rfind(b"PK\x01\x02") + 2] = 0       # break the signature of the central directory entry
    return bytes(raw)


@pytest.mark.parametrize("raw,msg", [
    (b"not a zip at all", "damaged"),
    (_zip_with("word/other-file.xml"), "not a Word document"),
    (_docx("<w:document"), "damaged"),
    (_corrupt_zip(), "damaged"),               # looks like a zip but is broken: must be a clean error, not a crash
    (_docx("<x/>")[:-30], "damaged"),          # truncated download
])
def test_bad_docx_files_are_refused(raw, msg):
    with pytest.raises(ValueError) as e:
        transcripts.extract_text(".docx", raw)
    assert msg in str(e.value)


def test_a_broken_docx_through_the_endpoint_is_a_400_not_a_500(client, team):
    r = _upload(client, team, "broken.docx", _corrupt_zip())
    assert r.status_code == 400 and "damaged" in r.get_json()["error"]


def test_docx_entity_bomb_is_refused():
    bomb = ('<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
            f'<w:document {W}><w:body><w:p><w:r><w:t>&b;</w:t></w:r></w:p></w:body></w:document>')
    with pytest.raises(ValueError, match="unsupported"):
        transcripts.extract_text(".docx", _docx(bomb))


def test_docx_zip_bomb_is_refused_even_though_the_file_is_tiny():
    raw = _docx(f'<w:document {W}>' + "a" * (9 * 1024 * 1024) + "</w:document>")
    assert len(raw) < 100_000                       # a 9 MB XML compresses to a few KB
    with pytest.raises(ValueError, match="too large"):
        transcripts.extract_text(".docx", raw)


def test_empty_results_and_unknown_types_are_refused():
    with pytest.raises(ValueError, match="No text"):
        transcripts.extract_text(".vtt", b"WEBVTT\n\n")
    with pytest.raises(ValueError, match="Allowed files"):
        transcripts.extract_text(".exe", b"MZ")


def _upload(client, team, name, data, who="manager"):
    return client.post("/upload/notes", headers=team.h(who), data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")


def test_upload_endpoint_accepts_transcripts(client, team):
    r = _upload(client, team, "meet.vtt", VTT.encode())
    assert r.status_code == 200 and r.get_json()["notes"].startswith("Alice: Hello everyone")
    assert _upload(client, team, "notes.TXT", b"plain notes").get_json()["notes"] == "plain notes"
    xml = f'<w:document {W}><w:body><w:p><w:r><w:t>From Word</w:t></w:r></w:p></w:body></w:document>'
    assert _upload(client, team, "m.docx", _docx(xml)).get_json()["notes"] == "From Word"


@pytest.mark.parametrize("name,data,code,msg", [
    ("virus.exe", b"MZ", 400, "Allowed files"), ("empty.vtt", b"WEBVTT\n", 400, "No text"),
    ("big.txt", b"x" * (2 * 1024 * 1024 + 1), 400, "too large"), ("noext", b"hi", 400, "Allowed files"),
])
def test_upload_endpoint_refuses_bad_files(client, team, name, data, code, msg):
    r = _upload(client, team, name, data)
    assert r.status_code == code and msg in r.get_json()["error"]


def test_members_still_cannot_upload(client, team):
    assert _upload(client, team, "a.txt", b"hi", who="member").status_code == 403


def test_overlong_notes_are_refused_before_the_ai_is_called(client, team):
    long = "a" * (Config.MAX_NOTES_CHARS + 1)
    assert client.post("/meetings/process", headers=team.h("manager"), json={"title": "T", "notes": long}).status_code == 400
    mid = _meeting(client, team)
    r = client.post(f"/meetings/{mid}/notes", headers=team.h("manager"), json={"notes": long})
    assert r.status_code == 400 and "too long" in r.get_json()["error"]
    assert meetings_collection.find_one({"title": "Plan"})["status"] == "scheduled"
