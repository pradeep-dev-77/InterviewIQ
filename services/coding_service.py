import json

from config import Config
from models import db, Interview, CodingProblem, CodingSubmission, utcnow
from services.code_runner import run_tests, run_stdio_tests
from services.evaluation_service import update_skill
from services.llm_service import (
    generate_coding_problem,
    review_code,
    REVIEW_CATEGORIES,
    generate_coding_round_problem,
    review_coding_round,
    ROUND_REVIEW_CATEGORIES,
)

MAX_CODE_CHARS = 25000
VALID_LANGUAGES = {"Python", "Java", "C++", "JavaScript"}


def problem_payload(p):
    # New multi-language coding round format
    if p.sample_tests_json is not None:
        sample_tests = json.loads(p.sample_tests_json or "[]")
        examples = json.loads(p.examples_json or "[]")
        return {
            "problem_id": p.id,
            "interview_id": p.interview_id,
            "language": p.language,
            "title": p.title,
            "description": p.description,
            "constraints": p.constraints or "",
            "examples": examples,
            "sample_tests": sample_tests,
            "level": p.level,
            "difficulty": p.level,
            "topic": p.topic,
            "starter_code": p.starter_code,
            "time_limit_seconds": p.time_limit_seconds,
            "started_at": p.started_at.isoformat() if p.started_at else None,
            "can_run_tests": Config.CODE_RUNNER in ("judge0", "piston", "docker"),
            "runner_mode": Config.CODE_RUNNER,
            "is_round": True,
        }

    # Legacy Python function format (preserved for backward compatibility)
    tests = json.loads(p.tests_json)
    return {
        "problem_id": p.id, "title": p.title, "description": p.description,
        "level": p.level, "topic": p.topic, "function_name": p.function_name,
        "starter_code": p.starter_code,
        "examples": [{"args": t["args"], "expected": t["expected"]} for t in tests[:2]],
        "can_run_tests": Config.CODE_RUNNER in ("local", "judge0"),
    }


def create_problem(user_id, role, level, topic, avoid_titles):
    """Ask the LLM for a problem. When code can be executed, the reference solution is run against
    the tests first, and only tests it passes are kept (this removes wrong 'expected' values)."""
    can_validate = Config.CODE_RUNNER in ("local", "judge0")
    spec = None
    for _ in range(2):
        candidate = generate_coding_problem(role, level, topic, avoid_titles)
        if not can_validate:
            spec = candidate
            break
        if not candidate["reference_solution"]:
            continue
        res = run_tests(candidate["reference_solution"], candidate["function_name"], candidate["tests"])
        if not res.get("ran") or res.get("error"):
            continue
        # keep only the tests the reference solution passes (drops wrong "expected" values)
        good = [t for t, r in zip(candidate["tests"], res["results"]) if r["ok"]]
        if len(good) >= 3:
            candidate["tests"] = good
            spec = candidate
            break
    if spec is None:
        raise ValueError("Could not build a reliable problem. Please try again.")

    problem = CodingProblem(
        user_id=user_id, title=spec["title"], description=spec["description"], level=level,
        topic=spec["topic"], function_name=spec["function_name"], starter_code=spec["starter_code"],
        tests_json=json.dumps(spec["tests"]), reference_solution=spec["reference_solution"])
    db.session.add(problem)
    db.session.commit()
    return problem


def _test_summary(run):
    if not run.get("ran"):
        return "Tests were not run (the AI must judge correctness by reading the code)."
    if run.get("error"):
        return "The code failed to run: " + run["error"]
    lines = ["Passed %d of %d tests." % (run["passed"], run["total"])]
    for r in run["results"]:
        if not r["ok"] and r["args"] is not None:
            lines.append("Failed example: args=%s expected=%s got=%s %s" % (
                json.dumps(r["args"]), json.dumps(r["expected"]), json.dumps(r["got"]), r["error"] or ""))
    return " ".join(lines)[:1200]


def submit_solution(user_id, problem, code):
    code = (code or "")[:MAX_CODE_CHARS]
    tests = json.loads(problem.tests_json)
    run = run_tests(code, problem.function_name, tests)

    p = {"title": problem.title, "level": problem.level, "description": problem.description}
    review = review_code(p, code, _test_summary(run))
    review_avg = sum(review[c] for c in REVIEW_CATEGORIES) / len(REVIEW_CATEGORIES)

    if run.get("ran"):
        test_score = 0.0 if run.get("error") else 10.0 * run["passed"] / max(run["total"], 1)
        score = round(0.5 * test_score + 0.5 * review_avg, 1)
    else:
        score = round(review_avg, 1)

    result = {"run": run, "review": review}
    sub = CodingSubmission(
        problem_id=problem.id, user_id=user_id, code=code,
        tests_passed=run["passed"] if run.get("ran") else None,
        tests_total=run["total"] if run.get("ran") else None,
        score=score, result_json=json.dumps(result))
    db.session.add(sub)
    update_skill(user_id, "Coding: " + problem.topic[:80], score)
    db.session.commit()

    return {"submission_id": sub.id, "score": score, "run": run, "review": review,
            "reference_solution": problem.reference_solution or ""}


def create_coding_round(user_id, language, difficulty, time_limit_minutes, role="Software Engineer", topic=None, avoid_titles=None):
    spec = generate_coding_round_problem(language, difficulty, role=role, topic=topic, avoid_titles=avoid_titles)
    now = utcnow()
    time_limit_seconds = time_limit_minutes * 60

    interview = Interview(
        user_id=user_id,
        role=role or f"{language} Developer",
        level=difficulty,
        interview_type="coding",
        language=language,
        time_limit_seconds=time_limit_seconds,
        started_at=now,
        config_json=json.dumps({"language": language, "difficulty": difficulty, "topic": spec["topic"]}),
        status="in_progress",
    )
    db.session.add(interview)
    db.session.flush()

    problem = CodingProblem(
        user_id=user_id,
        interview_id=interview.id,
        language=language,
        title=spec["title"],
        description=spec["description"],
        level=difficulty,
        topic=spec["topic"],
        function_name="",
        starter_code=spec["starter_code"],
        examples_json=json.dumps(spec["examples"]),
        constraints=spec["constraints"],
        tests_json="[]",
        sample_tests_json=json.dumps(spec["sample_tests"]),
        hidden_tests_json=json.dumps(spec["hidden_tests"]),
        reference_solution=spec["reference_solution"],
        time_limit_seconds=time_limit_seconds,
        started_at=now,
    )
    db.session.add(problem)
    db.session.commit()
    return problem


def run_coding_round_samples(problem, code):
    sample_tests = json.loads(problem.sample_tests_json or "[]")
    return run_stdio_tests(code, problem.language, sample_tests, hide_details=False)


def _round_test_summary(run):
    if not run.get("ran"):
        return "Hidden tests were not executed (sandboxed runner unavailable). Judge correctness by reading the code."
    if run.get("error"):
        return "The code failed during execution: " + run["error"]
    return f"Passed {run['passed']} of {run['total']} hidden test cases."


def submit_coding_round(user_id, problem, code):
    code = (code or "")[:MAX_CODE_CHARS]
    started = problem.started_at or problem.created_at or utcnow()
    elapsed = (utcnow() - started).total_seconds()
    limit = problem.time_limit_seconds
    if limit and elapsed > limit + 15:
        raise ValueError("Time limit exceeded for this coding round")

    hidden_tests = json.loads(problem.hidden_tests_json or "[]")
    run = run_stdio_tests(code, problem.language, hidden_tests, hide_details=True)

    p = {"title": problem.title, "level": problem.level, "description": problem.description}
    review = review_coding_round(p, code, problem.language, _round_test_summary(run))
    review_avg = sum(review[c] for c in ROUND_REVIEW_CATEGORIES) / len(ROUND_REVIEW_CATEGORIES)

    if run.get("ran"):
        test_score = 0.0 if run.get("error") else 10.0 * run["passed"] / max(run["total"], 1)
        score = round(0.5 * test_score + 0.5 * review_avg, 1)
    else:
        score = round(review_avg, 1)

    time_taken = min(int(round(max(elapsed, 0))), limit) if limit else int(round(max(elapsed, 0)))
    result = {"run": run, "review": review}
    sub = CodingSubmission(
        problem_id=problem.id,
        interview_id=problem.interview_id,
        user_id=user_id,
        language=problem.language,
        code=code,
        tests_passed=run["passed"] if run.get("ran") else None,
        tests_total=run["total"] if run.get("ran") else None,
        score=score,
        time_taken_seconds=time_taken,
        feedback=review.get("feedback", ""),
        result_json=json.dumps(result),
    )
    db.session.add(sub)
    update_skill(user_id, "Coding: " + (problem.topic or "General")[:80], score)

    if problem.interview_id:
        interview = db.session.get(Interview, problem.interview_id)
        if interview and interview.user_id == user_id:
            interview.status = "completed"
            interview.completed_at = utcnow()
            interview.overall_score = score

    db.session.commit()
    return {
        "submission_id": sub.id,
        "interview_id": problem.interview_id,
        "language": problem.language,
        "score": score,
        "time_taken_seconds": time_taken,
        "run": run,
        "review": review,
        "reference_solution": problem.reference_solution or "",
    }
