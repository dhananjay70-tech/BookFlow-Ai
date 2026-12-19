"""Job status, listing, cleanup, and Server-Sent Events (SSE) routes."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db, get_session_factory
from app.models.job import Job, job_event_bus
from app.schemas.job import CleanupResponse, JobListResponse, JobStatusResponse, TimeReportSchema
from app.utils.file_handler import cleanup_job_temp_files, validate_job_id
from app.utils.time_tracker import compute_job_time_report

router = APIRouter(prefix="/api", tags=["jobs"])


def get_job_or_404(db: Session, job_id: str) -> Job:
    """Validate job_id and load the Job record or raise HTTP 404."""
    validate_job_id(job_id)
    job = db.query(Job).filter(Job.job_id == job_id).first()
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found.",
        )
    return job


def serialize_job(job: Job) -> JobStatusResponse:
    """Convert a Job ORM instance into a public JobStatusResponse."""
    settings = get_settings()
    time_report = compute_job_time_report(
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        stage_timings=job.stage_timings,
        target_seconds=settings.target_workflow_seconds,
    )
    return JobStatusResponse(
        job_id=job.job_id,
        original_filename=job.original_filename,
        status=job.status,
        current_stage=job.current_stage,
        progress=round(float(job.progress), 2),
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        elapsed_seconds=time_report["wall_elapsed_seconds"]
        if job.started_at
        else round(float(job.elapsed_seconds), 4),
        error_message=job.error_message,
        generated_epub_path=job.generated_epub_path,
        cover_path=job.cover_path,
        submission_status=job.submission_status,
        amazon_approval_status=job.amazon_approval_status,
        checkpoints=dict(job.checkpoints or {}),
        stage_timings=dict(job.stage_timings or {}),
        time_report=TimeReportSchema(**time_report),
        file_size_bytes=job.file_size_bytes,
        artifacts={
            "pdf_uploaded": bool(job.stored_pdf_path and Path(job.stored_pdf_path).exists()),
            "extraction_ready": bool(job.extraction_path and Path(job.extraction_path).exists()),
            "analysis_ready": bool(job.analysis_path and Path(job.analysis_path).exists()),
            "metadata_ready": bool(job.metadata_path and Path(job.metadata_path).exists()),
            "cover_ready": bool(job.cover_path and Path(job.cover_path).exists()),
            "epub_ready": bool(job.generated_epub_path and Path(job.generated_epub_path).exists()),
            "validation_ready": bool(job.validation_path and Path(job.validation_path).exists()),
        },
    )


@router.get("/jobs", response_model=JobListResponse)
def list_jobs(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> JobListResponse:
    """List jobs ordered by creation time descending."""
    query = db.query(Job)
    if status_filter:
        query = query.filter(Job.status == status_filter)
    total = query.count()
    jobs = query.order_by(Job.created_at.desc()).offset(offset).limit(limit).all()
    return JobListResponse(total=total, jobs=[serialize_job(job) for job in jobs])


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
def get_job_status(job_id: str, db: Session = Depends(get_db)) -> JobStatusResponse:
    """Return full status, progress, checkpoints, timings, and submission status for a job."""
    job = get_job_or_404(db, job_id)
    return serialize_job(job)


@router.get("/jobs/{job_id}/events")
async def stream_job_events(
    job_id: str,
    request: Request,
    once: bool = Query(default=False, description="Emit initial snapshot and close stream immediately."),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream real-time Server-Sent Events (SSE) for a job's progress and status changes."""
    job = get_job_or_404(db, job_id)
    initial_snapshot = serialize_job(job).model_dump(mode="json")
    terminal_statuses = {"completed", "failed", "cancelled"}

    async def event_generator() -> AsyncGenerator[str, None]:
        queue = job_event_bus.subscribe(job_id)
        try:
            yield f"event: snapshot\ndata: {json.dumps(initial_snapshot)}\n\n"
            if once or initial_snapshot.get("status") in terminal_statuses:
                return

            idle_seconds = 0
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=1.0)
                    idle_seconds = 0
                    event_name = event.get("event", "progress")
                    yield f"event: {event_name}\ndata: {json.dumps(event)}\n\n"
                    if event.get("status") in terminal_statuses and event_name in {
                        "job_completed",
                        "job_failed",
                        "job_cancelled",
                    }:
                        break
                except asyncio.TimeoutError:
                    idle_seconds += 1
                    if idle_seconds < 15:
                        continue
                    idle_seconds = 0
                    SessionFactory = get_session_factory()
                    with SessionFactory() as poll_db:
                        latest = poll_db.query(Job).filter(Job.job_id == job_id).first()
                        if latest is None:
                            break
                        snap = serialize_job(latest).model_dump(mode="json")
                    yield f"event: heartbeat\ndata: {json.dumps(snap)}\n\n"
                    if snap.get("status") in terminal_statuses:
                        break
        finally:
            job_event_bus.unsubscribe(job_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/jobs/{job_id}/cleanup", response_model=CleanupResponse)
def cleanup_job_temporary_files(job_id: str, db: Session = Depends(get_db)) -> CleanupResponse:
    """Remove temporary working files for a job while preserving final generated artifacts."""
    get_job_or_404(db, job_id)
    removed = cleanup_job_temp_files(job_id)
    return CleanupResponse(job_id=job_id, removed_temp_files=removed)
