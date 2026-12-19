"""Pydantic schemas for PDF upload and extraction endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class UploadResponse(BaseModel):
    job_id: str
    original_filename: str
    file_size_bytes: int
    status: str
    current_stage: str
    progress: float
    upload_time_seconds: float
    created_at: datetime


class ExtractionRequest(BaseModel):
    ocr_mode: Literal["auto", "always", "never"] = "auto"
    force: bool = False
    background: bool = False


class ExtractedImageInfo(BaseModel):
    image_id: str
    page_number: int
    filename: str
    relative_path: str
    width: int
    height: int
    ext: str
    caption: str | None = None


class ExtractedHeading(BaseModel):
    level: int
    title: str
    page_number: int
    source: str = "heuristic"  # toc | font | pattern


class ExtractedPageInfo(BaseModel):
    page_number: int
    char_count: int
    word_count: int
    is_scanned_candidate: bool
    used_ocr: bool
    ocr_engine: str | None = None
    image_count: int
    text_preview: str


class ChapterData(BaseModel):
    chapter_index: int
    title: str
    start_page: int
    end_page: int
    word_count: int
    paragraphs: list[str] = Field(default_factory=list)
    images: list[ExtractedImageInfo] = Field(default_factory=list)


class ExtractionResponse(BaseModel):
    job_id: str
    status: str
    current_stage: str
    progress: float
    total_pages: int
    scanned_pages_detected: int
    ocr_pages_processed: int
    ocr_warnings: list[str] = Field(default_factory=list)
    images_extracted: int
    chapters_detected: int
    word_count: int
    verified_pdf_metadata: dict[str, str | None] = Field(default_factory=dict)
    headings: list[ExtractedHeading] = Field(default_factory=list)
    chapters_summary: list[dict[str, int | str]] = Field(default_factory=list)
    extraction_time_seconds: float
    ocr_time_seconds: float
    analysis_time_seconds: float
    resumed_from_checkpoint: bool = False
