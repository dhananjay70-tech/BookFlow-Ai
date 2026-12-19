"""Tests for PDF extraction, chapter ordering, image extraction, and selective OCR on scanned pages."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.services.ocr_service import OcrPageResult, OcrService
from tests.conftest import build_mixed_scanned_pdf, build_sample_book_pdf


def test_pdf_extraction_preserves_chapters_and_images(client: TestClient, tmp_path: Path) -> None:
    pdf_path = build_sample_book_pdf(tmp_path / "book.pdf", include_image=True)
    with pdf_path.open("rb") as f:
        up = client.post("/api/upload", files={"file": ("book.pdf", f, "application/pdf")})
    assert up.status_code == 201
    job_id = up.json()["job_id"]

    ext = client.post(f"/api/extract/{job_id}")
    assert ext.status_code == 200
    data = ext.json()

    assert data["total_pages"] == 4
    assert data["images_extracted"] >= 1
    assert data["chapters_detected"] >= 2
    assert data["verified_pdf_metadata"]["author"] == "Jane Doe"

    titles = [c["title"] for c in data["chapters_summary"]]
    assert "Chapter 1: Foundations of Digital Publishing" in titles
    assert "Chapter 2: Validation and Packaging" in titles
    assert titles.index("Chapter 1: Foundations of Digital Publishing") < titles.index(
        "Chapter 2: Validation and Packaging"
    )
    assert data["extraction_time_seconds"] >= 0.0
    assert data["analysis_time_seconds"] >= 0.0


def test_scanned_pdf_detection_and_selective_ocr(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    pdf_path = build_mixed_scanned_pdf(tmp_path / "mixed_scan.pdf")
    with pdf_path.open("rb") as f:
        up = client.post("/api/upload", files={"file": ("mixed_scan.pdf", f, "application/pdf")})
    assert up.status_code == 201
    job_id = up.json()["job_id"]

    ocr_pages_called: list[int] = []

    def fake_ocr(self: OcrService, page, dpi=None) -> OcrPageResult:
        ocr_pages_called.append(page.number + 1)
        return OcrPageResult(
            text="Chapter 2: OCR Recovered Content\nThis text was extracted from a scanned page.",
            used_ocr=True,
            engine="mock_tesseract",
        )

    monkeypatch.setattr(OcrService, "ocr_pdf_page", fake_ocr)

    ext = client.post(f"/api/extract/{job_id}", json={"ocr_mode": "auto"})
    assert ext.status_code == 200
    data = ext.json()

    # Page 1 had selectable text; ONLY page 2 was scanned and OCR'd
    assert data["scanned_pages_detected"] == 1
    assert data["ocr_pages_processed"] == 1
    assert ocr_pages_called == [2]
    assert data["ocr_time_seconds"] >= 0.0
    assert any("OCR Recovered Content" in ch["title"] for ch in data["chapters_summary"])
