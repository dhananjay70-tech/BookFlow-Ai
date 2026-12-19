"""Pydantic schemas for job status, time tracking, health, and workflow responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    environment: str
    database_ok: bool
    dependencies: dict[str, Any]
    uptime_seconds: float


class TimeReportSchema(BaseModel):
    stage_durations_seconds: dict[str, float] = Field(default_factory=dict)
    tracked_processing_seconds: float = 0.0
    wall_elapsed_seconds: float = 0.0
    target_workflow_seconds: int = 7200
    remaining_budget_seconds: float = 7200.0
    within_120_min_target: bool = True
    excludes_amazon_review_time: bool = True


class JobStatusResponse(BaseModel):
    job_id: str
    original_filename: str
    status: str
    current_stage: str
    progress: float
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    elapsed_seconds: float
    error_message: str | None = None
    generated_epub_path: str | None = None
    cover_path: str | None = None
    submission_status: str
    amazon_approval_status: str
    checkpoints: dict[str, Any] = Field(default_factory=dict)
    stage_timings: dict[str, Any] = Field(default_factory=dict)
    time_report: TimeReportSchema
    file_size_bytes: int = 0
    artifacts: dict[str, bool] = Field(default_factory=dict)


class JobListResponse(BaseModel):
    total: int
    jobs: list[JobStatusResponse]


class CleanupResponse(BaseModel):
    job_id: str
    removed_temp_files: list[str]
