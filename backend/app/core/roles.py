"""Role groups used by route guards. No 'doctor' role in v2 — the AI assists the people who
actually run diagnostics (technicians, nurses, reception); humans review and approve its work."""
from app.models.user import UserRole as R

ADMIN = (R.ADMIN,)
STAFF = (R.ADMIN, R.NURSE, R.RECEPTION, R.LAB_TECH, R.RADIOLOGY_TECH)
CAN_ORDER = (R.ADMIN, R.RECEPTION, R.NURSE, R.LAB_TECH, R.RADIOLOGY_TECH)
LAB = (R.ADMIN, R.LAB_TECH)
RADIOLOGY = (R.ADMIN, R.RADIOLOGY_TECH)
VITALS_WRITERS = (R.ADMIN, R.NURSE, R.PATIENT)
# Roles the public /auth/register endpoint may create: patients only.
SELF_REGISTERABLE = (R.PATIENT,)
# Roles an admin may create for staff.
STAFF_CREATABLE = (R.NURSE, R.RECEPTION, R.LAB_TECH, R.RADIOLOGY_TECH, R.ADMIN)
