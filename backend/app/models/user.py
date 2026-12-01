"""
User model — every login (admin, doctor, patient) is a row here.
Role drives RBAC checks throughout the API (see core/deps.py).
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import Enum, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.db.base_class import Base


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    DOCTOR = "doctor"          # legacy: kept only because Postgres cannot drop enum labels. Not used in v2.
    NURSE = "nurse"
    LAB_TECH = "lab_tech"
    RADIOLOGY_TECH = "radiology_tech"
    RECEPTION = "reception"
    PATIENT = "patient"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        # values_callable: store the lowercase VALUES ("patient") — matching the DB enum labels the migrations create —
        # instead of SQLAlchemy's default of the member NAMES ("PATIENT").
        Enum(UserRole, name="user_role", values_callable=lambda e: [m.value for m in e]),
        nullable=False, default=UserRole.PATIENT)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # --- account security ---
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(nullable=True)
    must_change_password: Mapped[bool] = mapped_column(default=False, server_default="false")
    # --- tenancy, verification, MFA, notifications ---
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"), index=True, nullable=False)
    is_platform_admin: Mapped[bool] = mapped_column(default=False, server_default="false")
    email_verified_at: Mapped[datetime | None] = mapped_column(nullable=True)
    mfa_enabled: Mapped[bool] = mapped_column(default=False, server_default="false")
    mfa_secret_enc: Mapped[str | None] = mapped_column(String(400), nullable=True)
    mfa_recovery: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    mfa_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    notify_email: Mapped[bool] = mapped_column(default=False, server_default="false")
    notify_sms: Mapped[bool] = mapped_column(default=False, server_default="false")
    notify_whatsapp: Mapped[bool] = mapped_column(default=False, server_default="false")

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None

    @property
    def mfa_setup_required(self) -> bool:
        from app.core.config import settings
        return bool(settings.REQUIRE_MFA_STAFF and self.role != UserRole.PATIENT and not self.mfa_enabled)
