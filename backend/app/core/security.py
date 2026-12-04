"""Shared security helpers: optional API key, upload validation, safe filenames."""
import re
import secrets
from pathlib import Path
from typing import Optional, Tuple
from fastapi import Header, HTTPException, UploadFile, status
from app.core.config import settings

_CHUNK = 1024 * 1024


async def require_api_key(x_api_key: Optional[str] = Header(None, alias="X-API-Key")) -> None:
    """Dependency enforcing X-API-Key only when settings.API_KEY is configured."""
    if not settings.API_KEY:
        return
    if not x_api_key or not secrets.compare_digest(x_api_key, settings.API_KEY):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing API key.")


def safe_filename(name: Optional[str], default: str = "upload") -> str:
    """Strips directories and unsafe characters so a filename can never escape its folder."""
    base = Path((name or default).replace("\\", "/")).name
    base = re.sub(r"[^\w.\- ]", "_", base).strip(" .")
    return (base or default)[:200]


def allowed_extensions() -> set:
    return {e.strip().lower() for e in settings.ALLOWED_UPLOAD_EXTENSIONS.split(",") if e.strip()}


async def read_validated_upload(file: UploadFile) -> Tuple[str, bytes]:
    """Validates extension and size (streaming, so oversized bodies are rejected early).
    Returns (sanitized filename, content)."""
    filename = safe_filename(file.filename)
    ext = Path(filename).suffix.lower()
    if ext not in allowed_extensions():
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"File type '{ext or 'unknown'}' is not supported."
        )
    limit = settings.MAX_FILE_SIZE_MB * 1024 * 1024
    buf = bytearray()
    while True:
        part = await file.read(_CHUNK)
        if not part:
            break
        buf.extend(part)
        if len(buf) > limit:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds the {settings.MAX_FILE_SIZE_MB} MB limit."
            )
    return filename, bytes(buf)
