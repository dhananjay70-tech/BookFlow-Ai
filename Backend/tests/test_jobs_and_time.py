"""Tests for job status tracking, checkpoint recovery, SSE events, cleanup, and time tracking."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.database import get_session_factory
from app.main import _recover_interrupted_jobs
from app.models.job import Job, JobStatus
from app.utils.file_handler import get_job_temp_dir
from app.utils.time_tracker import TimeTracker, compute_job_time_report
from tests.conftest import build_sample_book_pdf


def test_time_tracker_and_budget_report() -> None:
    tracker = TimeTracker(target_seconds=7200)
    with tracker.track("extraction"):
        time.sleep(0.02)
    with tracker.track("validation"):
        time.sleep(0.01)

    summary = tracker.summary()
    assert summary["total_tracked_seconds"] >= 0.02
    assert summary["within_target"] is True

    now = datetime.now(timezone.utc)
    report = compute_job_time_report(
        created_at=now - timedelta(seconds=100),
        started_at=now - timedelta(seconds=90),
        completed_at=now,
        stage_timings={
            "pdf_upload": {"duration_seconds": 1.2},
            "extraction": {"duration_seconds": 15.5},
        },
        target_seconds=7200,
    )
    assert report["wall_elapsed_seconds"] == 90.0
    assert report["tracked_processing_seconds"] == 16.7
    assert report["within_120_min_target"] is True
    assert report["excludes_amazon_review_time"] is True


def test_job_status_checkpoint_resume_and_cleanup(client: TestClient, tmp_path: Path) -> None:
    pdf_path = build_sample_book_pdf(tmp_path / "book.pdf")
    with pdf_path.open("rb") as f:
        job_id = client.post("/api/upload", files={"file": ("book.pdf", f, "application/pdf")}).json()["job_id"]

    ext1 = client.post(f"/api/extract/{job_id}")
    assert ext1.status_code == 200
    assert ext1.json()["resumed_from_checkpoint"] is False

    # Second call resumes from persisted checkpoint instead of redoing work
    ext2 = client.post(f"/api/extract/{job_id}")
    assert ext2.status_code == 200
    assert ext2.json()["resumed_from_checkpoint"] is True

    # Create a temporary file in tmp dir and test cleanup endpoint
    tmp_file = get_job_temp_dir(job_id) / "scratch.tmp"
    tmp_file.write_text("temp", encoding="utf-8")
    clean = client.post(f"/api/jobs/{job_id}/cleanup")
    assert clean.status_code == 200
    assert "scratch.tmp" in clean.json()["removed_temp_files"]
    assert not tmp_file.exists()

    # Job status endpoint exposes complete stage timings and checkpoints
    status_resp = client.get(f"/api/jobs/{job_id}")
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["submission_status"] == "not_started"
    assert "upload" in status_data["checkpoints"]
    assert "extraction" in status_data["checkpoints"]
    assert status_data["time_report"]["within_120_min_target"] is True


def test_startup_job_recovery_marks_stale_running_jobs(client: TestClient, tmp_path: Path) -> None:
    pdf_path = build_sample_book_pdf(tmp_path / "book.pdf")
    with pdf_path.open("rb") as f:
        job_id = client.post("/api/upload", files={"file": ("book.pdf", f, "application/pdf")}).json()["job_id"]

    SessionFactory = get_session_factory()
    with SessionFactory() as db:
        job = db.query(Job).filter(Job.job_id == job_id).first()
        assert job is not None
        job.status = JobStatus.RUNNING.value
        db.commit()

    recovered = _recover_interrupted_jobs()
    assert recovered == 1

    status_data = client.get(f"/api/jobs/{job_id}").json()
    assert status_data["status"] == "failed"
    assert "checkpoint" in status_data["error_message"].lower()


def test_rate_limiter_enforces_429(isolated_env: Path, monkeypatch) -> None:
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "2")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "60")
    get_settings.cache_clear()
    app = create_app()

    with TestClient(app) as limited_client:
        assert limited_client.get("/api/jobs").status_code == 200
        assert limited_client.get("/api/jobs").status_code == 200
        r3 = limited_client.get("/api/jobs")
        assert r3.status_code == 429
        assert "Retry-After" in r3.headers


def test_sse_events_emits_initial_snapshot_and_bus_delivery(client: TestClient, tmp_path: Path) -> None:
    import asyncio
    from app.models.job import job_event_bus

    pdf_path = build_sample_book_pdf(tmp_path / "sse_book.pdf")
    with pdf_path.open("rb") as f:
        job_id = client.post("/api/upload", files={"file": ("sse_book.pdf", f, "application/pdf")}).json()["job_id"]

    resp = client.get(f"/api/jobs/{job_id}/events?once=true")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert "event: snapshot" in resp.text
    assert job_id in resp.text

    async def verify_bus() -> None:
        q = job_event_bus.subscribe(job_id)
        try:
            job_event_bus.publish(job_id, "stage_progress", {"progress": 55.0})
            await asyncio.sleep(0.05)
            item = q.get_nowait()
            assert item["event"] == "stage_progress"
            assert item["progress"] == 55.0
        finally:
            job_event_bus.unsubscribe(job_id, q)

    asyncio.run(verify_bus())


