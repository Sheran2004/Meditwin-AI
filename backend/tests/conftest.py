"""
Integration-test fixtures. They run against a REAL PostgreSQL database (not mocks):
    export DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/meditwin_test
    export JWT_SECRET_KEY=test-secret
    alembic upgrade head && pytest -q
"""
import asyncio
import io
import os
import uuid

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("JWT_SECRET_KEY", "test-secret")
os.environ.setdefault("ENVIRONMENT", "test")

from app.core import rate_limit  # noqa: E402
from app.core.config import settings  # noqa: E402


def _refuse_real_database() -> None:
    """The suite creates hundreds of users and edits ranges. Running it on your real database pollutes it."""
    from sqlalchemy.engine import make_url
    name = make_url(settings.DATABASE_URL).database or ""
    if "test" not in name.lower() and os.environ.get("MEDITWIN_ALLOW_ANY_DB") != "1":
        pytest.exit(f"REFUSING TO RUN: '{name}' does not look like a test database. Create one (for example meditwin_test), point "
                    "DATABASE_URL at it, run 'alembic upgrade head' there, then run pytest again.", returncode=3)


_refuse_real_database()
# Tests must not depend on whatever keys are in your .env: no real AI, SMS, WhatsApp or e-mail calls, ever.
for _name in ("GROQ_API_KEY", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER", "TWILIO_WHATSAPP_FROM", "SMTP_HOST", "SMTP_FROM", "SENTRY_DSN"):
    setattr(settings, _name, "")
settings.REQUIRE_EMAIL_VERIFICATION = False
settings.REQUIRE_MFA_STAFF = False
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402

PW = "Str0ng-Passw0rd!"


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
def _clean_catalogue_state():
    """Range edits and custom tests persist in the database; start each run from the built-in defaults so runs can be repeated."""
    run_sql("DELETE FROM analyte_history")
    run_sql("DELETE FROM analyte_overrides")
    run_sql("DELETE FROM service_prices")
    run_sql("UPDATE organizations SET tax_pct = 0, tax_label = NULL, tax_registration = NULL")


@pytest.fixture(autouse=True)
def _reset_limits():
    rate_limit.reset_all()


def _email(prefix="u"):
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


async def _insert_user(role: UserRole, email: str, name: str, platform: bool = False, slug: str = "default"):
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.models.org import Organization
    engine = create_async_engine(settings.DATABASE_URL)
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        org_id = (await db.execute(select(Organization.id).where(Organization.slug == slug))).scalar_one()
        db.add(User(email=email, password_hash=hash_password(PW), full_name=name, role=role, organization_id=org_id, is_platform_admin=platform))
        await db.commit()
    await engine.dispose()


def login(client, email, password=PW):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def hdr(tokens) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture(scope="session")
def admin(client):
    email = _email("admin")
    asyncio.run(_insert_user(UserRole.ADMIN, email, "Test Admin", platform=True))
    return hdr(login(client, email))


@pytest.fixture(scope="session")
def staff(client, admin):
    """One logged-in account per staff role (created by the admin, password changed at first login)."""
    out = {}
    for role in ("nurse", "reception", "lab_tech", "radiology_tech"):
        email = _email(role)
        r = client.post("/api/v1/admin/users", json={"email": email, "full_name": f"Test {role}", "role": role}, headers=admin)
        assert r.status_code == 201, r.text
        temp = r.json()["temporary_password"]
        t = login(client, email, temp)
        assert t["must_change_password"] is True
        r = client.post("/api/v1/auth/change-password", json={"current_password": temp, "new_password": PW}, headers=hdr(t))
        assert r.status_code == 204, r.text
        out[role] = hdr(login(client, email))
    return out


@pytest.fixture()
def patient(client, staff):
    """A registered patient (by reception, with verbal AI consent) and their own login headers."""
    email = _email("patient")
    r = client.post("/api/v1/patients/register", headers=staff["reception"], json={
        "email": email, "full_name": "Asha Verma", "date_of_birth": "1985-03-10", "gender": "female",
        "ai_consent": True, "consent_method": "verbal", "emergency_contact_name": "Ravi", "emergency_contact_phone": "+919876543210"})
    assert r.status_code == 201, r.text
    body = r.json()
    t = login(client, email, body["temporary_password"])
    client.post("/api/v1/auth/change-password", json={"current_password": body["temporary_password"], "new_password": PW}, headers=hdr(t))
    return {"id": body["patient"]["id"], "email": email, "h": hdr(login(client, email))}


def make_pdf(text: str) -> bytes:
    import fitz
    doc = fitz.open()
    doc.new_page().insert_text((40, 60), text, fontsize=10)
    return doc.tobytes()


def synthetic_xray(size=768, blur=0.0, brightness=1.0):
    """A synthetic radiograph-like image (dark background, bright textured 'bones'); good enough to test the QC maths."""
    import numpy as np
    from PIL import Image, ImageFilter
    rng = np.random.default_rng(0)
    yy, xx = np.mgrid[0:size, 0:size] / size
    img = 0.15 + 0.5 * np.exp(-(((xx - 0.5) / 0.35) ** 2 + ((yy - 0.5) / 0.45) ** 2))
    for k in range(8):
        img += 0.25 * np.exp(-(((yy - (0.15 + 0.1 * k)) / 0.012) ** 2)) * (np.abs(xx - 0.5) < 0.3)
    img += rng.normal(0, 0.03, img.shape)
    im = Image.fromarray((np.clip(img * brightness, 0, 1) * 255).astype("uint8"))
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


async def _sql(sql: str):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    engine = create_async_engine(settings.DATABASE_URL)
    async with engine.begin() as conn:
        await conn.execute(text(sql))
    await engine.dispose()


def run_sql(sql: str):
    asyncio.run(_sql(sql))
