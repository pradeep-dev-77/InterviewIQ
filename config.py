import os
from dotenv import load_dotenv

load_dotenv()


def _bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


class Config:
    # ---- core ----
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}
    TOKEN_MAX_AGE = 60 * 60 * 24 * 7          # login tokens valid for 7 days
    RESET_TOKEN_MINUTES = 30                  # password reset links valid for 30 minutes
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024      # uploads up to 5 MB

    # ---- LLM ----
    LLM_API_KEY = os.getenv("LLM_API_KEY")
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")
    LLM_MAX_WORKERS = int(os.getenv("LLM_MAX_WORKERS", "4"))

    # ---- frontend / email ----
    FRONTEND_URL = os.getenv("FRONTEND_URL", "http://127.0.0.1:5000").rstrip("/")
    MAIL_HOST = os.getenv("MAIL_HOST", "")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USER = os.getenv("MAIL_USER", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    MAIL_FROM = os.getenv("MAIL_FROM", "") or os.getenv("MAIL_USER", "")
    MAIL_USE_TLS = _bool("MAIL_USE_TLS", True)

    # ---- coding mode ----
    # docker | judge0 | piston | off | local (legacy Python-only dev mode)
    CODE_RUNNER = os.getenv("CODE_RUNNER", "local").strip().lower()
    CODE_TIMEOUT = int(os.getenv("CODE_TIMEOUT", "10"))
    JUDGE0_URL = os.getenv("JUDGE0_URL", "").rstrip("/")
    JUDGE0_KEY = os.getenv("JUDGE0_KEY", "")
    JUDGE0_LANGUAGE_ID = int(os.getenv("JUDGE0_LANGUAGE_ID", "71"))   # 71 = Python 3 on Judge0 CE
    PISTON_URL = os.getenv("PISTON_URL", "").rstrip("/")
    PISTON_API_KEY = os.getenv("PISTON_API_KEY", "")

    # ---- rate limiting ----
    RATELIMIT_ENABLED = _bool("RATELIMIT_ENABLED", True)
