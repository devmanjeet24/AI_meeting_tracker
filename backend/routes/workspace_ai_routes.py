from flask import Blueprint, jsonify, request, g
from utils.payload import json_body, text
from database.db import meetings_collection
from middleware.auth_middleware import require_perm
from services.ai_service import ask_across_meetings
from services.retrieval import retrieve, snippet
from utils.access import meeting_scope
from utils.ratelimit import rate_limit

ai_bp = Blueprint("workspace_ai", __name__)

FINISHED = {"status": {"$nin": ["scheduled", "cancelled"]}}


@ai_bp.route("/ask", methods=["POST"])
@require_perm("ai.ask")
@rate_limit("ai", 20, per_user=True)
def ask_workspace():
    """Ask a question across every meeting THIS USER may see. The visibility filter runs
    BEFORE retrieval, so nothing from other meetings can reach the model."""
    data = json_body()
    question = text(data, "question")
    if not question:
        return {"error": "question is required"}, 400
    if len(question) > 500:
        return {"error": "Question is too long (max 500 characters)"}, 400

    visible = list(meetings_collection.find({"$and": [meeting_scope(), FINISHED]}).sort("_id", -1).limit(300))
    top, ts = retrieve(visible, question, limit=6)

    if not top:
        return {"answer": "I could not find anything about that in the meetings you have access to.", "sources": []}

    contexts = [{
        "title": m.get("title") or "Untitled meeting",
        "date": (m.get("scheduled_at") or m.get("created_at") or "")[:10],
        "summary": m.get("summary") or "n/a",
        "decisions": "; ".join(m.get("decisions") or []) or "n/a",
        "risks": "; ".join(m.get("risks") or []) or "n/a",
        "excerpt": snippet(m.get("notes"), ts) or "n/a",
    } for m in top]

    answer = ask_across_meetings(question, contexts, data.get("history"))
    if answer is None:
        return {"error": "AI request failed, please try again"}, 502

    return jsonify({
        "answer": answer,
        "sources": [{"id": str(m["_id"]), "title": m.get("title") or "Untitled meeting", "date": c["date"]} for m, c in zip(top, contexts)],
    })
