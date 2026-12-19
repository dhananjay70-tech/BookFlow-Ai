"""PDF upload endpoint with validation, isolation, and initial job creation."""

from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.job import Job, JobStatus, SubmissionStatus, WorkflowStage, job_event_bus, utc_now
from app.schemas.upload import UploadResponse
from app.utils.file_handler import save_and_validate_pdf
from app.utils.time_tracker import TimeTracker

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["upload"])


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_pdf(
    file: UploadFile = File(..., description="Source book PDF file"),
    db: Session = Depends(get_db),
) -> UploadResponse:
    """Accept, validate, and store an uploaded PDF file in an isolated job workspace."""
    settings = get_settings()
    job_id = uuid.uuid4().hex
    tracker = TimeTracker(target_seconds=settings.target_workflow_seconds)

    with tracker.track("pdf_upload"):
        stored_path, file_size, safe_name = await save_and_validate_pdf(file, job_id)

    upload_seconds = tracker.measurements["pdf_upload"].duration_seconds
    now = utc_now()

    job = Job(
        job_id=job_id,
        original_filename=safe_name,
        stored_pdf_path=str(stored_path),
        file_size_bytes=file_size,
        status=JobStatus.PENDING.value,
        current_stage=WorkflowStage.UPLOADED.value,
        progress=10.0,
        created_at=now,
        started_at=now,
        submission_status=SubmissionStatus.NOT_STARTED.value,
    )
    job.mark_checkpoint(
        "upload",
        details={
            "filename": safe_name,
            "file_size_bytes": file_size,
        },
    )
    job.record_stage_timing(
        "pdf_upload",
        upload_seconds,
        meta={"file_size_bytes": file_size},
    )

    db.add(job)
    db.commit()
    db.refresh(job)

    logger.info(
        "PDF uploaded and validated",
        extra={"job_id": job_id, "stage": WorkflowStage.UPLOADED.value},
    )
    job_event_bus.publish(
        job_id,
        "stage_completed",
        {
            "status": job.status,
            "current_stage": job.current_stage,
            "progress": job.progress,
            "stage": "upload",
            "duration_seconds": upload_seconds,
        },
    )

    return UploadResponse(
        job_id=job.job_id,
        original_filename=job.original_filename,
        file_size_bytes=job.file_size_bytes,
        status=job.status,
        current_stage=job.current_stage,
        progress=job.progress,
        upload_time_seconds=upload_seconds,
        created_at=job.created_at,
    )
