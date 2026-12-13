import os
import time

from flask import Flask, jsonify, send_from_directory
from flask_cors import CORS
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from config import Config
from extensions import limiter
from models import db
from routes.auth import auth_bp
from routes.interview import interview_bp
from routes.dashboard import dashboard_bp
from routes.resume import resume_bp
from routes.coding import coding_bp
from routes.aptitude import aptitude_bp
from routes.communication import communication_bp
from routes.copilot import copilot_bp

FRONTEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))


def _create_tables():
    """db.create_all() that is safe when several gunicorn workers start at the same moment:
    if another worker is creating the same table, wait a moment and check again."""
    for attempt in range(1, 4):
        try:
            db.create_all()
            _ensure_columns()
            return
        except SQLAlchemyError:
            db.session.remove()
            if attempt == 3:
                raise
            time.sleep(attempt)


def _ensure_columns():
    """Idempotently add new columns to pre-existing tables (MySQL / SQLite upgrades)."""
    inspector = inspect(db.engine)
    dialect = db.engine.dialect.name
    migrations = {
        "interviews": [
            ("language", "VARCHAR(30) NULL"),
            ("time_limit_seconds", "INT NULL" if dialect == "mysql" else "INTEGER NULL"),
            ("started_at", "DATETIME NULL"),
            ("config_json", "TEXT NULL"),
        ],
        "coding_problems": [
            ("interview_id", "INT NULL" if dialect == "mysql" else "INTEGER NULL"),
            ("language", "VARCHAR(30) NOT NULL DEFAULT 'Python'"),
            ("examples_json", "TEXT NULL"),
            ("constraints", "TEXT NULL"),
            ("sample_tests_json", "MEDIUMTEXT NULL" if dialect == "mysql" else "TEXT NULL"),
            ("hidden_tests_json", "MEDIUMTEXT NULL" if dialect == "mysql" else "TEXT NULL"),
            ("time_limit_seconds", "INT NULL" if dialect == "mysql" else "INTEGER NULL"),
            ("started_at", "DATETIME NULL"),
        ],
        "coding_submissions": [
            ("interview_id", "INT NULL" if dialect == "mysql" else "INTEGER NULL"),
            ("language", "VARCHAR(30) NOT NULL DEFAULT 'Python'"),
            ("time_taken_seconds", "INT NULL" if dialect == "mysql" else "INTEGER NULL"),
            ("feedback", "TEXT NULL"),
        ],
    }
    existing_tables = set(inspector.get_table_names())
    for table, cols in migrations.items():
        if table not in existing_tables:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table)}
        for col_name, col_def in cols:
            if col_name not in existing_cols:
                db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))
    if dialect == "mysql" and "interviews" in existing_tables:
        # Ensure interview_type is wide enough for 'communication' etc.
        db.session.execute(text("ALTER TABLE interviews MODIFY COLUMN interview_type VARCHAR(30) NOT NULL"))
    db.session.commit()


def create_app():
    # Flask also serves the frontend, so http://127.0.0.1:5000 works with a single terminal.
    app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")
    app.config.from_object(Config)
    app.url_map.strict_slashes = False

    CORS(app)  # lets a separately-served frontend (e.g. port 5500) call the API too
    db.init_app(app)
    limiter.init_app(app)

    app.register_blueprint(auth_bp)                                  # /signup /login /me ...
    app.register_blueprint(interview_bp, url_prefix="/interview")
    app.register_blueprint(dashboard_bp, url_prefix="/dashboard")
    app.register_blueprint(resume_bp, url_prefix="/resume")
    app.register_blueprint(coding_bp, url_prefix="/coding")
    app.register_blueprint(aptitude_bp, url_prefix="/aptitude")
    app.register_blueprint(communication_bp, url_prefix="/communication")
    app.register_blueprint(copilot_bp, url_prefix="/api/copilot")

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.get("/")
    def home():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.errorhandler(429)
    def too_many(_e):
        return jsonify(error="Too many requests. Please wait a bit and try again."), 429

    @app.errorhandler(413)
    def too_large(_e):
        return jsonify(error="File is too large (max 5 MB)"), 413

    with app.app_context():
        _create_tables()  # creates any missing tables (existing tables are left untouched)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
