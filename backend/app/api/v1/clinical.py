"""Medication safety check (rule-based + AI explanation). Useful to nurses and patients checking their own medicines."""
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.groq_client import GroqNotConfiguredError
from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.clinical import DrugInteractionRequest, DrugInteractionResponse
from app.services import clinical_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/clinical", tags=["medication safety"])


@router.post("/drug-interactions", response_model=DrugInteractionResponse)
async def drug_interactions(payload: DrugInteractionRequest, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        result = await clinical_service.run_drug_interaction_check(db, payload.medicines, user)
    except GroqNotConfiguredError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e))
    except Exception:
        logger.exception("Drug interaction check failed")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The medication check failed. Please try again.")
    return DrugInteractionResponse(
        interactions=result["interactions"], pregnancy_risk_drugs=result["pregnancy_risk_drugs"],
        kidney_risk_drugs=result["kidney_risk_drugs"], liver_risk_drugs=result["liver_risk_drugs"],
        plain_language_summary=result["plain_language_summary"],
        alternative_suggestions=[{"replace": s["replace"], "with": s["with"], "reason": s["reason"]} for s in result["alternative_suggestions"]],
        disclaimer=result["disclaimer"])
