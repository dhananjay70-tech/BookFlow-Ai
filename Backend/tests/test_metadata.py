"""Tests for Gemini AI metadata generation, author verification, compact digest, and provenance."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.services.ai_metadata import AiMetadataService
from tests.conftest import build_sample_book_pdf


class FakeGeminiClient:
    """Mocked google-genai client capturing the prompt to verify compact digest usage."""

    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.captured_prompts: list[str] = []
        self.models = self

    def generate_content(self, *, model: str, contents: str, config=None):
        self.captured_prompts.append(contents)
        return SimpleNamespace(text=json.dumps(self.payload))


def test_metadata_fails_honestly_when_gemini_key_missing(client: TestClient, tmp_path: Path) -> None:
    pdf_path = build_sample_book_pdf(tmp_path / "book.pdf")
    with pdf_path.open("rb") as f:
        job_id = client.post("/api/upload", files={"file": ("book.pdf", f, "application/pdf")}).json()["job_id"]
    client.post(f"/api/extract/{job_id}")

    resp = client.post(f"/api/metadata/{job_id}")
    assert resp.status_code == 503
    assert "GEMINI_API_KEY" in resp.json()["detail"]


def test_metadata_generation_with_mocked_gemini_and_no_invented_author(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    # Build PDF with NO author anywhere in metadata or text
    pdf_path = build_sample_book_pdf(
        tmp_path / "anon.pdf",
        title="Mystery Manuscript",
        author=None,
    )
    with pdf_path.open("rb") as f:
        job_id = client.post("/api/upload", files={"file": ("anon.pdf", f, "application/pdf")}).json()["job_id"]
    client.post(f"/api/extract/{job_id}")

    # Gemini hallucinates an author; backend must reject/strip unverified author!
    fake_client = FakeGeminiClient(
        {
            "title": "Mystery Manuscript",
            "subtitle": "A Technical Handbook",
            "description": "A comprehensive guide covering digital workflows and packaging validation.",
            "author": "Hallucinated Author Name",
            "keywords": ["publishing", "epub", "kdp", "publishing"],
            "suggested_categories": ["Computers / Electronic Publishing"],
            "language": "en",
        }
    )

    monkeypatch.setattr(
        AiMetadataService,
        "_get_client",
        lambda self: fake_client,
    )

    resp = client.post(f"/api/metadata/{job_id}")
    assert resp.status_code == 200
    data = resp.json()
    meta = data["metadata"]

    assert meta["title"] == "Mystery Manuscript"
    # Never invent author when absent in PDF
    assert meta["author"] is None
    # Deduplicated keywords
    assert meta["keywords"] == ["publishing", "epub", "kdp"]
    assert meta["ai_disclosure"]["ai_generated_text"] is False
    assert meta["ai_disclosure"]["ai_assisted_metadata"] is True
    assert "title" in meta["provenance"]["ai_generated_fields"]
    # Compact digest sent instead of huge raw payload
    assert len(fake_client.captured_prompts) == 1
    assert len(fake_client.captured_prompts[0]) <= 13000
