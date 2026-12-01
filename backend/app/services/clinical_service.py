"""Medication safety check: rule-based interaction lookup + an AI plain-language explanation."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import drug_interactions
from app.ai.groq_client import drug_interaction_explanation
from app.models.user import User
from app.services.audit import audit


async def run_drug_interaction_check(db: AsyncSession, medicines: list[str], user: User) -> dict:
    rule_based = drug_interactions.check_interactions(medicines)
    explanation = drug_interaction_explanation(medicines, rule_based)
    audit(db, user, "medication.interaction_check", "medications")
    await db.commit()
    return {**rule_based, **explanation}
