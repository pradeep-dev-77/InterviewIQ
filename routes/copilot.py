from flask import Blueprint, request, jsonify, g, current_app

from extensions import limiter
from models import Interview
from routes.auth import login_required
from services.llm_service import copilot_chat

copilot_bp = Blueprint("copilot", __name__)

MAX_MESSAGE_CHARS = 1500


@copilot_bp.post("/chat")
@login_required
@limiter.limit("60 per hour")
def chat():
    data = request.get_json(silent=True) or {}
    raw_msg = data.get("message")
    if not isinstance(raw_msg, str) or not raw_msg.strip():
        return jsonify(error="Please enter a message"), 400
    message = raw_msg.strip()
    if len(message) > MAX_MESSAGE_CHARS:
        return jsonify(error=f"Message must be {MAX_MESSAGE_CHARS} characters or fewer"), 400

    interview_id = data.get("interview_id")
    interview = None
    if interview_id is not None and interview_id != "":
        try:
            iid = int(interview_id)
        except (TypeError, ValueError):
            return jsonify(error="Invalid interview_id"), 400
        interview = Interview.query.filter_by(id=iid, user_id=g.user.id).first()
        if not interview:
            return jsonify(error="Interview not found"), 404

    page_ctx = data.get("page_context")
    if isinstance(page_ctx, dict):
        page_ctx_str = str(page_ctx.get("page") or "app")
        ctx_extra = page_ctx
    else:
        page_ctx_str = str(page_ctx or "app")
        ctx_extra = {}

    interview_type = (
        (interview.interview_type if interview else None)
        or data.get("interview_type")
        or ctx_extra.get("interview_type")
        or ""
    )
    role = (
        (interview.role if interview else None)
        or data.get("role")
        or ctx_extra.get("role")
        or ""
    )
    coding_language = (
        (interview.language if interview else None)
        or data.get("coding_language")
        or ctx_extra.get("coding_language")
        or ""
    )

    active_coding = bool(
        (interview and interview.interview_type == "coding" and interview.status != "completed")
        or (not interview and str(interview_type).lower() == "coding" and bool(data.get("active_round")))
    )
    active_aptitude = bool(
        interview and interview.interview_type == "aptitude" and interview.status != "completed"
    )

    # Strictly limited context sent to LLM (never hidden_tests or reference_solution)
    limited_context = {
        "page_context": page_ctx_str,
        "interview_type": interview_type,
        "role": role,
        "current_question": data.get("current_question") or ctx_extra.get("current_question") or "",
        "user_answer": data.get("user_answer") or ctx_extra.get("user_answer") or "",
        "coding_language": coding_language,
        "code": data.get("code") or ctx_extra.get("code") or "",
    }

    try:
        reply = copilot_chat(
            message,
            context=limited_context,
            active_coding=active_coding,
            active_aptitude=active_aptitude,
        )
    except Exception:
        current_app.logger.exception("Copilot chat failed")
        return jsonify(error="Copilot is temporarily unavailable. Please try again."), 502

    return jsonify(reply=reply, hint_only=active_coding or active_aptitude)
