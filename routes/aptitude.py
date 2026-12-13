import json
from flask import Blueprint, request, jsonify, g, current_app

from extensions import limiter
from models import db, Interview, AptitudeQuestion, utcnow
from routes.auth import login_required
from services.evaluation_service import update_skill
from services.llm_service import generate_aptitude_questions

aptitude_bp = Blueprint("aptitude", __name__)

VALID_TOPICS = {"Quantitative", "Logical Reasoning", "Verbal", "Mixed"}
VALID_DIFFICULTIES = {"Easy", "Medium", "Hard"}
VALID_COUNTS = {5, 10, 15}
VALID_MINUTES = {5, 10, 15}
VALID_OPTIONS = {"A", "B", "C", "D"}


def _question_public_dict(q):
    return {
        "id": q.id,
        "order_no": q.order_no,
        "question": q.question_text,
        "options": {"A": q.option_a, "B": q.option_b, "C": q.option_c, "D": q.option_d},
        "skill": q.skill,
    }


def _question_review_dict(q):
    d = _question_public_dict(q)
    d.update({
        "selected_option": q.selected_option,
        "correct_option": q.correct_option,
        "is_correct": bool(q.is_correct),
        "explanation": q.explanation or "",
    })
    return d


def _review_payload(interview):
    questions = list(interview.aptitude_questions)
    total = len(questions)
    correct = sum(1 for q in questions if q.is_correct)
    pct = round(100.0 * correct / max(total, 1), 1)
    cfg = json.loads(interview.config_json or "{}")
    return {
        "interview_id": interview.id,
        "interview_type": "aptitude",
        "topic": cfg.get("topic") or interview.role,
        "difficulty": interview.level,
        "time_limit_seconds": interview.time_limit_seconds,
        "overall_score": interview.overall_score,
        "correct_count": correct,
        "total_count": total,
        "percentage": pct,
        "results": [_question_review_dict(q) for q in questions],
    }


@aptitude_bp.post("/start")
@login_required
@limiter.limit("20 per hour")
def start():
    data = request.get_json(silent=True) or {}
    topic = (data.get("topic") or "").strip()
    difficulty = (data.get("difficulty") or "").strip()
    try:
        count = int(data.get("count", 5))
    except (TypeError, ValueError):
        count = 0
    try:
        minutes = int(data.get("time_limit_minutes", 10))
    except (TypeError, ValueError):
        minutes = 0

    if topic not in VALID_TOPICS:
        return jsonify(error="Choose a valid topic: Quantitative, Logical Reasoning, Verbal, or Mixed"), 400
    if difficulty not in VALID_DIFFICULTIES:
        return jsonify(error="Choose a valid difficulty: Easy, Medium, or Hard"), 400
    if count not in VALID_COUNTS:
        return jsonify(error="Question count must be 5, 10, or 15"), 400
    if minutes not in VALID_MINUTES:
        return jsonify(error="Time limit must be 5, 10, or 15 minutes"), 400

    try:
        generated = generate_aptitude_questions(topic, difficulty, count)
    except Exception:
        current_app.logger.exception("Aptitude generation failed")
        return jsonify(error="AI service failed to generate aptitude questions. Please try again."), 502

    now = utcnow()
    time_limit_seconds = minutes * 60
    interview = Interview(
        user_id=g.user.id,
        role=f"Aptitude ({topic})",
        level=difficulty,
        interview_type="aptitude",
        time_limit_seconds=time_limit_seconds,
        started_at=now,
        config_json=json.dumps({"topic": topic, "difficulty": difficulty, "count": len(generated)}),
        status="in_progress",
    )
    db.session.add(interview)
    db.session.flush()

    rows = []
    for idx, item in enumerate(generated, start=1):
        opts = item["options"]
        row = AptitudeQuestion(
            interview_id=interview.id,
            order_no=idx,
            question_text=item["question"],
            option_a=opts["A"],
            option_b=opts["B"],
            option_c=opts["C"],
            option_d=opts["D"],
            correct_option=item["correct_option"],
            explanation=item["explanation"],
            skill=item["skill"],
        )
        db.session.add(row)
        rows.append(row)
    db.session.commit()

    return jsonify(
        interview_id=interview.id,
        interview_type="aptitude",
        topic=topic,
        difficulty=difficulty,
        time_limit_seconds=time_limit_seconds,
        started_at=now.isoformat(),
        questions=[_question_public_dict(q) for q in rows],
    ), 201


@aptitude_bp.post("/submit")
@login_required
@limiter.limit("20 per hour")
def submit():
    data = request.get_json(silent=True) or {}
    interview = Interview.query.filter_by(id=data.get("interview_id"), user_id=g.user.id).first()
    if not interview or interview.interview_type != "aptitude":
        return jsonify(error="Aptitude round not found"), 404
    if interview.status == "completed":
        return jsonify(error="This aptitude round was already submitted"), 400

    started = interview.started_at or interview.created_at or utcnow()
    elapsed = (utcnow() - started).total_seconds()
    limit = interview.time_limit_seconds or 900
    if elapsed > limit + 15:
        return jsonify(error="Time limit exceeded for this aptitude round"), 400

    # Parse answers safely from list or dict
    raw_answers = data.get("answers", [])
    answers_map = {}
    if isinstance(raw_answers, list):
        for item in raw_answers:
            if not isinstance(item, dict):
                continue
            try:
                qid = int(item.get("question_id"))
            except (TypeError, ValueError):
                continue
            opt = str(item.get("selected_option") or "").strip().upper()
            answers_map[qid] = opt if opt in VALID_OPTIONS else None
    elif isinstance(raw_answers, dict):
        for k, v in raw_answers.items():
            try:
                qid = int(k)
            except (TypeError, ValueError):
                continue
            opt = str(v or "").strip().upper()
            answers_map[qid] = opt if opt in VALID_OPTIONS else None

    questions = list(interview.aptitude_questions)
    correct_count = 0
    for q in questions:
        chosen = answers_map.get(q.id)
        if chosen not in VALID_OPTIONS:
            chosen = None
        q.selected_option = chosen
        q.is_correct = (chosen == q.correct_option)
        if q.is_correct:
            correct_count += 1
        update_skill(g.user.id, "Aptitude: " + (q.skill or "General")[:80], 10.0 if q.is_correct else 0.0)

    total = len(questions)
    overall_score = round(10.0 * correct_count / max(total, 1), 1)
    interview.overall_score = overall_score
    interview.status = "completed"
    interview.completed_at = utcnow()
    db.session.commit()

    payload = _review_payload(interview)
    payload["time_taken_seconds"] = min(int(round(max(elapsed, 0))), limit)
    return jsonify(payload)


@aptitude_bp.get("/<int:interview_id>")
@login_required
def detail(interview_id):
    interview = Interview.query.filter_by(id=interview_id, user_id=g.user.id).first()
    if not interview or interview.interview_type != "aptitude":
        return jsonify(error="Aptitude round not found"), 404
    if interview.status != "completed":
        return jsonify(error="This aptitude round has not been submitted yet"), 400
    return jsonify(_review_payload(interview))
