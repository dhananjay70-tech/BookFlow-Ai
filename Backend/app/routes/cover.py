"""Book cover generation, preview, and user replacement routes."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database import get_db, get_session_factory
from app.models.job import Job, JobStatus, WorkflowStage, job_event_bus
from app.routes.jobs import get_job_or_404
from app.schemas.book import BookMetadata, CoverRequest, CoverResponse
from app.services.cover_generator import CoverGenerator
from app.utils.file_handler import ALLOWED_IMAGE_EXTENSIONS, read_json_file, sanitize_filename

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["cover"])


def execute_cover_stage(job_id: str, request: CoverRequest | None = None) -> CoverResponse:
    """Generate a professional cover image using Pillow and record timing/checkpoints."""
    req = request or CoverRequest()
    SessionFactory = get_session_factory()

    with SessionFactory() as db:
        job = get_job_or_404(db, job_id)
        if not req.force and job.has_checkpoint("cover") and job.cover_path and Path(job.cover_path).exists():
            # Return existing cover if already generated/uploaded and not forced
            from PIL import Image

            with Image.open(job.cover_path) as im:
                w, h = im.size
                fmt = im.format or "JPEG"
            dur = float((job.stage_timings or {}).get("cover_generation", {}).get("duration_seconds", 0.0))
            return CoverResponse(
                job_id=job.job_id,
                status=job.status,
                current_stage=job.current_stage,
                progress=round(float(job.progress), 2),
                cover_path=job.cover_path,
                width=w,
                height=h,
                format=fmt,
                file_size_bytes=Path(job.cover_path).stat().st_size,
                theme=(job.checkpoints or {}).get("cover", {}).get("details", {}).get("theme", req.theme),
                cover_generation_time_seconds=dur,
                replaced_by_user=bool(
                    (job.checkpoints or {}).get("cover", {}).get("details", {}).get("replaced_by_user", False)
                ),
            )

        title = req.title
        subtitle = req.subtitle
        author = req.author
        if job.metadata_path and Path(job.metadata_path).exists():
            meta = BookMetadata.model_validate(read_json_file(job.metadata_path))
            title = title or meta.title
            subtitle = subtitle if subtitle is not None else meta.subtitle
            author = author if author is not None else meta.author
        elif job.analysis_path and Path(job.analysis_path).exists():
            analysis = read_json_file(job.analysis_path)
            v_info = analysis.get("verified_document_info", {})
            title = title or v_info.get("title") or Path(job.original_filename).stem
            author = author if author is not None else v_info.get("author")
        else:
            title = title or Path(job.original_filename).stem

        job.status = JobStatus.RUNNING.value
        job.current_stage = WorkflowStage.GENERATING_COVER.value
        job.progress = 68.0
        db.commit()
        job_event_bus.publish(
            job_id,
            "stage_started",
            {"status": job.status, "current_stage": job.current_stage, "progress": job.progress, "stage": "cover"},
        )

    generator = CoverGenerator()
    t0 = time.perf_counter()
    info = generator.generate_cover(
        job_id=job_id,
        title=title,
        subtitle=subtitle,
        author=author,
        theme=req.theme,
        accent_color=req.accent_color,
    )
    duration = round(max(0.0, time.perf_counter() - t0), 4)

    with SessionFactory() as db:
        job = get_job_or_404(db, job_id)
        job.cover_path = info["cover_path"]
        job.status = JobStatus.PENDING.value
        job.current_stage = WorkflowStage.COVER_READY.value
        job.progress = 72.0
        job.mark_checkpoint("cover", details={"theme": req.theme, "replaced_by_user": False})
        job.record_stage_timing("cover_generation", duration, meta={"theme": req.theme})
        db.commit()

    job_event_bus.publish(
        job_id,
        "stage_completed",
        {
            "status": JobStatus.PENDING.value,
            "current_stage": WorkflowStage.COVER_READY.value,
            "progress": 72.0,
            "stage": "cover",
            "duration_seconds": duration,
        },
    )

    return CoverResponse(
        job_id=job_id,
        status=JobStatus.PENDING.value,
        current_stage=WorkflowStage.COVER_READY.value,
        progress=72.0,
        cover_path=info["cover_path"],
        width=info["width"],
        height=info["height"],
        format=info["format"],
        file_size_bytes=info["file_size_bytes"],
        theme=info["theme"],
        cover_generation_time_seconds=duration,
        replaced_by_user=False,
    )


@router.post("/cover/{job_id}", response_model=CoverResponse)
async def generate_cover_endpoint(
    job_id: str,
    payload: CoverRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> CoverResponse:
    """Generate a Kindle-ready cover image using Pillow."""
    get_job_or_404(db, job_id)
    return await run_in_threadpool(execute_cover_stage, job_id, payload)


@router.get("/cover/{job_id}")
def get_cover_preview(job_id: str, db: Session = Depends(get_db)) -> FileResponse:
    """Serve the generated or uploaded cover image so the user can review it."""
    job = get_job_or_404(db, job_id)
    if not job.cover_path or not Path(job.cover_path).exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cover image has not been generated for this job yet.",
        )
    return FileResponse(path=job.cover_path, media_type="image/jpeg", filename=f"{job_id}_cover.jpg")


@router.post("/cover/{job_id}/upload", response_model=CoverResponse)
async def replace_cover_endpoint(
    job_id: str,
    file: UploadFile = File(..., description="Replacement cover image (JPEG, PNG, TIFF, WebP)"),
    db: Session = Depends(get_db),
) -> CoverResponse:
    """Allow the user to replace the generated cover with a custom image."""
    job = get_job_or_404(db, job_id)
    safe_name = sanitize_filename(file.filename, default_name="cover.jpg")
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported cover image extension '{ext}'. Allowed: JPEG, PNG, WebP, TIFF.",
        )

    raw_bytes = await file.read()
    if len(raw_bytes) > 50 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Cover image exceeds KDP's 50 MB limit.",
        )

    t0 = time.perf_counter()
    try:
        info = CoverGenerator().store_custom_cover(job_id=job_id, raw_bytes=raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid cover image: {exc}") from exc

    duration = round(max(0.0, time.perf_counter() - t0), 4)
    job.cover_path = info["cover_path"]
    job.current_stage = WorkflowStage.COVER_READY.value
    job.mark_checkpoint("cover", details={"theme": "custom", "replaced_by_user": True})
    job.record_stage_timing("cover_generation", duration, meta={"theme": "custom", "replaced_by_user": True})
    db.commit()

    return CoverResponse(
        job_id=job.job_id,
        status=job.status,
        current_stage=job.current_stage,
        progress=round(float(job.progress), 2),
        cover_path=info["cover_path"],
        width=info["width"],
        height=info["height"],
        format=info["format"],
        file_size_bytes=info["file_size_bytes"],
        theme="custom",
        cover_generation_time_seconds=duration,
        replaced_by_user=True,
    )
