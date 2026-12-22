"""Files the user has put in data/uploads, the only ones Claude can send."""

from __future__ import annotations

import hashlib
from pathlib import Path

from config import settings

ALLOWED = {".pdf", ".doc", ".docx", ".txt", ".png", ".jpg", ".jpeg"}
MAX_BYTES = 10 * 1024 * 1024


def list_uploads() -> list[str]:
    folder = settings.UPLOADS_DIR
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if p.is_file() and p.suffix.lower() in ALLOWED)


def find_upload(name: str) -> Path:
    """Return the path of an uploaded file. Raises ValueError with help for the user."""
    if name not in list_uploads():
        available = ", ".join(list_uploads()) or "none yet"
        raise ValueError(f"'{name}' is not in {settings.UPLOADS_DIR}. Files there: {available}.")
    path = settings.UPLOADS_DIR / name
    if path.resolve().parent != settings.UPLOADS_DIR.resolve():
        raise ValueError(f"'{name}' is a link to another place. Copy the file itself.")
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"'{name}' is larger than 10 MB.")
    return path


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
