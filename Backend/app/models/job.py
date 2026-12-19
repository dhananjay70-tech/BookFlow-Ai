"""SQLAlchemy model and workflow state definitions for publishing jobs."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from sqlalchemy import DateTime, Float, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED_FOR_AUTH = "paused_for_auth"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WorkflowStage(str, Enum):
    UPLOADED = "uploaded"
    EXTRACTING = "extracting"
    OCR = "ocr"
    ANALYZING = "analyzing"
    EXTRACTED = "extracted"
    GENERATING_METADATA = "generating_metadata"
    METADATA_READY = "metadata_ready"
    GENERATING_COVER = "generating_cover"
    COVER_READY = "cover_ready"
    GENERATING_EPUB = "generating_epub"
    EPUB_READY = "epub_ready"
    VALIDATING = "validating"
    VALIDATED = "validated"
    PUBLISHING = "publishing"
    AWAITING_KDP_LOGIN = "awaiting_kdp_login"
    AWAITING_FINAL_APPROVAL = "awaiting_final_approval"
    SUBMITTED = "submitted"
    FAILED = "failed"


class SubmissionStatus(str, Enum):
    NOT_STARTED = "not_started"
    DRAFT_CREATED = "draft_created"
    MANUSCRIPT_UPLOADED = "manuscript_uploaded"
    COVER_UPLOADED = "cover_uploaded"
    READY_FOR_APPROVAL = "ready_for_approval"
    AWAITING_FINAL_CONFIRMATION = "awaiting_final_confirmation"
    SUBMITTED = "submitted"
    CANCELLED = "cancelled"
    FAILED = "failed"


class AmazonApprovalStatus(str, Enum):
    NOT_SUBMITTED = "not_submitted"
    DRAFT_ONLY = "draft_only"
    PENDING_AMAZON_REVIEW = "pending_amazon_review"


class Job(Base):
    """Persistent workflow state, artifacts, checkpoints, and timings for a PDF-to-KDP job."""

    __tablename__ = "jobs"

    job_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_pdf_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    status: Mapped[str] = mapped_column(String(40), nullable=False, default=JobStatus.PENDING.value)
    current_stage: Mapped[str] = mapped_column(
        String(64), nullable=False, default=WorkflowStage.UPLOADED.value
    )
    progress: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    elapsed_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    generated_epub_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cover_path: Mapped[str | None] = mapped_column(String(512), nullable=True)

    extraction_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    analysis_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    metadata_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    validation_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    kdp_result_path: Mapped[str | None] = mapped_column(String(512), nullable=True)

    submission_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default=SubmissionStatus.NOT_STARTED.value
    )
    amazon_approval_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default=AmazonApprovalStatus.NOT_SUBMITTED.value
    )

    checkpoints: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    stage_timings: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    options: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    def mark_checkpoint(self, stage: str, details: dict[str, Any] | None = None) -> None:
        """Persist a completed checkpoint on the job without mutating in-place references."""
        updated = dict(self.checkpoints or {})
        updated[stage] = {
            "completed": True,
            "completed_at": utc_now().isoformat(),
            "details": details or {},
        }
        self.checkpoints = updated

    def has_checkpoint(self, stage: str) -> bool:
        """Return True if a named stage checkpoint has been completed."""
        entry = (self.checkpoints or {}).get(stage)
        return bool(isinstance(entry, dict) and entry.get("completed"))

    def record_stage_timing(self, stage_name: str, duration_seconds: float, meta: dict[str, Any] | None = None) -> None:
        """Record actual measured seconds for a stage and recompute tracked totals."""
        timings = dict(self.stage_timings or {})
        timings[stage_name] = {
            "duration_seconds": round(float(duration_seconds), 4),
            "recorded_at": utc_now().isoformat(),
            **(meta or {}),
        }
        self.stage_timings = timings
        self.elapsed_seconds = round(
            sum(
                float(v.get("duration_seconds", 0.0))
                for k, v in timings.items()
                if isinstance(v, dict) and k != "total_wall_seconds"
            ),
            4,
        )


class JobEventBus:
    """Thread-safe pub/sub event bus for Server-Sent Events (SSE) job progress updates."""

    def __init__(self) -> None:
        import asyncio
        import threading

        self._lock = threading.Lock()
        self._subscribers: dict[str, list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]]] = {}

    def subscribe(self, job_id: str) -> Any:
        import asyncio

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        with self._lock:
            self._subscribers.setdefault(job_id, []).append((loop, queue))
        return queue

    def unsubscribe(self, job_id: str, queue: Any) -> None:
        with self._lock:
            subs = self._subscribers.get(job_id, [])
            self._subscribers[job_id] = [(lp, q) for lp, q in subs if q is not queue]
            if not self._subscribers[job_id]:
                self._subscribers.pop(job_id, None)

    def publish(self, job_id: str, event_type: str, data: dict[str, Any]) -> None:
        payload = {
            "event": event_type,
            "job_id": job_id,
            "timestamp": utc_now().isoformat(),
            **data,
        }
        with self._lock:
            targets = list(self._subscribers.get(job_id, []))
        for loop, queue in targets:
            if loop.is_closed():
                continue
            try:
                loop.call_soon_threadsafe(self._enqueue_drop_oldest, queue, payload)
            except RuntimeError:
                pass

    @staticmethod
    def _enqueue_drop_oldest(queue: Any, payload: dict[str, Any]) -> None:
        if queue.full():
            try:
                queue.get_nowait()
            except Exception:
                pass
        try:
            queue.put_nowait(payload)
        except Exception:
            pass


job_event_bus = JobEventBus()

