"""Secure file handling, PDF validation, upload isolation, and artifact cleanup utilities."""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
from fastapi import HTTPException, UploadFile, status

from app.config import get_settings


SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
ALLOWED_PDF_CONTENT_TYPES = {
    "",
    "application/pdf",
    "application/x-pdf",
    "application/acrobat",
    "applications/vnd.pdf",
    "text/pdf",
    "text/x-pdf",
    "application/octet-stream",
}
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tiff", ".tif"}


def validate_job_id(job_id: str) -> str:
    """Validate job_id contains only safe characters to prevent path traversal."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", job_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid job_id format.",
        )
    return job_id


def sanitize_filename(filename: str | None, default_name: str = "document.pdf") -> str:
    """Normalize and sanitize a user-supplied filename, stripping any path components."""
    raw = (filename or "").strip()
    if not raw:
        return default_name
    base = Path(raw.replace("\\", "/")).name
    normalized = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode("ascii")
    cleaned = SAFE_FILENAME_RE.sub("_", normalized).strip("._")
    if not cleaned:
        return default_name
    return cleaned[:180]


def ensure_within_directory(base_dir: Path, target_path: Path) -> Path:
    """Ensure target_path resolves strictly inside base_dir."""
    resolved_base = base_dir.resolve()
    resolved_target = target_path.resolve()
    try:
        resolved_target.relative_to(resolved_base)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file path outside workspace boundary.",
        ) from exc
    return resolved_target


def get_job_upload_dir(job_id: str) -> Path:
    validate_job_id(job_id)
    base = get_settings().upload_path
    job_dir = ensure_within_directory(base, base / job_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    return job_dir


def get_job_generated_dir(job_id: str) -> Path:
    validate_job_id(job_id)
    base = get_settings().generated_path
    job_dir = ensure_within_directory(base, base / job_id)
    job_dir.mkdir(parents=True, exist_ok=True)
    return job_dir


def get_job_images_dir(job_id: str) -> Path:
    img_dir = get_job_generated_dir(job_id) / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    return img_dir


def get_job_temp_dir(job_id: str) -> Path:
    tmp_dir = get_job_generated_dir(job_id) / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    return tmp_dir


async def save_and_validate_pdf(upload_file: UploadFile, job_id: str) -> tuple[Path, int, str]:
    """Stream-save an uploaded PDF into an isolated job directory and validate format, size, and integrity."""
    settings = get_settings()
    original_name = sanitize_filename(upload_file.filename, default_name="uploaded.pdf")
    if not original_name.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF (.pdf) files are accepted.",
        )

    content_type = (upload_file.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_PDF_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported content type '{content_type}'. Expected application/pdf.",
        )

    job_dir = get_job_upload_dir(job_id)
    dest_path = ensure_within_directory(job_dir, job_dir / original_name)

    max_bytes = settings.max_upload_size_bytes
    total_bytes = 0
    chunk_size = 1024 * 1024  # 1 MB chunks
    first_chunk = b""

    try:
        with dest_path.open("wb") as out_file:
            while True:
                chunk = await upload_file.read(chunk_size)
                if not chunk:
                    break
                if total_bytes == 0:
                    first_chunk = chunk[:1024]
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
                    )
                out_file.write(chunk)
    except HTTPException:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to store uploaded file.",
        ) from exc

    if total_bytes == 0:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded PDF file is empty.",
        )

    if b"%PDF-" not in first_chunk:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF signature. The file does not appear to be a valid PDF.",
        )

    # Validate readable PDF structure with PyMuPDF
    try:
        with fitz.open(str(dest_path)) as doc:
            if doc.is_encrypted:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Password-protected or encrypted PDFs are not supported without decryption.",
                )
            if doc.page_count < 1:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Uploaded PDF contains zero pages.",
                )
    except HTTPException:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Corrupt or unreadable PDF file.",
        ) from exc

    return dest_path, total_bytes, original_name


def write_json_atomic(path: Path, payload: Any) -> Path:
    """Atomically write JSON data to disk with UTF-8 encoding."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(path)
    return path


def read_json_file(path: str | Path | None) -> dict[str, Any]:
    """Read a JSON file from disk, raising FileNotFoundError if absent."""
    if not path:
        raise FileNotFoundError("Artifact path is not set.")
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Artifact file not found: {p.name}")
    return json.loads(p.read_text(encoding="utf-8"))


def cleanup_job_temp_files(job_id: str) -> list[str]:
    """Delete temporary scratch files for a job while preserving deliverables."""
    tmp_dir = get_job_generated_dir(job_id) / "tmp"
    removed: list[str] = []
    if tmp_dir.exists():
        for entry in tmp_dir.iterdir():
            removed.append(entry.name)
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
    return removed
