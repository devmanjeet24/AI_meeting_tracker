"""Wrong-shaped AI output, history, CSV formulas and non-English search must not break the app."""
from datetime import date

from services import ai_service
from services.ai_service import normalize_analysis, clean_history
from services.retrieval import terms
from routes.action_routes import _csv_safe
from utils.dates import is_overdue


def test_normalize_survives_every_wrong_shape():
    out = normalize_analysis({
        "summary": {"a": "x", "b": ["y", 3]}, "decisions": "one decision", "risks": None, "topics": 5,
        "action_items": [{"task": "Do it", "owner": ["Asha", "Ravi"], "priority": "high", "deadline": None},
                         {"task": {"t": "nested"}, "owner": 7}, "junk", {"owner": "no task"}, {"task": ""}],
    })
    assert out["summary"] == "x, y, 3"
    assert out["decisions"] == ["one decision"] and out["risks"] == [] and out["topics"] == ["5"]
    assert out["action_items"][0] == {"task": "Do it", "owner": "Asha, Ravi", "priority": "High", "deadline": ""}
    assert out["action_items"][1]["task"] == "nested" and out["action_items"][1]["owner"] == "7"
    assert len(out["action_items"]) == 2


def test_normalize_accepts_a_single_action_dict_and_rejects_non_objects():
    assert normalize_analysis({"action_items": {"task": "solo"}})["action_items"][0]["task"] == "solo"
    assert normalize_analysis(["not", "a", "dict"]) is None
    assert normalize_analysis({"action_items": "a string"})["action_items"] == []


def test_clean_history_drops_bad_turns():
    assert clean_history("hi") == [] and clean_history(None) == [] and clean_history([1, 2]) == []
    h = clean_history([{"role": "system", "content": "x"}, {"role": "assistant", "content": 5}, "z",
                       {"role": "assistant", "content": "ok"}])
    assert h == [{"role": "user", "content": "x"}, {"role": "assistant", "content": "ok"}]
    assert len(clean_history([{"role": "user", "content": str(i)} for i in range(20)])) == 6


def _real_ai(monkeypatch, reply):
    from routes import meeting_routes
    monkeypatch.setattr(ai_service, "_chat", lambda *a, **k: reply)
    monkeypatch.setattr(meeting_routes, "process_meeting_notes", ai_service.process_meeting_notes)
    monkeypatch.setattr(meeting_routes, "ask_about_meeting", ai_service.ask_about_meeting)


def test_ai_with_wrong_shapes_is_saved_without_a_500(client, team, monkeypatch):
    _real_ai(monkeypatch, '{"summary":{"k":"v"},"decisions":"d","action_items":[{"task":"T","owner":["x"],"priority":9}]}')
    r = client.post("/meetings/process", json={"title": "Weird", "notes": "hello"}, headers=team.h("manager"))
    assert r.status_code == 200, r.get_json()
    mid = r.get_json()["meeting_id"]
    assert client.get(f"/meetings/{mid}/export", headers=team.h("manager")).status_code == 200


def test_ask_with_bad_history_is_not_a_500(client, team, monkeypatch):
    _real_ai(monkeypatch, '{"summary":"s","action_items":[]}')
    r = client.post("/meetings/process", json={"title": "M", "notes": "some notes"}, headers=team.h("manager"))
    mid = r.get_json()["meeting_id"]
    for bad in ("text", [1, 2], {"a": 1}):
        r = client.post(f"/meetings/{mid}/ask", json={"question": "what?", "history": bad}, headers=team.h("manager"))
        assert r.status_code == 200, (bad, r.get_json())


def test_csv_formulas_are_neutralised():
    for v in ("=1+1", "+cmd", "-2", "@SUM(A1)"):
        assert _csv_safe(v).startswith("'")
    assert _csv_safe("normal") == "normal" and _csv_safe(None) is None


def test_hindi_questions_produce_search_terms():
    assert terms("बजट के बारे में क्या तय हुआ") != []
    assert "budget" in terms("What is the budget?")


def test_is_overdue_uses_the_given_today():
    a = {"deadline": "2026-12-03", "status": "Pending"}
    assert not is_overdue(a, date(2026, 12, 1)) and is_overdue(a, date(2026, 12, 4))
