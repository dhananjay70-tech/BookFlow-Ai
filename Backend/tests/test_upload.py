"""Tests for PDF upload validation, file size limits, safe filenames, and health endpoint."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings
from tests.conftest import build_sample_book_pdf


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database_ok"] is True
    assert "dependencies" in data


def test_valid_pdf_upload_and_safe_filename(client: TestClient, tmp_path: Path) -> None:
    pdf_path = build_sample_book_pdf(tmp_path / "sample.pdf")
    with pdf_path.open("rb") as f:
        resp = client.post(
            "/api/upload",
            files={"file": ("../../My Unsafe Book!!.pdf", f, "application/pdf")},
        )
    assert resp.status_code == 201
    data = resp.json()
    assert len(data["job_id"]) >= 16
    assert ".." not in data["original_filename"]
    assert "/" not in data["original_filename"]
    assert data["original_filename"].endswith(".pdf")
    assert data["current_stage"] == "uploaded"
    assert data["upload_time_seconds"] >= 0.0


def test_invalid_file_rejections(client: TestClient, tmp_path: Path) -> None:
    # 1. Non-PDF extension
    resp = client.post(
        "/api/upload",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert resp.status_code == 400

    # 2. Fake PDF without %PDF- signature
    resp2 = client.post(
        "/api/upload",
        files={"file": ("fake.pdf", b"NOT_A_REAL_PDF_HEADER", "application/pdf")},
    )
    assert resp2.status_code == 400

    # 3. Empty file
    resp3 = client.post(
        "/api/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert resp3.status_code == 400

    # 4. Corrupt PDF starting with %PDF-
    resp4 = client.post(
        "/api/upload",
        files={"file": ("corrupt.pdf", b"%PDF-1.7\ngarbage bytes", "application/pdf")},
    )
    assert resp4.status_code == 400


def test_oversized_pdf_rejected(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    get_settings.cache_clear()

    oversized_bytes = b"%PDF-1.4\n" + (b"0" * (1024 * 1024 + 1024))
    resp = client.post(
        "/api/upload",
        files={"file": ("big.pdf", oversized_bytes, "application/pdf")},
    )
    assert resp.status_code == 413
