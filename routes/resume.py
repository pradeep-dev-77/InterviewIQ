import json

from flask import Blueprint, request, jsonify, g, current_app
from werkzeug.utils import secure_filename

from extensions import limiter
from models import db, Resume
from routes.auth import login_required
from services.llm_service import extract_resume_profile
from services.resume_service import extract_text

resume_bp = Blueprint("resume", __name__)


def _resume_json(r):
    profile = json.loads(r.profile_json or "{}")
    return {"id": r.id, "filename": r.filename, "created_at": r.created_at.isoformat(),
            "headline": profile.get("headline", ""), "skills": profile.get("skills", [])[:12],
            "projects": [p.get("name") for p in profile.get("projects", [])]}


@resume_bp.post("/upload")
@login_required
@limiter.limit("10 per hour")
def upload():
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify(error="Choose a PDF or TXT file first"), 400
    filename = secure_filename(file.filename)[:200] or "resume"

    try:
        text = extract_text(filename, file.read())
    except ValueError as e:
        return jsonify(error=str(e)), 400

    try:
        profile = extract_resume_profile(text)
    except Exception:
        current_app.logger.exception("Resume analysis failed")
        return jsonify(error="AI could not analyse this resume. Please try again."), 502

    resume = Resume(user_id=g.user.id, filename=filename, text=text, profile_json=json.dumps(profile))
    db.session.add(resume)
    db.session.commit()
    return jsonify(resume=_resume_json(resume)), 201


@resume_bp.get("/")
@login_required
def list_resumes():
    rows = Resume.query.filter_by(user_id=g.user.id).order_by(Resume.created_at.desc()).all()
    return jsonify(resumes=[_resume_json(r) for r in rows])


@resume_bp.delete("/<int:resume_id>")
@login_required
def delete(resume_id):
    resume = Resume.query.filter_by(id=resume_id, user_id=g.user.id).first()
    if not resume:
        return jsonify(error="Resume not found"), 404
    db.session.delete(resume)
    db.session.commit()
    return jsonify(message="Deleted")
