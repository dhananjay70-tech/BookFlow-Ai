"""Tests for Pillow cover generation/replacement, EPUB 3 generation, download, and validation."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.services.epub_validator import EpubValidator
from tests.conftest import build_sample_book_pdf


def _prepare_extracted_and_manual_metadata(client: TestClient, pdf_path: Path) -> str:
    with pdf_path.open("rb") as f:
        job_id = client.post("/api/upload", files={"file": ("book.pdf", f, "application/pdf")}).json()["job_id"]
    assert client.post(f"/api/extract/{job_id}").status_code == 200

    meta_resp = client.post(
        f"/api/metadata/{job_id}",
        json={
            "title_override": "Automated Publishing Guide",
            "subtitle_override": "End-to-End EPUB & KDP Edition",
            "description_override": "Complete technical handbook covering automated PDF-to-EPUB workflows.",
            "author_override": "Jane Doe",
            "keywords_override": ["epub", "kdp", "publishing"],
            "categories_override": ["Technology & Engineering / General"],
        },
    )
    assert meta_resp.status_code == 200
    return job_id


def test_cover_generation_preview_and_replacement(client: TestClient, tmp_path: Path) -> None:
    pdf_path = build_sample_book_pdf(tmp_path / "book.pdf")
    job_id = _prepare_extracted_and_manual_metadata(client, pdf_path)

    cov = client.post(f"/api/cover/{job_id}", json={"theme": "forest"})
    assert cov.status_code == 200
    cov_data = cov.json()
    assert cov_data["width"] == 1600
    assert cov_data["height"] == 2560
    assert cov_data["replaced_by_user"] is False

    # Preview endpoint serves JPEG
    preview = client.get(f"/api/cover/{job_id}")
    assert preview.status_code == 200
    assert preview.headers["content-type"].startswith("image/jpeg")

    # User replaces cover with custom PNG
    custom_img = Image.new("RGBA", (1200, 1920), color=(20, 60, 110, 255))
    buf = io.BytesIO()
    custom_img.save(buf, format="PNG")
    rep = client.post(
        f"/api/cover/{job_id}/upload",
        files={"file": ("my_cover.png", buf.getvalue(), "image/png")},
    )
    assert rep.status_code == 200
    assert rep.json()["replaced_by_user"] is True
    assert rep.json()["width"] == 1200

    # Too-small cover rejected
    tiny_buf = io.BytesIO()
    Image.new("RGB", (100, 100)).save(tiny_buf, format="PNG")
    bad_rep = client.post(
        f"/api/cover/{job_id}/upload",
        files={"file": ("tiny.png", tiny_buf.getvalue(), "image/png")},
    )
    assert bad_rep.status_code == 400


def test_epub_generation_validation_and_download(client: TestClient, tmp_path: Path) -> None:
    pdf_path = build_sample_book_pdf(
        tmp_path / "unicode_book.pdf",
        unicode_paragraph="Unicode content: café naïve — हिन्दी & 日本語.",
    )
    job_id = _prepare_extracted_and_manual_metadata(client, pdf_path)

    assert client.post(f"/api/cover/{job_id}").status_code == 200

    epub_resp = client.post(f"/api/epub/{job_id}")
    assert epub_resp.status_code == 200
    epub_data = epub_resp.json()
    assert epub_data["chapter_count"] >= 2
    assert epub_data["image_count"] >= 1
    assert epub_data["has_cover"] is True

    # Validate EPUB + cover
    val_resp = client.post(f"/api/validate/{job_id}")
    assert val_resp.status_code == 200
    val_data = val_resp.json()
    assert val_data["passed"] is True
    assert val_data["epub_valid"] is True
    assert val_data["cover_valid"] is True
    assert val_data["checks"]["nav_present"] is True
    assert val_data["checks"]["mimetype_valid"] is True

    # Download generated EPUB
    dl = client.get(f"/api/books/{job_id}/download")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/epub+zip"
    assert len(dl.content) > 1000

    # Verify archive structure directly
    with zipfile.ZipFile(io.BytesIO(dl.content), "r") as zf:
        names = zf.namelist()
        assert "mimetype" in names
        assert any("title_page.xhtml" in n for n in names)
        assert any("copyright.xhtml" in n for n in names)
        assert any("closing.xhtml" in n for n in names)


def test_validator_detects_missing_chapters_and_corrupt_epub(tmp_path: Path) -> None:
    bad_epub = tmp_path / "broken.epub"
    bad_epub.write_bytes(b"not a zip archive")
    res = EpubValidator().validate(epub_path=bad_epub, expected_chapters=3)
    assert res["passed"] is False
    assert res["epub_valid"] is False
    assert len(res["errors"]) >= 1
