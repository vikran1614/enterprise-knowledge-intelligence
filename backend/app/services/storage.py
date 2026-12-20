"""Local disk file storage manager organized by document ID and version."""

import re
import uuid
from pathlib import Path

from app.config import get_settings

settings = get_settings()

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(filename: str) -> str:
    """Strip path traversal characters and sanitize filename."""
    base = Path(filename).name
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned or "document.bin"


def save_document_file(doc_id: uuid.UUID, version: int, filename: str, data: bytes) -> str:
    """Persist uploaded bytes and return the absolute storage path."""
    target_dir = Path(settings.UPLOAD_DIR) / str(doc_id) / f"v{version}"
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(filename)
    path = target_dir / safe_name
    path.write_bytes(data)
    return str(path)


def read_document_file(storage_path: str) -> bytes:
    """Read persisted file bytes."""
    return Path(storage_path).read_bytes()


def delete_document_storage(doc_id: uuid.UUID) -> None:
    """Remove all stored files for a document."""
    import shutil

    target_dir = Path(settings.UPLOAD_DIR) / str(doc_id)
    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)
