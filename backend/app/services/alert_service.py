"""
Alert service. One SMS per recording (not per breach), and the SMS never contains readings or
the patient's name — only a generic prompt — because SMS is an unencrypted channel and the
recipient (an emergency contact) is not necessarily entitled to clinical details.
Alerts are always written to the `alerts` table; if SMS is not configured or fails the alert is
still logged (sent_via="log_only") so nothing is silently lost.
"""
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.twilio_client import send_emergency_sms
from app.models.alert import Alert
from app.models.patient import Patient

logger = logging.getLogger(__name__)
SMS_TEXT = ("MediTwin AI: an urgent health reading was recorded for someone who listed you as an emergency "
            "contact. Please contact them or their care team now.")


async def raise_alerts_if_critical(db: AsyncSession, patient_id: uuid.UUID, breaches: list[dict]) -> list[Alert]:
    if not breaches:
        return []
    patient = (await db.execute(select(Patient).where(Patient.id == patient_id))).scalar_one_or_none()
    if patient is None:
        return []
    sent_via = "log_only"
    if patient.emergency_contact_phone:
        try:
            send_emergency_sms(patient.emergency_contact_phone, SMS_TEXT)
            sent_via = "sms"
        except Exception as e:     # Twilio not configured / bad number / quota: never break the clinical workflow
            logger.warning("SMS not sent: %s", e)
    alerts = []
    for b in breaches:
        a = Alert(patient_id=patient_id, trigger_vital=b["vital"], threshold=b["value"],
                  message=f"{b['vital']} {b['rule']}", sent_via=sent_via)
        db.add(a)
        alerts.append(a)
    await db.commit()
    for a in alerts:
        await db.refresh(a)
    return alerts


async def list_alerts(db: AsyncSession, patient_id: uuid.UUID) -> list[Alert]:
    r = await db.execute(select(Alert).where(Alert.patient_id == patient_id).order_by(Alert.sent_at.desc()).limit(100))
    return list(r.scalars().all())
