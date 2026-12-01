"""
E-mail sending. With SMTP configured (SMTP_HOST...) mail goes out through it. Without SMTP the message is logged and kept in an
in-memory outbox so development and tests can read the links; in production nothing is kept in memory.
"""
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger(__name__)
OUTBOX: list[dict] = []            # development / test only


def configured() -> bool:
    return bool(settings.SMTP_HOST and settings.SMTP_FROM)


def send_email_sync(to: str, subject: str, body: str) -> None:
    """Blocking. Raises on failure; callers run it in a thread and record the outcome."""
    if not configured():
        if settings.ENVIRONMENT != "production":
            OUTBOX.append({"to": to, "subject": subject, "body": body})
            del OUTBOX[:-200]
            logger.warning("EMAIL (SMTP not configured, not sent) to=%s subject=%s\n%s", to, subject, body)   # warning level so it shows in the default dev log
        else:
            logger.warning("E-mail to %s was not sent: SMTP is not configured.", to)
        raise RuntimeError("SMTP is not configured")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.SMTP_FROM, to, subject
    msg.set_content(body)
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as s:
        s.starttls()
        if settings.SMTP_USER:
            s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        s.send_message(msg)
