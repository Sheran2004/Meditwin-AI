"""
Encrypted file storage for medical files (reports, images) + content validation.

* Files are encrypted at rest with Fernet (AES-128-CBC + HMAC). The key comes from
  FILE_ENCRYPTION_KEY, or is derived from JWT_SECRET_KEY if unset (set it explicitly in production).
* Files are never served as static files. They are returned only through authenticated, role-checked,
  audit-logged API endpoints.
* File type is decided from the actual bytes ("magic numbers"), never from the client's filename or
  Content-Type header.
"""
import base64
import hashlib
import uuid
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

STORAGE_ROOT = Path(__file__).parent.parent / "storage"
STORAGE_ROOT.mkdir(parents=True, exist_ok=True)


def _fernet() -> Fernet:
    key = settings.FILE_ENCRYPTION_KEY
    if not key:
        key = base64.urlsafe_b64encode(hashlib.sha256(("files:" + settings.JWT_SECRET_KEY).encode()).digest()).decode()
    return Fernet(key.encode() if isinstance(key, str) else key)


def detect_file_kind(data: bytes) -> str | None:
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if len(data) > 132 and data[128:132] == b"DICM":
        return "dicom"
    return None


CONTENT_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg", "dicom": "application/dicom"}


def save_encrypted(subdir: str, data: bytes) -> str:
    d = STORAGE_ROOT / subdir
    d.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.enc"
    (d / name).write_bytes(_fernet().encrypt(data))
    return f"{subdir}/{name}"


def load_decrypted(rel_path: str) -> bytes:
    """
    Returns the decrypted bytes. Raises FileNotFoundError (one clear case for callers) if the file is missing,
    the path is outside the storage folder, or the file is not one of ours (e.g. a plain, unencrypted file left
    by v1 of the app, or the encryption key was changed).
    """
    p = (STORAGE_ROOT / rel_path.lstrip("/\\")).resolve()
    if STORAGE_ROOT.resolve() not in p.parents:      # path traversal guard
        raise FileNotFoundError("The stored file is no longer available.")
    try:
        return _fernet().decrypt(p.read_bytes())
    except (FileNotFoundError, InvalidToken):
        raise FileNotFoundError("The stored file is no longer available.")


def delete_file(rel_path: str | None) -> bool:
    """Removes a stored file. Refuses paths outside the storage folder. Returns True if a file was removed."""
    if not rel_path:
        return False
    p = (STORAGE_ROOT / rel_path.lstrip("/\\")).resolve()
    if STORAGE_ROOT.resolve() not in p.parents:
        return False
    try:
        p.unlink()
        return True
    except FileNotFoundError:
        return False
