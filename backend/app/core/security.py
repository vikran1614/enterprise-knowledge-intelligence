"""Password hashing (bcrypt), JWT access/refresh tokens, and file-type sniffing."""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bcrypt
import jwt

from app.config import get_settings

settings = get_settings()

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".pptx", ".txt", ".csv"}

EXTENSION_MIME_MAP = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".txt": "text/plain",
    ".csv": "text/csv",
}


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt with a random salt."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against its stored bcrypt hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def hash_token(token: str) -> str:
    """Hash a refresh token using SHA-256 before persisting."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(user_id: uuid.UUID, role: str, email: str) -> str:
    """Issue a signed JWT access token."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "email": email,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(user_id: uuid.UUID) -> tuple[str, datetime]:
    """Issue a signed JWT refresh token and return (token, expires_at)."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload = {
        "sub": str(user_id),
        "type": "refresh",
        "jti": secrets.token_hex(16),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, expires_at


def decode_token(token: str, expected_type: str = "access") -> dict:
    """Decode and validate a JWT token's signature, expiry, and type claim."""
    payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    if payload.get("type") != expected_type:
        raise jwt.InvalidTokenError(f"Expected {expected_type} token")
    return payload


def sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 digest for uploaded file content."""
    return hashlib.sha256(data).hexdigest()


def sniff_and_validate_file(filename: str, data: bytes) -> tuple[str, str]:
    """Validate file extension, size, and magic bytes.

    Returns (normalized_ext, mime_type). Raises ValueError on invalid/spoofed files.
    """
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"
        )
    if not data:
        raise ValueError("Uploaded file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise ValueError(f"File exceeds maximum size of {settings.MAX_UPLOAD_SIZE_MB} MB.")

    # Magic-byte sniffing prevents disguised executables/spoofed uploads
    if ext == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("File content does not match PDF signature (%PDF-).")
    elif ext in {".docx", ".pptx"}:
        if not data.startswith(b"PK\x03\x04"):
            raise ValueError(f"File content does not match valid Office ZIP signature for {ext}.")
    elif ext in {".txt", ".csv"}:
        if b"\x00" in data[:1024]:
            raise ValueError(f"Binary bytes detected in text file {ext}.")
        try:
            data[:4096].decode("utf-8")
        except UnicodeDecodeError:
            try:
                data[:4096].decode("latin-1")
            except UnicodeDecodeError as exc:
                raise ValueError(f"Unreadable text encoding in {ext}.") from exc

    return ext, EXTENSION_MIME_MAP[ext]
