"""
MediTwin AI backend entrypoint.
Run locally with: uvicorn app.main:app --reload
"""
import logging

from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import text
from fastapi.middleware.cors import CORSMiddleware

import app.db.base  # noqa: F401  (registers every model so foreign keys resolve)
from app.api.v1.router import api_router
from app.core.config import settings

_DEFAULT_SECRETS = {"change-me-in-.env-never-commit-this", "replace-with-a-long-random-string-never-commit-real-value", "test-secret"}

if settings.ENVIRONMENT == "production" and (settings.JWT_SECRET_KEY in _DEFAULT_SECRETS or len(settings.JWT_SECRET_KEY) < 32):
    raise RuntimeError("Refusing to start in production: set JWT_SECRET_KEY to a random string of at least 32 characters.")

if settings.SENTRY_DSN:
    # Error tracking. No personal data is attached to events (send_default_pii is off); request bodies are not captured.
    import sentry_sdk
    sentry_sdk.init(dsn=settings.SENTRY_DSN, environment=settings.ENVIRONMENT, send_default_pii=False, traces_sample_rate=0.0, max_request_body_size="never")
    logging.getLogger(__name__).info("Sentry error tracking is on")

if settings.ENVIRONMENT == "production":
    from cryptography.fernet import Fernet
    problems = []
    try:
        Fernet(settings.FILE_ENCRYPTION_KEY.encode())
    except Exception:
        problems.append("FILE_ENCRYPTION_KEY must be set to a valid key (python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\")")
    if not settings.PUBLIC_BASE_URL.startswith("https://"):
        problems.append("PUBLIC_BASE_URL must be an https:// address")
    if any("localhost" in o or "127.0.0.1" in o for o in settings.CORS_ORIGINS):
        problems.append("CORS_ORIGINS must not contain localhost")
    if settings.SQL_ECHO:
        problems.append("SQL_ECHO must be off")
    if problems:
        raise RuntimeError("Refusing to start in production: " + "; ".join(problems))

app = FastAPI(
    title=settings.PROJECT_NAME, version="2.0.0",
    docs_url=None if settings.ENVIRONMENT == "production" else "/api/docs",
    redoc_url=None, openapi_url=None if settings.ENVIRONMENT == "production" else "/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_credentials=False,   # tokens travel in the Authorization header, not cookies
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if not request.url.path.startswith("/api/v1/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    if settings.ENVIRONMENT == "production":
        resp.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
    return resp


app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health/ready", tags=["health"])
async def readiness() -> dict[str, str]:
    """For uptime monitors and load balancers: 200 only when the database answers."""
    from app.db.session import AsyncSessionLocal
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("select 1"))
    except Exception:
        raise HTTPException(503, "database unavailable")
    return {"status": "ready"}


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    return {"status": "ok", "service": settings.PROJECT_NAME}
