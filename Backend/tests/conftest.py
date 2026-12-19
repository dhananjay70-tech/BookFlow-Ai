"""Pytest fixtures providing isolated temp storage, SQLite DB, and sample PDF builders."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Iterator

import fitz  # PyMuPDF
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.config import get_settings
from app.database import init_db, reset_db_engine


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Configure isolated SQLite DB and storage directories per test."""
    db_file = tmp_path / "test_bookflow.db"
    upload_dir = tmp_path / "uploads"
    generated_dir = tmp_path / "generated"
    kdp_dir = tmp_path / "kdp_profiles"

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("GENERATED_DIR", str(generated_dir))
    monkeypatch.setenv("KDP_PROFILE_DIR", str(kdp_dir))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "10")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "1000")

    get_settings.cache_clear()
    reset_db_engine()
    init_db()
    yield tmp_path
    reset_db_engine()
    get_settings.cache_clear()


@pytest.fixture()
def client(isolated_env: Path) -> Iterator[TestClient]:
    """FastAPI TestClient backed by an isolated test database and storage dirs."""
    from app.main import create_app

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def build_sample_book_pdf(
    path: Path,
    *,
    title: str = "Automated Publishing Guide",
    author: str | None = "Jane Doe",
    include_image: bool = True,
    unicode_paragraph: str = "Multilingual check: café, naïve, हिन्दी, 日本語, Ελληνικά.",
) -> Path:
    """Create a multi-page book PDF with chapters, headings, optional image, and optional author metadata."""
    c = canvas.Canvas(str(path), pagesize=letter)
    if title:
        c.setTitle(title)
    if author:
        c.setAuthor(author)

    # Page 1: Title / Copyright front matter
    c.setFont("Helvetica-Bold", 20)
    c.drawString(72, 720, title)
    if author:
        c.setFont("Helvetica", 13)
        c.drawString(72, 690, f"By {author}")
    c.setFont("Helvetica", 10)
    c.drawString(72, 650, "Copyright 2026 BookFlow Press. All rights reserved.")
    c.showPage()

    # Page 2: Chapter 1 with heading, paragraphs, and optional image + caption
    c.setFont("Helvetica-Bold", 16)
    c.drawString(72, 730, "Chapter 1: Foundations of Digital Publishing")
    c.setFont("Helvetica", 11)
    c.drawString(72, 700, "Digital manuscripts require clean structure and semantic markup.")
    c.drawString(72, 680, "Preserving chapter order ensures readers navigate effortlessly across devices.")
    if include_image:
        img = Image.new("RGB", (180, 120), color=(36, 99, 185))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        c.drawImage(ImageReader(buf), 72, 520, width=180, height=120)
        c.drawString(72, 500, "Figure 1: Sample architecture diagram for eBook layout.")
    c.showPage()

    # Page 3: Chapter 2 with multilingual text
    c.setFont("Helvetica-Bold", 16)
    c.drawString(72, 730, "Chapter 2: Validation and Packaging")
    c.setFont("Helvetica", 11)
    c.drawString(72, 700, "EPUB 3 packages XHTML content, navigation documents, and cover art.")
    c.drawString(72, 680, unicode_paragraph[:80])
    c.showPage()

    # Page 4: Closing Epilogue
    c.setFont("Helvetica-Bold", 16)
    c.drawString(72, 730, "Epilogue")
    c.setFont("Helvetica", 11)
    c.drawString(72, 700, "Final reflections on streamlined publishing workflows.")
    c.showPage()
    c.save()
    return path


def build_mixed_scanned_pdf(path: Path) -> Path:
    """Create a 2-page PDF: page 1 has selectable text, page 2 is a pure scanned image page."""
    doc = fitz.open()

    # Page 1: Native selectable text
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text(
        (72, 100),
        "Chapter 1: Selectable Native Text\n"
        "This page contains plenty of selectable native PDF text so OCR should NOT run on page 1.",
        fontsize=12,
    )

    # Page 2: Pure scanned raster image covering page with zero selectable text
    p2 = doc.new_page(width=595, height=842)
    scan_img = Image.new("RGB", (800, 1100), color=(248, 248, 248))
    buf = io.BytesIO()
    scan_img.save(buf, format="PNG")
    p2.insert_image(fitz.Rect(20, 20, 575, 822), stream=buf.getvalue())

    doc.save(str(path))
    doc.close()
    return path
