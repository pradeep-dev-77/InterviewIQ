import json
from flask import Blueprint, request, jsonify, g, current_app

from extensions import limiter
from models import db, Interview, CommunicationSection, utcnow
from routes.auth import login_required
from services.communication_service import analyze_text
from services.evaluation_service import update_skill
from services.llm_service import (
    generate_communication_prompts,
    evaluate_communication_section,
    COMM_CATEGORIES,
)

communication_bp = Blueprint("communication", __name__)

SECTION_DEFS = [
    ("A", "Self-Introduction", 60),
    ("B", "Situational / HR Question", 90),
    ("C", "Opinion Topic", 90),
    ("D", "AI Speaking Topic", 45),
]
VALID_SECTION_KEYS = {"A", "B", "C", "D"}
MAX_TRANSCRIPT_CHARS = 10000


def _section_dict(s, include_results=False):
    d = {
        "id": s.id,
        "section_key": s.section_key,
        "section_title": s.section_title,
        "prompt": s.prompt,
        "time_limit_seconds": s.time_limit_seconds,
        "submitted": s.submitted_at is not None,
    }
    if include_results or s.submitted_at is not None:
        d.update({
            "transcript": s.transcript or "",
            "duration_seconds": s.duration_seconds,
            "score": s.score,
            "clarity": s.clarity,
            "relevance": s.relevance,
            "structure": s.structure,
            "confidence": s.confidence,
            "vocabulary": s.vocabulary,
            "coherence": s.coherence,
            "feedback": s.feedback or "",
            "metrics": json.loads(s.metrics_json or "{}") if s.metrics_json else None,
        })
    return d


def _round_payload(interview):
    sections = sorted(interview.communication_sections, key=lambda x: x.section_key)
    return {
        "interview_id": interview.id,
        "interview_type": "communication",
        "role": interview.role,
        "level": interview.level,
        "status": interview.status,
        "overall_score": interview.overall_score,
        "sections": [_section_dict(s, include_results=True) for s in sections],
    }


def _finalize_if_ready(interview, force=False):
    sections = list(interview.communication_sections)
    if not force and any(s.submitted_at is None for s in sections):
        return False
    now = utcnow()
    total = 0.0
    for s in sections:
        if s.submitted_at is None:
            s.transcript = s.transcript or ""
            s.duration_seconds = s.duration_seconds or 0.0
            s.submitted_at = now
            for c in COMM_CATEGORIES:
                setattr(s, c, 0.0)
            s.score = 0.0
            s.feedback = "No response was submitted for this section."
            s.metrics_json = json.dumps({"word_count": 0, "filler_count": 0, "tips": []})
        total += float(s.score or 0.0)
    interview.overall_score = round(total / max(len(sections), 1), 1)
    interview.status = "completed"
    interview.completed_at = now
    update_skill(interview.user_id, "Communication: Overall", interview.overall_score)
    return True


@communication_bp.post("/start")
@login_required
@limiter.limit("20 per hour")
def start():
    data = request.get_json(silent=True) or {}
    role = (data.get("role") or "General Candidate").strip()[:100] or "General Candidate"
    level = (data.get("level") or "Intermediate").strip()[:20] or "Intermediate"

    try:
        prompts = generate_communication_prompts(role, level)
    except Exception:
        current_app.logger.exception("Communication prompt generation failed")
        return jsonify(error="AI service failed to generate communication topics. Please try again."), 502

    now = utcnow()
    total_limit = sum(t for _, _, t in SECTION_DEFS)
    interview = Interview(
        user_id=g.user.id,
        role=role,
        level=level,
        interview_type="communication",
        time_limit_seconds=total_limit,
        started_at=now,
        status="in_progress",
    )
    db.session.add(interview)
    db.session.flush()

    sections = []
    for key, title, limit_sec in SECTION_DEFS:
        sec = CommunicationSection(
            interview_id=interview.id,
            section_key=key,
            section_title=title,
            prompt=prompts[key],
            time_limit_seconds=limit_sec,
        )
        db.session.add(sec)
        sections.append(sec)
    db.session.commit()

    return jsonify(
        interview_id=interview.id,
        interview_type="communication",
        role=interview.role,
        level=interview.level,
        sections=[_section_dict(s) for s in sections],
    ), 201


@communication_bp.post("/<int:interview_id>/section/<string:section_key>/start")
@login_required
def start_section(interview_id, section_key):
    key = (section_key or "").strip().upper()
    if key not in VALID_SECTION_KEYS:
        return jsonify(error="Invalid section key"), 400
    interview = Interview.query.filter_by(id=interview_id, user_id=g.user.id).first()
    if not interview or interview.interview_type != "communication":
        return jsonify(error="Communication round not found"), 404
    if interview.status == "completed":
        return jsonify(error="This communication round is already completed"), 400

    section = CommunicationSection.query.filter_by(interview_id=interview.id, section_key=key).first()
    if not section:
        return jsonify(error="Section not found"), 404
    if section.submitted_at is not None:
        return jsonify(error=f"Section {key} was already submitted"), 400

    now = utcnow()
    section.started_at = now
    db.session.commit()
    return jsonify(
        section_key=key,
        started_at=now.isoformat(),
        time_limit_seconds=section.time_limit_seconds,
    )


@communication_bp.post("/<int:interview_id>/section/<string:section_key>/submit")
@login_required
@limiter.limit("60 per hour")
def submit_section(interview_id, section_key):
    key = (section_key or "").strip().upper()
    if key not in VALID_SECTION_KEYS:
        return jsonify(error="Invalid section key"), 400

    interview = Interview.query.filter_by(id=interview_id, user_id=g.user.id).first()
    if not interview or interview.interview_type != "communication":
        return jsonify(error="Communication round not found"), 404
    if interview.status == "completed":
        return jsonify(error="This communication round is already completed"), 400

    section = CommunicationSection.query.filter_by(interview_id=interview.id, section_key=key).first()
    if not section:
        return jsonify(error="Section not found"), 404
    if section.submitted_at is not None:
        return jsonify(error=f"Section {key} was already submitted"), 400

    data = request.get_json(silent=True) or {}
    transcript = str(data.get("transcript") or "")[:MAX_TRANSCRIPT_CHARS].strip()

    # Validate duration & enforce backend timer (strictly required for Section D's 45s limit)
    client_dur = data.get("duration_seconds")
    if client_dur is not None:
        try:
            client_dur = float(client_dur)
        except (TypeError, ValueError):
            return jsonify(error="Invalid duration_seconds"), 400
        if client_dur < 0 or client_dur > section.time_limit_seconds + 2:
            return jsonify(
                error=f"Section {key} exceeded the {section.time_limit_seconds}-second time limit"
            ), 400

    limit = float(section.time_limit_seconds)
    grace = 10.0 if key == "D" else 15.0

    if key == "D" and section.started_at is None:
        return jsonify(error="Start Section D timer before submitting"), 400

    if section.started_at is not None:
        server_elapsed = (utcnow() - section.started_at).total_seconds()
        if server_elapsed > limit + grace:
            return jsonify(
                error=f"Section {key} exceeded the {section.time_limit_seconds}-second time limit"
            ), 400
        if client_dur is not None and client_dur <= server_elapsed + 2.0:
            duration = round(min(client_dur, limit), 1)
        else:
            duration = round(min(max(server_elapsed, 0.0), limit), 1)
    else:
        duration = round(min(client_dur, limit), 1) if client_dur is not None else limit

    stats = analyze_text(transcript, speech_seconds=duration if duration >= 5 else None)
    if len(transcript) < 5:
        ev = {c: 0.0 for c in COMM_CATEGORIES}
        ev["feedback"] = "No response was recorded for this section."
        ev["tips"] = ["Try speaking or entering a structured response within the time limit."]
    else:
        try:
            ev = evaluate_communication_section(
                section.section_key, section.section_title, section.prompt,
                transcript, section.time_limit_seconds, duration,
            )
        except Exception:
            current_app.logger.exception("Communication evaluation failed")
            return jsonify(error="AI evaluation failed. Please try submitting this section again."), 502

    score = round(sum(ev[c] for c in COMM_CATEGORIES) / len(COMM_CATEGORIES), 1)
    section.transcript = transcript
    section.duration_seconds = duration
    section.submitted_at = utcnow()
    for c in COMM_CATEGORIES:
        setattr(section, c, ev[c])
    section.score = score
    section.feedback = ev["feedback"]
    section.metrics_json = json.dumps({
        "word_count": stats["word_count"],
        "filler_count": stats["filler_count"],
        "fillers": stats["fillers"],
        "wpm": stats["wpm"],
        "pace": stats["pace"],
        "tips": ev["tips"],
    })

    completed = _finalize_if_ready(interview, force=False)
    db.session.commit()

    return jsonify(
        section=_section_dict(section, include_results=True),
        completed=completed,
        overall_score=interview.overall_score,
    )


@communication_bp.post("/<int:interview_id>/complete")
@login_required
def complete(interview_id):
    interview = Interview.query.filter_by(id=interview_id, user_id=g.user.id).first()
    if not interview or interview.interview_type != "communication":
        return jsonify(error="Communication round not found"), 404
    if interview.status != "completed":
        _finalize_if_ready(interview, force=True)
        db.session.commit()
    return jsonify(_round_payload(interview))


@communication_bp.get("/<int:interview_id>")
@login_required
def detail(interview_id):
    interview = Interview.query.filter_by(id=interview_id, user_id=g.user.id).first()
    if not interview or interview.interview_type != "communication":
        return jsonify(error="Communication round not found"), 404
    return jsonify(_round_payload(interview))
