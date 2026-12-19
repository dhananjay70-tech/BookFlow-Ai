"""EPUB generation and book download routes."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database import get_db, get_session_factory
from app.models.job import Job, JobStatus, WorkflowStage, job_event_bus
from app.routes.jobs import get_job_or_404
from app.schemas.book import BookMetadata, EpubRequest, EpubResponse, ValidationResponse
from app.services.epub_generator import EpubGenerator
from app.services.epub_validator import EpubValidator
from app.utils.file_handler import get_job_generated_dir, read_json_file, sanitize_filename, write_json_atomic

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["epub"])


def execute_epub_stage(job_id: str, request: EpubRequest | None = None) -> EpubResponse:
    """Build valid EPUB 3 from analyzed chapters, images, metadata, and cover."""
    req = request or EpubRequest()
    SessionFactory = get_session_factory()

    with SessionFactory() as db:
        job = get_job_or_404(db, job_id)
        if not job.analysis_path or not Path(job.analysis_path).exists():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Document analysis not found. Run POST /api/extract/{job_id} first.",
            )

        if (
            not req.force
            and job.has_checkpoint("epub")
            and job.generated_epub_path
            and Path(job.generated_epub_path).exists()
        ):
            details = (job.checkpoints or {}).get("epub", {}).get("details", {})
            dur = float((job.stage_timings or {}).get("epub_generation", {}).get("duration_seconds", 0.0))
            return EpubResponse(
                job_id=job.job_id,
                status=job.status,
                current_stage=job.current_stage,
                progress=round(float(job.progress), 2),
                generated_epub_path=job.generated_epub_path,
                file_size_bytes=Path(job.generated_epub_path).stat().st_size,
                chapter_count=int(details.get("chapter_count", 0)),
                image_count=int(details.get("image_count", 0)),
                has_cover=bool(details.get("has_cover", False)),
                epub_generation_time_seconds=dur,
                resumed_from_checkpoint=True,
            )

        analysis_path = job.analysis_path
        metadata_path = job.metadata_path
        cover_path = job.cover_path
        original_filename = job.original_filename

        job.status = JobStatus.RUNNING.value
        job.current_stage = WorkflowStage.GENERATING_EPUB.value
        job.progress = 76.0
        db.commit()
        job_event_bus.publish(
            job_id,
            "stage_started",
            {"status": job.status, "current_stage": job.current_stage, "progress": job.progress, "stage": "epub"},
        )

    analysis = read_json_file(analysis_path)
    if metadata_path and Path(metadata_path).exists():
        metadata = BookMetadata.model_validate(read_json_file(metadata_path))
    else:
        v_info = analysis.get("verified_document_info", {})
        metadata = BookMetadata(
            title=v_info.get("title") or Path(original_filename).stem,
            description="Converted from uploaded PDF manuscript.",
            author=v_info.get("author"),
            language=analysis.get("detected_language") or "en",
            generation_mode="verified_only",
        )

    try:
        t0 = time.perf_counter()
        result = EpubGenerator().generate_epub(
            job_id=job_id,
            analysis=analysis,
            metadata=metadata,
            cover_path=cover_path,
            options=req,
        )
        duration = round(max(0.0, time.perf_counter() - t0), 4)

        with SessionFactory() as db:
            job = get_job_or_404(db, job_id)
            job.generated_epub_path = result["generated_epub_path"]
            job.status = JobStatus.PENDING.value
            job.current_stage = WorkflowStage.EPUB_READY.value
            job.progress = 82.0
            job.mark_checkpoint(
                "epub",
                details={
                    "chapter_count": result["chapter_count"],
                    "image_count": result["image_count"],
                    "has_cover": result["has_cover"],
                },
            )
            job.record_stage_timing("epub_generation", duration)
            db.commit()

        job_event_bus.publish(
            job_id,
            "stage_completed",
            {
                "status": JobStatus.PENDING.value,
                "current_stage": WorkflowStage.EPUB_READY.value,
                "progress": 82.0,
                "stage": "epub",
                "duration_seconds": duration,
            },
        )
        return EpubResponse(
            job_id=job_id,
            status=JobStatus.PENDING.value,
            current_stage=WorkflowStage.EPUB_READY.value,
            progress=82.0,
            generated_epub_path=result["generated_epub_path"],
            file_size_bytes=result["file_size_bytes"],
            chapter_count=result["chapter_count"],
            image_count=result["image_count"],
            has_cover=result["has_cover"],
            epub_generation_time_seconds=duration,
            resumed_from_checkpoint=False,
        )
    except Exception as exc:
        logger.exception("EPUB generation failed", extra={"job_id": job_id})
        with SessionFactory() as db:
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if job:
                job.status = JobStatus.FAILED.value
                job.current_stage = WorkflowStage.FAILED.value
                job.error_message = f"EPUB generation failed: {exc}"
                db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"EPUB generation failed: {exc}",
        ) from exc


@router.post("/epub/{job_id}", response_model=EpubResponse)
async def generate_epub_endpoint(
    job_id: str,
    payload: EpubRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> EpubResponse:
    """Generate a valid EPUB 3 file containing title page, copyright, TOC, chapters, images, and closing section."""
    get_job_or_404(db, job_id)
    return await run_in_threadpool(execute_epub_stage, job_id, payload)


@router.get("/books/{job_id}/download")
def download_epub_endpoint(job_id: str, db: Session = Depends(get_db)) -> FileResponse:
    """Allow the user to download the generated EPUB eBook."""
    job = get_job_or_404(db, job_id)
    if not job.generated_epub_path or not Path(job.generated_epub_path).exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generated EPUB does not exist for this job yet.",
        )
    stem = Path(sanitize_filename(job.original_filename)).stem
    download_name = f"{stem}.epub"
    return FileResponse(
        path=job.generated_epub_path,
        media_type="application/epub+zip",
        filename=download_name,
    )


def execute_validation_stage(job_id: str) -> ValidationResponse:
    """Validate EPUB 3 structure, missing chapters, metadata, images, and cover asset."""
    SessionFactory = get_session_factory()
    with SessionFactory() as db:
        job = get_job_or_404(db, job_id)
        if not job.generated_epub_path or not Path(job.generated_epub_path).exists():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="EPUB has not been generated yet. Run POST /api/epub/{job_id} first.",
            )
        epub_path = job.generated_epub_path
        cover_path = job.cover_path
        expected_chapters = None
        if job.analysis_path and Path(job.analysis_path).exists():
            analysis = read_json_file(job.analysis_path)
            expected_chapters = len(analysis.get("chapters", []))

        job.status = JobStatus.RUNNING.value
        job.current_stage = WorkflowStage.VALIDATING.value
        job.progress = 85.0
        db.commit()
        job_event_bus.publish(
            job_id,
            "stage_started",
            {"status": job.status, "current_stage": job.current_stage, "progress": job.progress, "stage": "validation"},
        )

    t0 = time.perf_counter()
    report = EpubValidator().validate(
        epub_path=epub_path,
        cover_path=cover_path,
        expected_chapters=expected_chapters,
    )
    duration = round(max(0.0, time.perf_counter() - t0), 4)

    validation_path = get_job_generated_dir(job_id) / "validation.json"
    write_json_atomic(validation_path, report)

    passed = bool(report["passed"])
    with SessionFactory() as db:
        job = get_job_or_404(db, job_id)
        job.validation_path = str(validation_path)
        job.status = JobStatus.PENDING.value if passed else JobStatus.FAILED.value
        job.current_stage = WorkflowStage.VALIDATED.value if passed else WorkflowStage.FAILED.value
        job.progress = 88.0 if passed else job.progress
        job.error_message = None if passed else "; ".join(report["errors"])
        if passed:
            job.mark_checkpoint("validation", details={"passed": True, "warnings": len(report["warnings"])})
        job.record_stage_timing("validation", duration, meta={"passed": passed})
        db.commit()

    job_event_bus.publish(
        job_id,
        "stage_completed" if passed else "job_failed",
        {
            "status": JobStatus.PENDING.value if passed else JobStatus.FAILED.value,
            "current_stage": WorkflowStage.VALIDATED.value if passed else WorkflowStage.FAILED.value,
            "progress": 88.0 if passed else 85.0,
            "stage": "validation",
            "passed": passed,
            "duration_seconds": duration,
        },
    )

    return ValidationResponse(
        job_id=job_id,
        status=JobStatus.PENDING.value if passed else JobStatus.FAILED.value,
        current_stage=WorkflowStage.VALIDATED.value if passed else WorkflowStage.FAILED.value,
        progress=88.0 if passed else 85.0,
        passed=passed,
        epub_valid=bool(report["epub_valid"]),
        cover_valid=bool(report["cover_valid"]),
        errors=list(report["errors"]),
        warnings=list(report["warnings"]),
        checks=dict(report["checks"]),
        external_validator=dict(report["external_validator"]),
        validation_time_seconds=duration,
    )


@router.post("/validate/{job_id}", response_model=ValidationResponse)
async def validate_epub_endpoint(job_id: str, db: Session = Depends(get_db)) -> ValidationResponse:
    """Validate EPUB structural integrity, chapters, metadata, images, and cover asset."""
    get_job_or_404(db, job_id)
    return await run_in_threadpool(execute_validation_stage, job_id)

