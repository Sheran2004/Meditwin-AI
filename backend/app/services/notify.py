"""
Notifications to people (e-mail, SMS, WhatsApp). Every attempt is written to the `notifications` outbox with its outcome.
Messages NEVER contain test results, values or diagnoses: they only say that something is ready and where to sign in.
A failed send never fails the clinical action that triggered it.
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.ai import twilio_client
from app.core.config import settings
from app.models.org import Notification, Organization
from app.models.user import User
from app.services import mailer

logger = logging.getLogger(__name__)
ALWAYS_EMAIL = {"password_reset", "verify_email"}        # account security mail ignores marketing-style preferences


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _link(path: str) -> str:
    return settings.PUBLIC_BASE_URL.rstrip("/") + path


def compose(template: str, ctx: dict) -> tuple[str, str]:
    lab = ctx.get("lab", "your lab")
    if template == "report_ready":
        return f"Your report from {lab} is ready", f"Your report from {lab} is ready. Sign in to view it: {_link('/patient')}"
    if template == "report_corrected":
        return f"A report from {lab} was corrected", f"A report from {lab} was corrected. Please sign in to see the updated version: {_link('/patient')}"
    if template == "scan_ready":
        return f"Your scan from {lab} is ready", f"Your scan from {lab} is complete. Sign in to see the details: {_link('/patient')}"
    if template == "password_reset":
        return "Reset your MediTwin password", (f"Someone asked to reset the password for this account. If it was you, open this link within 30 minutes:\n{ctx['link']}\n\n"
                                               "If it was not you, ignore this message; your password stays the same.")
    if template == "verify_email":
        return "Confirm your e-mail address", f"Welcome to {lab}. Please confirm your e-mail address by opening this link within 48 hours:\n{ctx['link']}"
    raise ValueError(template)


async def _record(db: AsyncSession, user: User, channel: str, to: str, template: str) -> Notification:
    n = Notification(organization_id=user.organization_id, user_id=user.id, channel=channel, to_addr=to, template=template)
    db.add(n)
    await db.flush()
    return n


async def notify_user(db: AsyncSession, user: User, template: str, ctx: dict | None = None) -> list[str]:
    """Sends on every channel the user has switched on (plus e-mail for account-security mail). Returns the channels attempted."""
    ctx = dict(ctx or {})
    if "lab" not in ctx:
        ctx["lab"] = (await db.execute(select(Organization.name).where(Organization.id == user.organization_id))).scalar_one_or_none() or "your lab"
    subject, body = compose(template, ctx)
    channels: list[tuple[str, str]] = []
    if user.notify_email or template in ALWAYS_EMAIL:
        channels.append(("email", user.email))
    if user.phone and user.notify_sms and template not in ALWAYS_EMAIL:
        channels.append(("sms", user.phone))
    if user.phone and user.notify_whatsapp and template not in ALWAYS_EMAIL:
        channels.append(("whatsapp", user.phone))
    attempted = []
    for channel, to in channels:
        n = await _record(db, user, channel, to, template)
        try:
            if channel == "email":
                await run_in_threadpool(mailer.send_email_sync, to, subject, body)
            elif channel == "sms":
                await run_in_threadpool(twilio_client.send_emergency_sms, to, body)
            else:
                await run_in_threadpool(twilio_client.send_whatsapp, to, body)
            n.status, n.sent_at = "sent", _now()
        except Exception as e:                               # provider not configured / quota / bad number: record it, carry on
            n.status, n.error = "failed", str(e)[:300]
            logger.warning("%s notification failed: %s", channel, e)
        attempted.append(channel)
    await db.commit()
    return attempted
