"""Amazon KDP Playwright publishing orchestration and confirmation gate routes."""

from __future__ import annotations

import asyncio
import importlib.metadata
import logging
import os
import sys
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.database import get_db, get_session_factory
from app.models.job import (
    AmazonApprovalStatus,
    Job,
    JobStatus,
    SubmissionStatus,
    WorkflowStage,
    job_event_bus,
    utc_now,
)
from app.routes.jobs import get_job_or_404
from app.schemas.book import (
    BookMetadata,
    KdpConfirmSubmitRequest,
    KdpPublishRequest,
    KdpPublishResponse,
)
from app.services.kdp_automation import (
    ActivePublishSession,
    KdpAutomationService,
    kdp_session_registry,
)
from app.utils.file_handler import get_job_generated_dir, read_json_file, write_json_atomic

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["publishing"])

_active_tasks: dict[str, asyncio.Task[Any]] = {}


def _get_service() -> KdpAutomationService:
    return KdpAutomationService()


async def _run_kdp_background(
    *,
    job_id: str,
    metadata: BookMetadata,
    epub_path: str,
    cover_path: str,
    request: KdpPublishRequest,
    session: ActivePublishSession,
) -> None:
    SessionFactory = get_session_factory()
    service = _get_service()
    t0 = time.perf_counter()

    attempt_id = uuid.uuid4().hex[:12]
    attempt_started_at = utc_now().isoformat()
    kdp_result_path = get_job_generated_dir(job_id) / "kdp_result.json"

    # Mark a fresh in-progress attempt so a stale previous failure is never
    # displayed as the current result while this attempt is running.
    write_json_atomic(
        kdp_result_path,
        {
            "attempt_id": attempt_id,
            "attempt_started_at": attempt_started_at,
            "dry_run": False,
            "status": "running",
            "submission_status": SubmissionStatus.NOT_STARTED.value,
            "amazon_approval_status": AmazonApprovalStatus.NOT_SUBMITTED.value,
            "message": "KDP publishing attempt started. Waiting for browser automation progress.",
            "kdp_automation_time_seconds": 0.0,
        },
    )

    # Diagnostics: prove which interpreter/environment the KDP automation actually uses.
    try:
        import playwright

        logger.info(
            "KDP publish attempt diagnostics: "
            f"attempt_id={attempt_id} sys_executable={sys.executable} "
            f"playwright={importlib.metadata.version('playwright')} "
            f"playwright_file={getattr(playwright, '__file__', 'unknown')} "
            f"PLAYWRIGHT_BROWSERS_PATH={os.environ.get('PLAYWRIGHT_BROWSERS_PATH') or '(default)'}",
            extra={"job_id": job_id},
        )
    except Exception:
        logger.info(
            f"KDP publish attempt diagnostics (playwright import failed): "
            f"attempt_id={attempt_id} sys_executable={sys.executable}",
            extra={"job_id": job_id},
        )

    async def on_update(payload: dict[str, Any]) -> None:
        with SessionFactory() as db:
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if not job:
                return
            if "status" in payload:
                job.status = payload["status"]
            if "current_stage" in payload:
                job.current_stage = payload["current_stage"]
            if "submission_status" in payload:
                job.submission_status = payload["submission_status"]
            if "amazon_approval_status" in payload:
                job.amazon_approval_status = payload["amazon_approval_status"]
            if "progress" in payload:
                job.progress = float(payload["progress"])
            if payload.get("submission_status") == SubmissionStatus.DRAFT_CREATED.value:
                job.mark_checkpoint("kdp_draft", details={"draft_created": True})
            db.commit()
        job_event_bus.publish(job_id, "kdp_progress", payload)

    # Playwright spawns a driver subprocess, which requires a Proactor event loop
    # on Windows. Uvicorn's --reload serving loop is a SelectorEventLoop that
    # cannot spawn subprocesses (asyncio.create_subprocess_exec -> NotImplementedError),
    # so the automation runs on a dedicated thread with its own asyncio.run loop.
    async def _run() -> dict[str, Any]:
        session.loop = asyncio.get_running_loop()
        return await service.run_workflow(
            job_id=job_id,
            metadata=metadata,
            epub_path=epub_path,
            cover_path=cover_path,
            request=request,
            session=session,
            on_update=on_update,
        )

    def _run_workflow_sync() -> dict[str, Any]:
        return asyncio.run(_run())

    try:
        result = await asyncio.get_running_loop().run_in_executor(None, _run_workflow_sync)
        duration = round(max(0.0, time.perf_counter() - t0), 4)
        result["kdp_automation_time_seconds"] = duration
        result["attempt_id"] = attempt_id
        result["attempt_started_at"] = attempt_started_at
        result["attempt_finished_at"] = utc_now().isoformat()

        write_json_atomic(kdp_result_path, result)

        submitted = result.get("submission_status") == SubmissionStatus.SUBMITTED.value
        with SessionFactory() as db:
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if job:
                job.kdp_result_path = str(kdp_result_path)
                job.submission_status = result.get("submission_status", SubmissionStatus.FAILED.value)
                job.amazon_approval_status = result.get(
                    "amazon_approval_status", AmazonApprovalStatus.NOT_SUBMITTED.value
                )
                job.status = (
                    JobStatus.COMPLETED.value
                    if submitted
                    else JobStatus.CANCELLED.value
                )
                job.current_stage = (
                    WorkflowStage.SUBMITTED.value
                    if submitted
                    else WorkflowStage.VALIDATED.value
                )
                job.progress = 100.0 if submitted else 95.0
                if submitted:
                    job.completed_at = utc_now()
                    job.mark_checkpoint(
                        "kdp_submitted",
                        details={
                            "kdp_title_id": result.get("kdp_title_id"),
                            "confirmation_reference": result.get("confirmation_reference"),
                        },
                    )
                job.record_stage_timing("kdp_automation", duration, meta={"submitted": submitted})
                db.commit()

        job_event_bus.publish(
            job_id,
            "job_completed" if submitted else "job_cancelled",
            {
                "status": JobStatus.COMPLETED.value if submitted else JobStatus.CANCELLED.value,
                "current_stage": WorkflowStage.SUBMITTED.value if submitted else WorkflowStage.VALIDATED.value,
                "submission_status": result.get("submission_status"),
                "amazon_approval_status": result.get("amazon_approval_status"),
                "progress": 100.0 if submitted else 95.0,
                "duration_seconds": duration,
            },
        )
    except Exception as exc:
        duration = round(max(0.0, time.perf_counter() - t0), 4)
        tb = traceback.format_exc()
        logger.exception("KDP automation failed", extra={"job_id": job_id})
        error_text = str(exc) or repr(exc)
        err_result = {
            "attempt_id": attempt_id,
            "attempt_started_at": attempt_started_at,
            "attempt_finished_at": utc_now().isoformat(),
            "dry_run": False,
            "submission_status": SubmissionStatus.FAILED.value,
            "amazon_approval_status": AmazonApprovalStatus.DRAFT_ONLY.value,
            "error": error_text,
            "error_type": type(exc).__name__,
            "traceback": tb[-4000:],
            "kdp_automation_time_seconds": duration,
        }
        write_json_atomic(kdp_result_path, err_result)

        with SessionFactory() as db:
            job = db.query(Job).filter(Job.job_id == job_id).first()
            if job:
                job.kdp_result_path = str(kdp_result_path)
                job.status = JobStatus.FAILED.value
                job.current_stage = WorkflowStage.FAILED.value
                job.submission_status = SubmissionStatus.FAILED.value
                job.error_message = f"KDP automation failed: {error_text}"
                job.record_stage_timing("kdp_automation", duration, meta={"submitted": False})
                db.commit()

        job_event_bus.publish(
            job_id,
            "job_failed",
            {
                "status": JobStatus.FAILED.value,
                "current_stage": WorkflowStage.FAILED.value,
                "submission_status": SubmissionStatus.FAILED.value,
                "error_message": error_text,
            },
        )
    finally:
        kdp_session_registry.remove(job_id)
        _active_tasks.pop(job_id, None)


@router.post("/publish/{job_id}", response_model=KdpPublishResponse)
async def start_kdp_publish_endpoint(
    job_id: str,
    response: Response,
    payload: KdpPublishRequest = Body(...),
    db: Session = Depends(get_db),
) -> KdpPublishResponse:
    """Start Playwright KDP publishing workflow only after explicit user confirmation and passed EPUB validation."""
    job = get_job_or_404(db, job_id)

    if not payload.confirm_start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit user confirmation (confirm_start=true) is required to start KDP publishing.",
        )
    if not payload.rights_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit publishing rights confirmation (rights_confirmed=true) is required.",
        )
    if not payload.ai_disclosure_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit AI-content disclosure confirmation (ai_disclosure_confirmed=true) is required.",
        )
    if payload.is_adult_content is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Answer KDP's Sexually Explicit Images or Title question before starting "
                "publishing; the same answer is used for the Adult-only category gate."
            ),
        )

    if not job.has_checkpoint("validation"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="EPUB validation must pass before KDP publishing. Run POST /api/validate/{job_id} first.",
        )
    if not job.generated_epub_path or not Path(job.generated_epub_path).exists():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Generated EPUB missing.")
    if not job.cover_path or not Path(job.cover_path).exists():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cover image missing.")
    if not job.metadata_path or not Path(job.metadata_path).exists():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Book metadata missing.")

    metadata = BookMetadata.model_validate(read_json_file(job.metadata_path))

    if payload.dry_run:
        t0 = time.perf_counter()
        session = ActivePublishSession(job_id=job_id)
        service = _get_service()
        result = await service.run_workflow(
            job_id=job_id,
            metadata=metadata,
            epub_path=job.generated_epub_path,
            cover_path=job.cover_path,
            request=payload,
            session=session,
            on_update=lambda _p: None,
        )
        dur = round(max(0.0, time.perf_counter() - t0), 4)
        return KdpPublishResponse(
            job_id=job_id,
            status=job.status,
            current_stage=job.current_stage,
            submission_status=result["submission_status"],
            amazon_approval_status=result["amazon_approval_status"],
            message=result["message"],
            requires_user_action=False,
            kdp_automation_time_seconds=dur,
        )

    if job_id in _active_tasks and not _active_tasks[job_id].done():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A KDP publishing workflow is already active for this job.",
        )

    session = kdp_session_registry.create(job_id)
    job.status = JobStatus.RUNNING.value
    job.current_stage = WorkflowStage.PUBLISHING.value
    job.progress = 89.0
    job.submission_status = SubmissionStatus.NOT_STARTED.value
    job.amazon_approval_status = AmazonApprovalStatus.NOT_SUBMITTED.value
    job.error_message = None
    db.commit()

    task = asyncio.create_task(
        _run_kdp_background(
            job_id=job_id,
            metadata=metadata,
            epub_path=job.generated_epub_path,
            cover_path=job.cover_path,
            request=payload,
            session=session,
        )
    )
    _active_tasks[job_id] = task
    response.status_code = status.HTTP_202_ACCEPTED

    return KdpPublishResponse(
        job_id=job_id,
        status=JobStatus.RUNNING.value,
        current_stage=WorkflowStage.PUBLISHING.value,
        submission_status=job.submission_status,
        amazon_approval_status=job.amazon_approval_status,
        message=(
            "KDP browser automation started. Complete sign-in/OTP/CAPTCHA in the browser if prompted, "
            "and confirm final submission when the workflow pauses at awaiting_final_approval."
        ),
        requires_user_action=False,
    )


@router.post("/publish/{job_id}/resume-auth", response_model=KdpPublishResponse)
def resume_kdp_auth_endpoint(job_id: str, db: Session = Depends(get_db)) -> KdpPublishResponse:
    """Signal that the user completed Amazon KDP sign-in, OTP, or CAPTCHA verification."""
    job = get_job_or_404(db, job_id)
    session = kdp_session_registry.get(job_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No active KDP publishing session waiting for authentication.",
        )
    if session.loop is not None and session.loop.is_running():
        session.loop.call_soon_threadsafe(session.auth_event.set)
    else:
        session.auth_event.set()
    return KdpPublishResponse(
        job_id=job_id,
        status=job.status,
        current_stage=job.current_stage,
        submission_status=job.submission_status,
        amazon_approval_status=job.amazon_approval_status,
        message="Authentication resume signal sent to KDP automation session.",
    )


@router.post("/publish/{job_id}/confirm-submit", response_model=KdpPublishResponse)
def confirm_kdp_submit_endpoint(
    job_id: str,
    payload: KdpConfirmSubmitRequest,
    db: Session = Depends(get_db),
) -> KdpPublishResponse:
    """Explicit final user approval (or cancellation) gate before submitting the book on Amazon KDP."""
    job = get_job_or_404(db, job_id)
    session = kdp_session_registry.get(job_id)
    if session is None or job.current_stage != WorkflowStage.AWAITING_FINAL_APPROVAL.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Job is not currently paused awaiting final submission approval.",
        )
    session.final_approved = payload.confirm_final_submit
    session.notes = payload.notes
    if not payload.confirm_final_submit:
        session.cancel_requested = True
    if session.loop is not None and session.loop.is_running():
        session.loop.call_soon_threadsafe(session.final_confirm_event.set)
    else:
        session.final_confirm_event.set()

    msg = (
        "Final submission approved. Submitting book to Amazon KDP and capturing confirmation."
        if payload.confirm_final_submit
        else "Final submission declined. Keeping book as an unpublished KDP draft."
    )
    return KdpPublishResponse(
        job_id=job_id,
        status=job.status,
        current_stage=job.current_stage,
        submission_status=job.submission_status,
        amazon_approval_status=job.amazon_approval_status,
        message=msg,
    )


_BOX_CHARS = "═║╔╗╚╝─│┌┐└┘╠╣╦╩╬"
_BOX_CHAR_SET = frozenset(_BOX_CHARS)


def _clean_kdp_message(text: str) -> str:
    """Strip decorative box art and collapse whitespace from raw automation errors."""
    lines = []
    for line in text.splitlines():
        stripped = line.strip().strip(_BOX_CHARS).strip()
        if stripped and not all(ch in _BOX_CHAR_SET or ch.isspace() for ch in stripped):
            lines.append(" ".join(stripped.split()))
    cleaned = " ".join(lines).strip()
    return cleaned or text.strip()


@router.get("/publish/{job_id}/status", response_model=KdpPublishResponse)
def get_kdp_publish_status(job_id: str, db: Session = Depends(get_db)) -> KdpPublishResponse:
    """Inspect current KDP submission status and captured confirmation details."""
    job = get_job_or_404(db, job_id)
    result_data: dict[str, Any] = {}
    if job.kdp_result_path and Path(job.kdp_result_path).exists():
        result_data = read_json_file(job.kdp_result_path)

    return KdpPublishResponse(
        job_id=job_id,
        status=job.status,
        current_stage=job.current_stage,
        submission_status=job.submission_status,
        amazon_approval_status=job.amazon_approval_status,
        message=_clean_kdp_message(
            str(
                result_data.get("message")
                or result_data.get("error")
                or f"Current submission status: {job.submission_status}"
            )
        ),
        kdp_title_id=result_data.get("kdp_title_id"),
        confirmation_reference=result_data.get("confirmation_reference"),
        requires_user_action=job.status in {JobStatus.PAUSED_FOR_AUTH.value, JobStatus.AWAITING_CONFIRMATION.value},
        screenshot_paths=list(result_data.get("screenshot_paths", [])),
        kdp_automation_time_seconds=float(result_data.get("kdp_automation_time_seconds", 0.0)),
        attempt_id=result_data.get("attempt_id"),
        attempt_started_at=result_data.get("attempt_started_at"),
        attempt_finished_at=result_data.get("attempt_finished_at"),
    )
