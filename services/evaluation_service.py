import json
from concurrent.futures import ThreadPoolExecutor
from config import Config
from models import db, Answer, AnswerAnalysis, UserSkill, utcnow
from services.communication_service import analyze_text
from services.llm_service import evaluate_answer, CATEGORIES


def _analysis_dict(a):
    if not a:
        return None
    extra = json.loads(a.data or "{}")
    return {
        "word_count": a.word_count, "filler_count": a.filler_count,
        "fillers": extra.get("fillers", {}), "avg_sentence_len": extra.get("avg_sentence_len"),
        "wpm": a.wpm, "pace": extra.get("pace"), "pauses": a.pauses,
        "star": extra.get("star"), "tone": extra.get("tone"), "tips": extra.get("tips", []),
    }


def answer_to_dict(question, answer):
    """Shape used by both /submit and GET /interview/<id>."""
    return {
        "question_id": question.id,
        "question": question.question_text,
        "topic": question.topic,
        "answer_text": answer.answer_text if answer else "",
        "score": answer.score if answer else 0,
        "correctness": answer.correctness if answer else 0,
        "relevance": answer.relevance if answer else 0,
        "completeness": answer.completeness if answer else 0,
        "explanation": answer.explanation if answer else 0,
        "feedback": answer.feedback if answer else "",
        "suggested_answer": answer.suggested_answer if answer else "",
        "analysis": _analysis_dict(answer.analysis) if answer else None,
    }


def update_skill(user_id, topic, score):
    topic = (topic or "General")[:100]
    skill = UserSkill.query.filter_by(user_id=user_id, skill_name=topic).first()
    if not skill:
        skill = UserSkill(user_id=user_id, skill_name=topic, total_score=0, attempts=0)
        db.session.add(skill)
    skill.total_score += score
    skill.attempts += 1


def _blank_eval():
    ev = {c: 0.0 for c in CATEGORIES}
    ev["feedback"] = "No answer was provided for this question."
    ev["suggested_answer"] = ""
    ev["communication"] = {"star": None, "tone": "neutral", "tips": []}
    return ev


def evaluate_interview(interview, answers_by_qid, meta_by_qid=None):
    """Evaluate every question IN PARALLEL, save everything, return a list of result dicts.

    Threads only call the LLM (no database access); all DB writes happen afterwards in this thread.
    Raises on LLM failure; the caller rolls back so the user can retry."""
    meta_by_qid = meta_by_qid or {}
    role, level = interview.role, interview.level
    questions = list(interview.questions)
    tasks = [(q.id, q.question_text, (answers_by_qid.get(q.id) or "").strip()) for q in questions]

    def work(task):
        _, question_text, text = task
        if len(text) < 5:                 # blank answer: skip the LLM call (saves cost)
            return _blank_eval()
        return evaluate_answer(question_text, text, role, level)

    workers = max(1, min(Config.LLM_MAX_WORKERS, len(tasks)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        evals = list(pool.map(work, tasks))

    results, total = [], 0.0
    for q, (qid, _, text), ev in zip(questions, tasks, evals):
        score = round(sum(ev[c] for c in CATEGORIES) / len(CATEGORIES), 1)
        answer = Answer(
            question_id=q.id, answer_text=text, score=score,
            correctness=ev["correctness"], relevance=ev["relevance"],
            completeness=ev["completeness"], explanation=ev["explanation"],
            feedback=ev["feedback"], suggested_answer=ev["suggested_answer"],
        )

        meta = meta_by_qid.get(qid, {})
        stats = analyze_text(text, meta.get("speech_seconds"), meta.get("pauses"))
        comm = ev.get("communication") or {}
        answer.analysis = AnswerAnalysis(
            word_count=stats["word_count"], filler_count=stats["filler_count"],
            wpm=stats["wpm"], pauses=stats["pauses"], duration_sec=stats["duration_sec"],
            data=json.dumps({
                "fillers": stats["fillers"], "avg_sentence_len": stats["avg_sentence_len"],
                "pace": stats["pace"], "star": comm.get("star"),
                "tone": comm.get("tone"), "tips": comm.get("tips", []),
            }),
        )
        db.session.add(answer)
        update_skill(interview.user_id, q.topic, score)

        total += score
        results.append(answer_to_dict(q, answer))

    interview.overall_score = round(total / max(len(questions), 1), 1)
    interview.status = "completed"
    interview.completed_at = utcnow()
    db.session.commit()
    return results
