"""Aggregates every v1 sub-router."""
from fastapi import APIRouter

from app.api.v1 import admin, analytics, auth, billing, clinical, imaging, instruments, lab, org, patients, platform, privacy, public, ranges, reports, screening, vitals

api_router = APIRouter()
for r in (auth.router, patients.router, vitals.router, lab.router, imaging.router, reports.router,
          clinical.router, screening.router, analytics.router, admin.router, org.router, platform.router, public.router, ranges.router, billing.router, instruments.router, privacy.router):
    api_router.include_router(r)
