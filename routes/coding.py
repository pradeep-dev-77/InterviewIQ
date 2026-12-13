import json

from flask import Blueprint, request, jsonify, g, current_app

from extensions import limiter
from models import db, Interview, CodingProblem, CodingSubmission
from routes.auth import login_required
from services.code_runner import run_tests
from services.coding_service import (
    create_problem,
    problem_payload,
    submit_solution,
    create_coding_round,
    run_coding_round_samples,
    submit_coding_round,
    VALID_LANGUAGES,
    MAX_CODE_CHARS,
)

coding_bp = Blueprint("coding", __name__)
VALID_LEVELS = {"Beginner", "Intermediate", "Advanced", "Easy", "Medium", "Hard"}
VALID_MINUTES = {15, 30, 45}


def _get_problem(problem_id):
    return CodingProblem.query.filter_by(id=problem_id, user_id=g.user.id).first()


@coding_bp.post("/start")
@login_required
@limiter.limit("20 per hour")
def start():
    data = request.get_json(silent=True) or {}
    language = (data.get("language") or "").strip()
    difficulty = (data.get("difficulty") or data.get("level") or "").strip()
    role = (data.get("role") or (f"{language} Developer" if language else "Python Developer")).strip()[:100]
    topic = (data.get("topic") or "").strip()[:60] or None

    recent = (CodingProblem.query.filter_by(user_id=g.user.id)
              .order_by(CodingProblem.id.desc()).limit(10).all())

    # New multi-language timed Coding Round when language or time_limit_minutes is specified
    if language or "time_limit_minutes" in data or difficulty in ("Easy", "Medium", "Hard"):
        lang = language or "Python"
        if lang not in VALID_LANGUAGES:
            return jsonify(error="Language must be Python, Java, C++, or JavaScript"), 400
        if difficulty not in VALID_LEVELS:
            return jsonify(error="Choose a valid difficulty: Easy, Medium, or Hard"), 400
        try:
            minutes = int(data.get("time_limit_minutes", 30))
        except (TypeError, ValueError):
            minutes = 0
        if minutes not in VALID_MINUTES:
            return jsonify(error="Time limit must be 15, 30, or 45 minutes"), 400
        try:
            problem = create_coding_round(
                g.user.id, lang, difficulty, minutes, role=role, topic=topic,
                avoid_titles=[p.title for p in recent],
            )
        except Exception:
            current_app.logger.exception("Coding round problem generation failed")
            return jsonify(error="Could not create a coding problem. Please try again."), 502
        return jsonify(problem_payload(problem)), 201

    # Legacy Python coding mode (kept 100% compatible)
    if difficulty not in {"Beginner", "Intermediate", "Advanced"}:
        return jsonify(error="Please choose a valid level"), 400

    try:
        problem = create_problem(g.user.id, role, difficulty, topic, [p.title for p in recent])
    except Exception:
        current_app.logger.exception("Coding problem generation failed")
        return jsonify(error="Could not create a problem. Please try again."), 502
    return jsonify(problem_payload(problem)), 201


@coding_bp.post("/run")
@login_required
@limiter.limit("60 per hour")
def run():
    """Run sample tests only (nothing saved) so the user can iterate quickly."""
    data = request.get_json(silent=True) or {}
    problem = _get_problem(data.get("problem_id"))
    code = data.get("code") or ""
    if not problem:
        return jsonify(error="Problem not found"), 404
    if len(code) > MAX_CODE_CHARS:
        return jsonify(error="Code is too long"), 400
    if problem.sample_tests_json is not None:
        return jsonify(run_coding_round_samples(problem, code))
    return jsonify(run_tests(code, problem.function_name, json.loads(problem.tests_json)))


@coding_bp.post("/submit")
@login_required
@limiter.limit("15 per hour")
def submit():
    data = request.get_json(silent=True) or {}
    problem = _get_problem(data.get("problem_id"))
    code = data.get("code") or ""
    if not problem:
        return jsonify(error="Problem not found"), 404
    if len(code.strip()) < 5:
        return jsonify(error="Write some code first"), 400
    if len(code) > MAX_CODE_CHARS:
        return jsonify(error="Code is too long"), 400
    if problem.sample_tests_json is not None:
        try:
            return jsonify(submit_coding_round(g.user.id, problem, code))
        except ValueError as e:
            return jsonify(error=str(e)), 400
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Coding round review failed")
            return jsonify(error="AI review failed. Please submit again."), 502
    try:
        return jsonify(submit_solution(g.user.id, problem, code))
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Coding review failed")
        return jsonify(error="AI review failed. Please submit again."), 502


@coding_bp.get("/interview/<int:interview_id>")
@login_required
def round_detail(interview_id):
    interview = Interview.query.filter_by(id=interview_id, user_id=g.user.id).first()
    if not interview or interview.interview_type != "coding":
        return jsonify(error="Coding round not found"), 404
    problem = CodingProblem.query.filter_by(interview_id=interview.id, user_id=g.user.id).first()
    if not problem:
        return jsonify(error="Coding problem not found"), 404
    sub = (CodingSubmission.query.filter_by(problem_id=problem.id, user_id=g.user.id)
           .order_by(CodingSubmission.id.desc()).first())
    res = json.loads(sub.result_json or "{}") if sub else {}
    return jsonify(
        interview_id=interview.id,
        problem=problem_payload(problem),
        submission={
            "id": sub.id,
            "language": sub.language,
            "code": sub.code,
            "score": sub.score,
            "tests_passed": sub.tests_passed,
            "tests_total": sub.tests_total,
            "time_taken_seconds": sub.time_taken_seconds,
            "run": res.get("run"),
            "review": res.get("review"),
            "reference_solution": problem.reference_solution or "",
        } if sub else None,
    )


@coding_bp.get("/history")
@login_required
def history():
    rows = (CodingSubmission.query.filter_by(user_id=g.user.id)
            .order_by(CodingSubmission.created_at.desc()).limit(50).all())
    return jsonify(history=[{
        "id": s.id,
        "interview_id": s.interview_id,
        "language": s.language or "Python",
        "title": s.problem.title,
        "level": s.problem.level,
        "topic": s.problem.topic,
        "score": s.score,
        "tests_passed": s.tests_passed,
        "tests_total": s.tests_total,
        "time_taken_seconds": s.time_taken_seconds,
        "created_at": s.created_at.isoformat(),
    } for s in rows])
