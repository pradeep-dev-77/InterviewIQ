import logging
import smtplib
from email.message import EmailMessage

from config import Config

log = logging.getLogger(__name__)


def send_email(to, subject, body):
    """Send via SMTP if MAIL_HOST is set; otherwise print the email in the console (dev mode)."""
    if not Config.MAIL_HOST:
        print(f"\n[DEV MODE - email not configured] To: {to}\nSubject: {subject}\n{body}\n", flush=True)
        return False

    msg = EmailMessage()
    msg["From"] = Config.MAIL_FROM or Config.MAIL_USER
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(Config.MAIL_HOST, Config.MAIL_PORT, timeout=15) as smtp:
        if Config.MAIL_USE_TLS:
            smtp.starttls()
        if Config.MAIL_USER:
            smtp.login(Config.MAIL_USER, Config.MAIL_PASSWORD)
        smtp.send_message(msg)
    return True


def send_reset_email(to, name, link):
    minutes = Config.RESET_TOKEN_MINUTES
    body = (f"Hi {name},\n\nUse this link to reset your AI Interview Practice password "
            f"(valid for {minutes} minutes):\n\n{link}\n\n"
            "If you did not ask for this, you can ignore this email.")
    return send_email(to, "Reset your password", body)
