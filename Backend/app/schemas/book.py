"""Pydantic schemas for AI metadata, EPUB generation, cover generation, validation, and KDP publishing."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class AIDisclosureInfo(BaseModel):
    ai_generated_text: bool = False
    ai_generated_images: bool = False
    ai_assisted_metadata: bool = True
    disclosure_notes: str = (
        "Original PDF manuscript text preserved without AI rewriting; "
        "Gemini AI used only for marketing/catalog metadata suggestions unless noted otherwise."
    )


class MetadataProvenance(BaseModel):
    verified_from_pdf: dict[str, Any] = Field(default_factory=dict)
    ai_generated_fields: list[str] = Field(default_factory=list)
    user_overridden_fields: list[str] = Field(default_factory=list)


class GeminiMetadataOutput(BaseModel):
    """Strict structured output validated from Gemini AI JSON response."""

    title: str = Field(..., min_length=1, max_length=200)
    subtitle: str | None = Field(default=None, max_length=250)
    description: str = Field(..., min_length=20, max_length=4000)
    author: str | None = Field(
        default=None,
        max_length=150,
        description="Author name ONLY if explicitly verified in the source document; null otherwise.",
    )
    keywords: list[str] = Field(default_factory=list, max_length=7)
    suggested_categories: list[str] = Field(default_factory=list, max_length=3)
    language: str = Field(default="en", min_length=2, max_length=12)

    @field_validator("keywords", mode="before")
    @classmethod
    def _clean_keywords(cls, v: Any) -> list[str]:
        if not v:
            return []
        cleaned = [str(item).strip()[:50] for item in v if str(item).strip()]
        # Deduplicate preserving order, max 7 KDP keywords
        seen: set[str] = set()
        unique: list[str] = []
        for kw in cleaned:
            lowered = kw.lower()
            if lowered not in seen:
                seen.add(lowered)
                unique.append(kw)
            if len(unique) == 7:
                break
        return unique

    @field_validator("suggested_categories", mode="before")
    @classmethod
    def _clean_categories(cls, v: Any) -> list[str]:
        if not v:
            return []
        return [str(item).strip()[:120] for item in v if str(item).strip()][:3]


class BookMetadata(BaseModel):
    title: str
    subtitle: str | None = None
    description: str
    author: str | None = None
    keywords: list[str] = Field(default_factory=list)
    suggested_categories: list[str] = Field(default_factory=list)
    language: str = "en"
    ai_disclosure: AIDisclosureInfo = Field(default_factory=AIDisclosureInfo)
    provenance: MetadataProvenance = Field(default_factory=MetadataProvenance)
    source_model: str | None = None
    generation_mode: str = "gemini"  # gemini | deterministic_fallback | user_edited


class MetadataRequest(BaseModel):
    force: bool = False
    author_override: str | None = Field(default=None, max_length=150)
    title_override: str | None = Field(default=None, max_length=200)
    subtitle_override: str | None = Field(default=None, max_length=250)
    description_override: str | None = Field(default=None, max_length=4000)
    keywords_override: list[str] | None = Field(default=None, max_length=7)
    categories_override: list[str] | None = Field(default=None, max_length=3)
    language_override: str | None = Field(default=None, max_length=12)


class MetadataResponse(BaseModel):
    job_id: str
    status: str
    current_stage: str
    progress: float
    metadata: BookMetadata
    ai_processing_time_seconds: float
    resumed_from_checkpoint: bool = False


class CoverRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    subtitle: str | None = Field(default=None, max_length=250)
    author: str | None = Field(default=None, max_length=150)
    theme: Literal["midnight", "ivory", "forest", "crimson", "slate"] = "midnight"
    accent_color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    force: bool = False


class CoverResponse(BaseModel):
    job_id: str
    status: str
    current_stage: str
    progress: float
    cover_path: str
    width: int
    height: int
    format: str
    file_size_bytes: int
    theme: str
    cover_generation_time_seconds: float
    replaced_by_user: bool = False


class EpubRequest(BaseModel):
    include_title_page: bool = True
    include_copyright_page: bool = True
    include_toc: bool = True
    include_closing_section: bool = True
    copyright_holder: str | None = Field(default=None, max_length=180)
    copyright_year: str | None = Field(default=None, max_length=16)
    closing_note: str | None = Field(default=None, max_length=2000)
    force: bool = False


class EpubResponse(BaseModel):
    job_id: str
    status: str
    current_stage: str
    progress: float
    generated_epub_path: str
    file_size_bytes: int
    chapter_count: int
    image_count: int
    has_cover: bool
    epub_generation_time_seconds: float
    resumed_from_checkpoint: bool = False


class ValidationResponse(BaseModel):
    job_id: str
    status: str
    current_stage: str
    progress: float
    passed: bool
    epub_valid: bool
    cover_valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    checks: dict[str, Any] = Field(default_factory=dict)
    external_validator: dict[str, Any] = Field(default_factory=dict)
    validation_time_seconds: float


class KdpPublishRequest(BaseModel):
    confirm_start: bool = Field(
        default=False,
        description="Must be true to confirm starting KDP browser automation.",
    )
    dry_run: bool = Field(
        default=False,
        description="If true, validates workflow readiness without opening/submitting live Amazon KDP.",
    )
    marketplace: str = "Amazon.com"
    territories: Literal["worldwide", "individual"] = "worldwide"
    kdp_select: bool = False
    royalty_plan: Literal["35%", "70%"] = "70%"
    list_price_usd: float = Field(default=9.99, ge=0.99, le=200.0)
    rights_confirmed: bool = Field(
        default=False,
        description="User confirms holding necessary publishing rights.",
    )
    ai_disclosure_confirmed: bool = Field(
        default=False,
        description="User confirms accuracy of KDP AI-content disclosure answers.",
    )
    headless: bool | None = None
    is_adult_content: bool | None = Field(
        default=None,
        description=(
            "User's explicit answer to KDP's Sexually Explicit Images or Title question, "
            "which also gates category selection as the Adult-only declaration; None means unanswered."
        ),
    )


class KdpConfirmSubmitRequest(BaseModel):
    confirm_final_submit: bool = Field(
        ...,
        description="Explicit final confirmation to submit the KDP eBook (or false to keep as draft).",
    )
    notes: str | None = Field(default=None, max_length=500)


class KdpPublishResponse(BaseModel):
    job_id: str
    status: str
    current_stage: str
    submission_status: str
    amazon_approval_status: str
    message: str
    kdp_title_id: str | None = None
    confirmation_reference: str | None = None
    requires_user_action: bool = False
    action_prompt: str | None = None
    screenshot_paths: list[str] = Field(default_factory=list)
    kdp_automation_time_seconds: float = 0.0
    attempt_id: str | None = None
    attempt_started_at: str | None = None
    attempt_finished_at: str | None = None
