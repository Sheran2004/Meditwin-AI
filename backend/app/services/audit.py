"""One-liner helper so every sensitive read/write leaves a row in audit_logs."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog


def audit(db: AsyncSession, user, action: str, resource: str, resource_id=None) -> None:
    db.add(AuditLog(user_id=getattr(user, "id", None), organization_id=getattr(user, "organization_id", None), action=action[:100], resource=resource[:100],
                    resource_id=str(resource_id)[:100] if resource_id is not None else None))   # the column holds 100 characters
