"""AI metadata generation and user review/update routes."""

from __future__ import annotations

import logging
import time

from fastapi import APIRouter, Body, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.database import get_db, get_session_factory
from app.models.job import Job, JobStatus, WorkflowStage, job_event_bus
from app.routes.jobs import get_job_or_404
from app.schemas.book import BookMetadata, MetadataRequest, MetadataResponse
from app.services.ai_metadata import AiMetadataService, MetadataConfigurationError
from app.utils.file_handler import get_job_generated_dir, read_json_file, write_json_atomic

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["metadata"])


def execute_metadata_stage(job_id: str, request: MetadataRequest | None = None) -> MetadataResponse:
    """Generate book metadata from the analyzed document digest and persist checkpoints."""
    req = request or MetadataRequest()
    has_overrides = any(
        getattr(req, field) is not None
        for field in (
            "author_override",
            "title_override",
            "subtitle_override",
            "description_override",
            "keywords_override",
            "categories_override",
            "language_override",
        )
    )

    SessionFactory = get_session_factory()
    with SessionFactory() as db:
        job = get_job_or_404(db, job_id)
        if not job.analysis_path:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Document analysis has not completed yet. Run POST /api/extract/{job_id} first.",
            )

        if not req.force and not has_overrides and job.has_checkpoint("metadata") and job.metadata_path:
            try:
                existing = BookMetadata.model_validate(read_json_file(job.metadata_path))
                ai_sec = float((job.stage_timings or {}).get("ai_processing", {}).get("duration_seconds", 0.0))
                return MetadataResponse(
                    job_id=job.job_id,
                    status=job.status,
                    current_stage=job.current_stage,
                    progress=round(float(job.progress), 2),
                    metadata=existing,
                    ai_processing_time_seconds=ai_sec,
                    resumed_from_checkpoint=True,
                )
            except Exception:
                pass

        analysis_path = job.analysis_path
        job.status = JobStatus.RUNNING.value
        job.current_stage = WorkflowStage.GENERATING_METADATA.value
        job.progress = 50.0
        job.error_message = None
        db.commit()
        job_event_bus.publish(
            job_id,
            "stage_started",
            {
                "status": job.status,
                "current_stage": job.current_stage,
                "progress": job.progress,
                "stage": "metadata",
            },
        )

    analysis = read_json_file(analysis_path)
    service = AiMetadataService()
    metadata_path = get_job_generated_dir(job_id) / "metadata.json"

    try:
        t0 = time.perf_counter()
        book_metadata = service.generate_metadata(analysis=analysis, request=req)
        duration = round(max(0.0, time.perf_counter() - t0), 4)
        write_json_atomic(metadata_path, book_metadata.model_dump(mode="json"))

        with SessionFactory() as db:
            job = get_job_or_404(db, job_id)
            job.metadata_path = str(metadata_path)
            job.status = JobStatus.PENDING.value
            job.current_stage = WorkflowStage.METADATA_READY.value
            job.progress = 60.0
            job.mark_checkpoint(
                "metadata",
                details={
                    "title": book_metadata.title,
                    "author_known": book_metadata.author is not None,
                    "generation_mode": book_metadata.generation_mode,
                },
            )
            job.record_stage_timing("ai_processing", duration, meta={"model": book_metadata.source_model})
            db.commit()
            db.refresh(job)

        job_event_bus.publish(
            job_id,
            "stage_completed",
            {
                "status": JobStatus.PENDING.value,
                "current_stage": WorkflowStage.METADATA_READY.value,
                "progress": 60.0,
                "stage": "metadata",
                "duration_seconds": duration,
            },
        )
        return MetadataResponse(
            job_id=job_id,
            status=JobStatus.PENDING.value,
            current_stage=WorkflowStage.METADATA_READY.value,
            progress=60.0,
            metadata=book_metadata,
            ai_processing_time_seconds=duration,
            resumed_from_checkpoint=False,
        )
    except MetadataConfigurationError as exc:
        with SessionFactory() as db:
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if job:
                job.status = JobStatus.FAILED.value
                job.current_stage = WorkflowStage.FAILED.value
                job.error_message = str(exc)
                db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("AI metadata generation failed", extra={"job_id": job_id})
        with SessionFactory() as db:
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if job:
                job.status = JobStatus.FAILED.value
                job.current_stage = WorkflowStage.FAILED.value
                job.error_message = f"Metadata generation failed: {exc}"
                db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Metadata generation failed: {exc}",
        ) from exc


@router.post("/metadata/{job_id}", response_model=MetadataResponse)
async def generate_metadata_endpoint(
    job_id: str,
    payload: MetadataRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> MetadataResponse:
    """Generate structured KDP metadata via Gemini AI from extracted book excerpts."""
    get_job_or_404(db, job_id)
    return await run_in_threadpool(execute_metadata_stage, job_id, payload)


@router.get("/metadata/{job_id}", response_model=BookMetadata)
def get_metadata_endpoint(job_id: str, db: Session = Depends(get_db)) -> BookMetadata:
    """Retrieve generated or edited book metadata for review."""
    job = get_job_or_404(db, job_id)
    if not job.metadata_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Metadata has not been generated for this job yet.",
        )
    return BookMetadata.model_validate(read_json_file(job.metadata_path))


@router.put("/metadata/{job_id}", response_model=BookMetadata)
def update_metadata_endpoint(
    job_id: str,
    updated: BookMetadata,
    db: Session = Depends(get_db),
) -> BookMetadata:
    """Allow user review and explicit updates to book metadata prior to EPUB/KDP publishing."""
    job = get_job_or_404(db, job_id)
    metadata_path = get_job_generated_dir(job_id) / "metadata.json"
    updated.generation_mode = "user_edited"
    write_json_atomic(metadata_path, updated.model_dump(mode="json"))
    job.metadata_path = str(metadata_path)
    job.mark_checkpoint("metadata", details={"title": updated.title, "generation_mode": "user_edited"})
    db.commit()
    return updated
