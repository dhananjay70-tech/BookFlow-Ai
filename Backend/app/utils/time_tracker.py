"""Actual wall-clock and per-stage time tracking utilities."""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterator


STAGE_KEYS = (
    "pdf_upload",
    "extraction",
    "ocr",
    "document_analysis",
    "ai_processing",
    "epub_generation",
    "cover_generation",
    "validation",
    "kdp_automation",
)


@dataclass
class StageMeasurement:
    """Actual measured duration for a single workflow stage."""

    stage: str
    started_at: datetime
    completed_at: datetime | None = None
    duration_seconds: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


class TimeTracker:
    """Measures actual stage durations using monotonic clocks (never estimates)."""

    def __init__(self, target_seconds: int = 7200) -> None:
        self.target_seconds = target_seconds
        self.measurements: dict[str, StageMeasurement] = {}
        self._perf_starts: dict[str, float] = {}

    def start(self, stage: str, metadata: dict[str, Any] | None = None) -> None:
        now = datetime.now(timezone.utc)
        self._perf_starts[stage] = time.perf_counter()
        self.measurements[stage] = StageMeasurement(
            stage=stage,
            started_at=now,
            metadata=dict(metadata or {}),
        )

    def stop(self, stage: str, metadata: dict[str, Any] | None = None) -> float:
        if stage not in self._perf_starts:
            raise ValueError(f"Stage '{stage}' was not started.")
        elapsed = max(0.0, time.perf_counter() - self._perf_starts.pop(stage))
        measurement = self.measurements[stage]
        measurement.completed_at = datetime.now(timezone.utc)
        measurement.duration_seconds = round(elapsed, 4)
        if metadata:
            measurement.metadata.update(metadata)
        return measurement.duration_seconds

    @contextmanager
    def track(self, stage: str, metadata: dict[str, Any] | None = None) -> Iterator[StageMeasurement]:
        """Context manager measuring actual execution duration of a stage."""
        self.start(stage, metadata=metadata)
        try:
            yield self.measurements[stage]
        finally:
            if stage in self._perf_starts:
                self.stop(stage)

    @property
    def total_tracked_seconds(self) -> float:
        return round(sum(m.duration_seconds for m in self.measurements.values()), 4)

    def summary(self) -> dict[str, Any]:
        total = self.total_tracked_seconds
        return {
            "stages": {
                k: {
                    "duration_seconds": m.duration_seconds,
                    "started_at": m.started_at.isoformat(),
                    "completed_at": m.completed_at.isoformat() if m.completed_at else None,
                    **m.metadata,
                }
                for k, m in self.measurements.items()
            },
            "total_tracked_seconds": total,
            "target_seconds": self.target_seconds,
            "within_target": total <= self.target_seconds,
        }


def compute_job_time_report(
    *,
    created_at: datetime,
    started_at: datetime | None,
    completed_at: datetime | None,
    stage_timings: dict[str, Any] | None,
    target_seconds: int = 7200,
) -> dict[str, Any]:
    """Compute actual elapsed time metrics from persisted timestamps and stage timings."""
    now = datetime.now(timezone.utc)

    def _aware(dt: datetime) -> datetime:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)

    ref_start = _aware(started_at or created_at)
    ref_end = _aware(completed_at) if completed_at is not None else now
    wall_elapsed = round(max(0.0, (ref_end - ref_start).total_seconds()), 4)

    timings = stage_timings or {}
    stage_seconds: dict[str, float] = {}
    tracked_processing = 0.0
    for key, val in timings.items():
        if isinstance(val, dict) and "duration_seconds" in val and key != "total_wall_seconds":
            dur = round(float(val["duration_seconds"]), 4)
            stage_seconds[key] = dur
            tracked_processing += dur

    tracked_processing = round(tracked_processing, 4)
    remaining = round(max(0.0, float(target_seconds) - wall_elapsed), 4)

    return {
        "stage_durations_seconds": stage_seconds,
        "tracked_processing_seconds": tracked_processing,
        "wall_elapsed_seconds": wall_elapsed,
        "target_workflow_seconds": target_seconds,
        "remaining_budget_seconds": remaining,
        "within_120_min_target": wall_elapsed <= target_seconds,
        "excludes_amazon_review_time": True,
    }
