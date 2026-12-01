"""
Creates (or promotes) the first admin account directly in the database. Admins cannot self-register.
The password must satisfy the same policy as everywhere else (10+ chars, upper, lower, digit).

Usage (inside the backend container or venv):
    python -m app.seed_admin admin@hospital.org "Admin Name" "Str0ng-Passw0rd" [lab-slug] [--platform]
  lab-slug defaults to "default". --platform makes the account a platform administrator (can create other labs).
Docker:
    docker compose exec backend python -m app.seed_admin admin@hospital.org "Admin Name" "Str0ng-Passw0rd"
"""
import asyncio
import sys

from datetime import datetime

from sqlalchemy import select

from app.models.org import Organization
from app.core.security import hash_password, password_problems
from app.db.session import AsyncSessionLocal
from app.models.user import User, UserRole
from app.services.auth_service import get_user_by_email


async def seed_admin(email: str, full_name: str, password: str, org_slug: str = "default", platform: bool = False) -> None:
    problems = password_problems(password, email)
    if problems:
        print("Password too weak. It needs: " + ", ".join(problems))
        sys.exit(2)
    email = email.strip().lower()
    async with AsyncSessionLocal() as db:
        org = (await db.execute(select(Organization).where(Organization.slug == org_slug))).scalar_one_or_none()
        if org is None:
            org = Organization(name=org_slug.replace("-", " ").title(), slug=org_slug)
            db.add(org)
            await db.flush()
        existing = await get_user_by_email(db, email)
        if existing is not None:
            existing.role, existing.is_active, existing.organization_id = UserRole.ADMIN, True, org.id
            existing.is_platform_admin = existing.is_platform_admin or platform
            existing.password_hash, existing.must_change_password = hash_password(password), False
            existing.failed_login_count, existing.locked_until = 0, None
            await db.commit()
            print(f"Existing account {email} is now an admin (password updated).")
            return
        db.add(User(email=email, password_hash=hash_password(password), full_name=full_name, role=UserRole.ADMIN, organization_id=org.id,
                    is_platform_admin=platform, email_verified_at=datetime.utcnow()))
        await db.commit()
        print(f"Admin account created: {email}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--platform"]
    if len(args) not in (3, 4):
        print('Usage: python -m app.seed_admin <email> "<full name>" "<password>" [lab-slug] [--platform]')
        sys.exit(1)
    asyncio.run(seed_admin(args[0], args[1], args[2], args[3] if len(args) == 4 else "default", "--platform" in sys.argv))
