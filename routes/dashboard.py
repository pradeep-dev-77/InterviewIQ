import json

from flask import Blueprint, jsonify, g, current_app
from sqlalchemy import func

from extensions import limiter
from models import (db, Interview, Question, Answer, AnswerAnalysis, UserSkill, CodingSubmission)
from routes.auth import login_required
from services.communication_service import pace_label
from services.llm_service import recommend_study_plan

dashboard_bp = Blueprint("dashboard", __name__)


def _r(value):
    return round(value or 0, 1)


def _category_averages(uid):
    cat = (db.session.query(
                func.avg(Answer.correctness), func.avg(Answer.relevance),
                func.avg(Answer.completeness), func.avg(Answer.explanation))
           .join(Question, Answer.question_id == Question.id)
           .join(Interview, Question.interview_id == Interview.id)
           .filter(Interview.user_id == uid).one())
    return {"correctness": _r(cat[0]), "relevance": _r(cat[1]),
            "completeness": _r(cat[2]), "explanation": _r(cat[3])}


def _skills(uid, limit=12):
    rows = (UserSkill.query.filter(UserSkill.user_id == uid, UserSkill.attempts > 0)
            .order_by(UserSkill.attempts.desc()).limit(limit).all())
    return [{"skill": s.skill_name, "average": _r(s.total_score / s.attempts), "attempts": s.attempts}
            for s in rows]


def _communication(uid):
    """Averages over the user's latest 200 answers."""
    rows = (db.session.query(AnswerAnalysis.word_count, AnswerAnalysis.filler_count,
                             AnswerAnalysis.wpm, AnswerAnalysis.data)
            .join(Answer, AnswerAnalysis.answer_id == Answer.id)
            .join(Question, Answer.question_id == Question.id)
            .join(Interview, Question.interview_id == Interview.id)
            .filter(Interview.user_id == uid)
            .order_by(AnswerAnalysis.id.desc()).limit(200).all())
    if not rows:
        return None

    words = sum(r[0] for r in rows)
    fillers = sum(r[1] for r in rows)
    wpms = [r[2] for r in rows if r[2]]
    star_scores, tones = [], {}
    for _, _, _, data in rows:
        extra = json.loads(data or "{}")
        star = extra.get("star")
        if isinstance(star, dict):
            star_scores.append(sum(1 for v in star.values() if v) / 4.0)
        tone = extra.get("tone")
        if tone:
            tones[tone] = tones.get(tone, 0) + 1

    avg_wpm = round(sum(wpms) / len(wpms)) if wpms else None
    return {
        "answers_analysed": len(rows),
        "fillers_per_100_words": round(fillers * 100.0 / words, 1) if words else 0,
        "avg_wpm": avg_wpm, "pace": pace_label(avg_wpm),
        "star_coverage": round(100 * sum(star_scores) / len(star_scores)) if star_scores else None,
        "common_tone": max(tones, key=tones.get) if tones else None,
    }


def _coding(uid):
    q = CodingSubmission.query.filter_by(user_id=uid)
    count = q.count()
    if not count:
        return {"count": 0, "average": 0, "recent": []}
    avg = db.session.query(func.avg(CodingSubmission.score)).filter(CodingSubmission.user_id == uid).scalar()
    recent = q.order_by(CodingSubmission.created_at.desc()).limit(5).all()
    return {"count": count, "average": _r(avg),
            "recent": [{"title": s.problem.title, "score": s.score,
                        "created_at": s.created_at.isoformat()} for s in recent]}


def _round_summary(uid, itype):
    q = Interview.query.filter_by(user_id=uid, status="completed", interview_type=itype)
    count = q.count()
    if not count:
        return {"count": 0, "average": 0}
    avg = db.session.query(func.avg(Interview.overall_score)).filter(
        Interview.user_id == uid, Interview.status == "completed", Interview.interview_type == itype
    ).scalar()
    return {"count": count, "average": _r(avg)}


@dashboard_bp.get("/")
@login_required
def dashboard():
    uid = g.user.id
    done = Interview.query.filter_by(user_id=uid, status="completed")
    count = done.count()
    overall = db.session.query(func.avg(Interview.overall_score)).filter(
        Interview.user_id == uid, Interview.status == "completed").scalar()

    recent = done.order_by(Interview.completed_at.desc()).limit(5).all()
    trend_rows = done.order_by(Interview.completed_at.desc()).limit(20).all()[::-1]
    skills = _skills(uid)

    return jsonify(
        interviews_completed=count,
        overall_average=_r(overall),
        categories=_category_averages(uid),
        skills=skills,
        weak_skills=[s["skill"] for s in sorted(skills, key=lambda s: s["average"])[:3]],
        trend=[{"date": i.completed_at.isoformat(), "score": i.overall_score, "role": i.role}
               for i in trend_rows],
        communication=_communication(uid),
        coding=_coding(uid),
        aptitude=_round_summary(uid, "aptitude"),
        communication_rounds=_round_summary(uid, "communication"),
        recent=[{"id": i.id, "role": i.role, "level": i.level,
                 "interview_type": i.interview_type, "overall_score": i.overall_score,
                 "date": i.completed_at.isoformat()} for i in recent],
    )


@dashboard_bp.post("/recommendations")
@login_required
@limiter.limit("5 per hour")
def recommendations():
    """Send the user's weak spots to the LLM and get a 7-day study plan back."""
    uid = g.user.id
    count = Interview.query.filter_by(user_id=uid, status="completed").count()
    if count == 0:
        return jsonify(error="Complete at least one interview first"), 400

    skills = _skills(uid)
    stats = {
        "interviews_completed": count,
        "category_averages": _category_averages(uid),
        "skills": skills,
        "weakest_skills": [s["skill"] for s in sorted(skills, key=lambda s: s["average"])[:3]],
        "communication": _communication(uid),
        "coding": {k: v for k, v in _coding(uid).items() if k != "recent"},
    }
    try:
        return jsonify(plan=recommend_study_plan(stats))
    except Exception:
        current_app.logger.exception("Study plan failed")
        return jsonify(error="AI service failed. Please try again."), 502
