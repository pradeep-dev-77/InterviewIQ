import hashlib
import secrets
from datetime import timedelta
from functools import wraps

from flask import Blueprint, request, jsonify, current_app, g
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from werkzeug.security import generate_password_hash, check_password_hash

from config import Config
from extensions import limiter
from models import db, User, PasswordReset, utcnow
from services.mail_service import send_reset_email

auth_bp = Blueprint("auth", __name__)


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])


def make_token(user):
    # "ph" ties the token to the current password, so changing/resetting the password
    # automatically logs out every older session.
    return _serializer().dumps({"uid": user.id, "ph": user.password_hash[-10:]})


def login_required(view):
    """Decorator: reads 'Authorization: Bearer <token>' and sets g.user."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify(error="Missing token"), 401
        try:
            data = _serializer().loads(header[7:], max_age=current_app.config["TOKEN_MAX_AGE"])
        except SignatureExpired:
            return jsonify(error="Session expired, please log in again"), 401
        except BadSignature:
            return jsonify(error="Invalid token"), 401
        user = db.session.get(User, data.get("uid"))
        if not user or data.get("ph") != user.password_hash[-10:]:
            return jsonify(error="Session expired, please log in again"), 401
        g.user = user
        return view(*args, **kwargs)
    return wrapper


def _user_json(u):
    return {"id": u.id, "name": u.name, "email": u.email}


def _hash_token(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


# ----------------------------------------------------------------- signup / login / me
@auth_bp.post("/signup")
@limiter.limit("10 per hour")
def signup():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not name or "@" not in email or len(password) < 6:
        return jsonify(error="Enter a name, a valid email and a password (min 6 chars)"), 400
    if User.query.filter_by(email=email).first():
        return jsonify(error="Email already registered"), 409

    user = User(name=name, email=email, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.commit()
    return jsonify(token=make_token(user), user=_user_json(user)), 201


@auth_bp.post("/login")
@limiter.limit("10 per minute")
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify(error="Invalid email or password"), 401
    return jsonify(token=make_token(user), user=_user_json(user))


@auth_bp.get("/me")
@login_required
def me():
    return jsonify(user=_user_json(g.user))


# ----------------------------------------------------------------- password reset
@auth_bp.post("/forgot-password")
@limiter.limit("5 per hour")
def forgot_password():
    email = ((request.get_json(silent=True) or {}).get("email") or "").strip().lower()
    user = User.query.filter_by(email=email).first()

    if user:
        # only the newest link works
        PasswordReset.query.filter_by(user_id=user.id, used=False).update({"used": True})
        raw = secrets.token_urlsafe(32)
        db.session.add(PasswordReset(
            user_id=user.id, token_hash=_hash_token(raw),
            expires_at=utcnow() + timedelta(minutes=Config.RESET_TOKEN_MINUTES)))
        db.session.commit()
        try:
            send_reset_email(user.email, user.name, f"{Config.FRONTEND_URL}/reset.html?token={raw}")
        except Exception:
            current_app.logger.exception("Could not send reset email")

    # Same answer whether or not the email exists (does not reveal who has an account)
    return jsonify(message="If that email is registered, a reset link has been sent. "
                           "(No email server set up? Check the Flask console.)")


@auth_bp.post("/reset-password")
@limiter.limit("10 per hour")
def reset_password():
    data = request.get_json(silent=True) or {}
    raw, password = data.get("token") or "", data.get("password") or ""
    if len(password) < 6:
        return jsonify(error="Password must be at least 6 characters"), 400

    reset = PasswordReset.query.filter_by(token_hash=_hash_token(raw), used=False).first()
    if not reset or reset.expires_at < utcnow():
        return jsonify(error="This reset link is invalid or has expired"), 400

    user = db.session.get(User, reset.user_id)
    user.password_hash = generate_password_hash(password)
    reset.used = True
    db.session.commit()
    return jsonify(message="Password updated. You can log in now.")


@auth_bp.post("/change-password")
@login_required
@limiter.limit("10 per hour")
def change_password():
    data = request.get_json(silent=True) or {}
    current, new = data.get("current_password") or "", data.get("new_password") or ""
    if not check_password_hash(g.user.password_hash, current):
        return jsonify(error="Current password is incorrect"), 400
    if len(new) < 6:
        return jsonify(error="New password must be at least 6 characters"), 400

    g.user.password_hash = generate_password_hash(new)
    db.session.commit()
    return jsonify(message="Password changed", token=make_token(g.user))   # fresh token for this device
