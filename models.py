from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow():
    """Naive UTC time (same values as the old datetime.utcnow(), without the deprecation warning)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ------------------------------------------------------------------ Phase 1
class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    interviews = db.relationship("Interview", backref="user", cascade="all, delete-orphan")


class Interview(db.Model):
    __tablename__ = "interviews"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    role = db.Column(db.String(100), nullable=False)
    level = db.Column(db.String(20), nullable=False)
    interview_type = db.Column(db.String(30), nullable=False)   # Technical / HR / Mixed / Resume / interview / aptitude / coding / communication
    language = db.Column(db.String(30), nullable=True)
    time_limit_seconds = db.Column(db.Integer, nullable=True)
    started_at = db.Column(db.DateTime, default=utcnow)
    config_json = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), default="in_progress", nullable=False)
    overall_score = db.Column(db.Float)
    created_at = db.Column(db.DateTime, default=utcnow)
    completed_at = db.Column(db.DateTime)

    questions = db.relationship(
        "Question", backref="interview", cascade="all, delete-orphan",
        order_by="Question.order_no",
    )
    aptitude_questions = db.relationship(
        "AptitudeQuestion", backref="interview", cascade="all, delete-orphan",
        order_by="AptitudeQuestion.order_no",
    )
    communication_sections = db.relationship(
        "CommunicationSection", backref="interview", cascade="all, delete-orphan",
        order_by="CommunicationSection.section_key",
    )
    coding_problem = db.relationship(
        "CodingProblem", backref="interview", uselist=False, cascade="all, delete-orphan",
    )


class Question(db.Model):
    __tablename__ = "questions"
    id = db.Column(db.Integer, primary_key=True)
    interview_id = db.Column(db.Integer, db.ForeignKey("interviews.id"), nullable=False)
    order_no = db.Column(db.Integer, nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    topic = db.Column(db.String(100), nullable=False, default="General")

    answer = db.relationship("Answer", backref="question", uselist=False,
                             cascade="all, delete-orphan")


class Answer(db.Model):
    __tablename__ = "answers"
    id = db.Column(db.Integer, primary_key=True)
    question_id = db.Column(db.Integer, db.ForeignKey("questions.id"), unique=True, nullable=False)
    answer_text = db.Column(db.Text)
    score = db.Column(db.Float, nullable=False)
    correctness = db.Column(db.Float, nullable=False)
    relevance = db.Column(db.Float, nullable=False)
    completeness = db.Column(db.Float, nullable=False)
    explanation = db.Column(db.Float, nullable=False)
    feedback = db.Column(db.Text)
    suggested_answer = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=utcnow)

    analysis = db.relationship("AnswerAnalysis", backref="answer", uselist=False,
                               cascade="all, delete-orphan")


class UserSkill(db.Model):
    __tablename__ = "user_skills"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    skill_name = db.Column(db.String(100), nullable=False)
    total_score = db.Column(db.Float, nullable=False, default=0)
    attempts = db.Column(db.Integer, nullable=False, default=0)

    __table_args__ = (db.UniqueConstraint("user_id", "skill_name", name="uq_user_skill"),)


# ------------------------------------------------------------------ Phase 2 / 3 (new tables only)
class PasswordReset(db.Model):
    """One-time password reset tokens. Only a SHA-256 hash of the token is stored."""
    __tablename__ = "password_resets"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class AnswerAnalysis(db.Model):
    """Communication analysis for one answer (filler words, pace, STAR, tone)."""
    __tablename__ = "answer_analysis"
    id = db.Column(db.Integer, primary_key=True)
    answer_id = db.Column(db.Integer, db.ForeignKey("answers.id"), unique=True, nullable=False)
    word_count = db.Column(db.Integer, nullable=False, default=0)
    filler_count = db.Column(db.Integer, nullable=False, default=0)
    wpm = db.Column(db.Float)            # words per minute (voice answers only)
    pauses = db.Column(db.Integer)       # long pauses (voice answers only)
    duration_sec = db.Column(db.Float)   # speaking time (voice answers only)
    data = db.Column(db.Text)            # JSON: fillers breakdown, STAR, tone, tips


class Resume(db.Model):
    __tablename__ = "resumes"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    filename = db.Column(db.String(200), nullable=False)
    text = db.Column(db.Text, nullable=False)
    profile_json = db.Column(db.Text)    # skills / projects / experience extracted by the LLM
    created_at = db.Column(db.DateTime, default=utcnow)


class CodingProblem(db.Model):
    __tablename__ = "coding_problems"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    interview_id = db.Column(db.Integer, db.ForeignKey("interviews.id"), nullable=True, index=True)
    language = db.Column(db.String(30), nullable=False, default="Python")
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    level = db.Column(db.String(20), nullable=False)
    topic = db.Column(db.String(100), nullable=False, default="General")
    function_name = db.Column(db.String(80), nullable=False, default="")
    starter_code = db.Column(db.Text, nullable=False)
    examples_json = db.Column(db.Text, nullable=True)
    constraints = db.Column(db.Text, nullable=True)
    tests_json = db.Column(db.Text, nullable=False, default="[]")
    sample_tests_json = db.Column(db.Text, nullable=True)
    hidden_tests_json = db.Column(db.Text, nullable=True)
    reference_solution = db.Column(db.Text)
    time_limit_seconds = db.Column(db.Integer, nullable=True)
    started_at = db.Column(db.DateTime, default=utcnow)
    created_at = db.Column(db.DateTime, default=utcnow)


class CodingSubmission(db.Model):
    __tablename__ = "coding_submissions"
    id = db.Column(db.Integer, primary_key=True)
    problem_id = db.Column(db.Integer, db.ForeignKey("coding_problems.id"), nullable=False)
    interview_id = db.Column(db.Integer, db.ForeignKey("interviews.id"), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    language = db.Column(db.String(30), nullable=False, default="Python")
    code = db.Column(db.Text, nullable=False)
    tests_passed = db.Column(db.Integer)
    tests_total = db.Column(db.Integer)
    score = db.Column(db.Float, nullable=False)
    time_taken_seconds = db.Column(db.Integer, nullable=True)
    feedback = db.Column(db.Text, nullable=True)
    result_json = db.Column(db.Text)     # review + test details
    created_at = db.Column(db.DateTime, default=utcnow)

    problem = db.relationship("CodingProblem")


class AptitudeQuestion(db.Model):
    __tablename__ = "aptitude_questions"
    id = db.Column(db.Integer, primary_key=True)
    interview_id = db.Column(db.Integer, db.ForeignKey("interviews.id"), nullable=False, index=True)
    order_no = db.Column(db.Integer, nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    option_a = db.Column(db.Text, nullable=False)
    option_b = db.Column(db.Text, nullable=False)
    option_c = db.Column(db.Text, nullable=False)
    option_d = db.Column(db.Text, nullable=False)
    correct_option = db.Column(db.String(1), nullable=False)  # A | B | C | D
    selected_option = db.Column(db.String(1), nullable=True)
    is_correct = db.Column(db.Boolean, nullable=True)
    explanation = db.Column(db.Text, nullable=True)
    skill = db.Column(db.String(100), nullable=False, default="General")


class CommunicationSection(db.Model):
    __tablename__ = "communication_sections"
    id = db.Column(db.Integer, primary_key=True)
    interview_id = db.Column(db.Integer, db.ForeignKey("interviews.id"), nullable=False, index=True)
    section_key = db.Column(db.String(10), nullable=False)   # A | B | C | D
    section_title = db.Column(db.String(120), nullable=False)
    prompt = db.Column(db.Text, nullable=False)
    time_limit_seconds = db.Column(db.Integer, nullable=False)
    transcript = db.Column(db.Text, nullable=True)
    duration_seconds = db.Column(db.Float, nullable=True)
    started_at = db.Column(db.DateTime, nullable=True)
    submitted_at = db.Column(db.DateTime, nullable=True)
    score = db.Column(db.Float, nullable=True)
    clarity = db.Column(db.Float, nullable=True)
    relevance = db.Column(db.Float, nullable=True)
    structure = db.Column(db.Float, nullable=True)
    confidence = db.Column(db.Float, nullable=True)
    vocabulary = db.Column(db.Float, nullable=True)
    coherence = db.Column(db.Float, nullable=True)
    feedback = db.Column(db.Text, nullable=True)
    metrics_json = db.Column(db.Text, nullable=True)
