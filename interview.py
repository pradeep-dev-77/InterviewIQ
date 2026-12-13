from flask import Blueprint, request, jsonify, g, current_app
from sqlalchemy import func

from extensions import limiter
from models import db, Interview, Question, Resume, UserSkill
from routes.auth import login_required
from services.llm_service import generate_questions
from services.evaluation_service import evaluate_interview, answer_to_dict
import json

interview_bp = Blueprint("interview", __name__)

VALID_LEVELS = {"Beginner", "Intermediate", "Advanced"}
VALID_TYPES = {"Technical", "HR", "Mixed", "Resume"}


def _payload(interview, results):
    return {
        "interview_id": interview.id,
        "role": interview.role,
        "level": interview.level,
        "interview_type": interview.interview_type,
        "overall_score": interview.overall_score,
        "results": results,
    }


def _weak_skills(user_id, limit=3):
    skills = UserSkill.query.filter(UserSkill.user_id == user_id, UserSkill.attempts > 0).all()
    skills = [s for s in skills if not s.skill_name.startswith(("Coding:", "Aptitude:", "Communication:"))]
    skills.sort(key=lambda s: s.total_score / s.attempts)
    return [s.skill_name for s in skills[:limit]]


def _recent_questions(user_id, role, limit=20):
    rows = (db.session.query(Question.question_text)
            .join(Interview, Question.interview_id == Interview.id)
            .filter(Interview.user_id == user_id, func.lower(Interview.role) == role.lower())
            .order_by(Question.id.desc()).limit(limit).all())
    return [r[0] for r in rows]


@interview_bp.post("/start")
@login_required
@limiter.limit("20 per hour")
def start():
    data = request.get_json(silent=True) or {}
    role = (data.get("role") or "").strip()[:100]
    level, itype = data.get("level"), data.get("type")
    try:
        n = min(max(int(data.get("n", 5)), 1), 10)
    except (TypeError, ValueError):
        n = 5

    if not role or level not in VALID_LEVELS or itype not in VALID_TYPES:
        return jsonify(error="Please choose a valid role, level and interview type"), 400

    resume_profile = None
    if itype == "Resume":
        resume = Resume.query.filter_by(id=data.get("resume_id"), user_id=g.user.id).first()
        if not resume:
            return jsonify(error="Please upload and select a resume first"), 400
        resume_profile = json.loads(resume.profile_json or "{}")

    focus = _weak_skills(g.user.id) if data.get("focus_weak") else None
    avoid = _recent_questions(g.user.id, role)

    try:
        generated = generate_questions(role, level, itype, n, avoid=avoid, focus=focus,
                                       resume_profile=resume_profile)
    except Exception:
        current_app.logger.exception("Question generation failed")
        return jsonify(error="AI service failed. Please try again."), 502

    interview = Interview(user_id=g.user.id, role=role, level=level, interview_type=itype)
    db.session.add(interview)
    db.session.flush()  # get interview.id before commit

    for i, item in enumerate(generated, start=1):
        db.session.add(Question(interview_id=interview.id, order_no=i,
                                question_text=item["question"], topic=item["topic"]))
    db.session.commit()

    return jsonify(
        interview_id=interview.id,
        questions=[{"id": q.id, "question": q.question_text, "topic": q.topic}
                   for q in interview.questions],
    ), 201


@interview_bp.post("/submit")
@login_required
@limiter.limit("20 per hour")
def submit():
    data = request.get_json(silent=True) or {}
    interview = Interview.query.filter_by(id=data.get("interview_id"), user_id=g.user.id).first()
    if not interview:
        return jsonify(error="Interview not found"), 404
    if interview.status == "completed":
        return jsonify(error="This interview was already submitted"), 400

    answers_by_qid, meta_by_qid = {}, {}
    for item in data.get("answers", []):
        try:
            qid = int(item["question_id"])
        except (KeyError, TypeError, ValueError):
            continue
        answers_by_qid[qid] = item.get("answer_text", "")
        meta_by_qid[qid] = {"speech_seconds": item.get("speech_seconds"), "pauses": item.get("pauses")}

    try:
        results = evaluate_interview(interview, answers_by_qid, meta_by_qid)
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Evaluation failed")
        return jsonify(error="AI evaluation failed. Your answers are kept, please submit again."), 502

    return jsonify(_payload(interview, results))


@interview_bp.get("/history")
@login_required
def history():
    rows = (Interview.query.filter_by(user_id=g.user.id)
            .order_by(Interview.created_at.desc()).all())
    return jsonify(history=[{
        "id": i.id, "role": i.role, "level": i.level, "interview_type": i.interview_type,
        "status": i.status, "overall_score": i.overall_score,
        "created_at": i.created_at.isoformat(),
    } for i in rows])


@interview_bp.get("/<int:interview_id>")
@login_required
def detail(interview_id):
    interview = Interview.query.filter_by(id=interview_id, user_id=g.user.id).first()
    if not interview:
        return jsonify(error="Interview not found"), 404
    if interview.status != "completed":
        return jsonify(error="This interview has not been submitted yet"), 400
    results = [answer_to_dict(q, q.answer) for q in interview.questions]
    return jsonify(_payload(interview, results))
