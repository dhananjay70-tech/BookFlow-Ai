"""Gemini AI structured book metadata generation with strict provenance & KDP compliance."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from google import genai
from google.genai import types

from app.config import get_settings
from app.schemas.book import (
    AIDisclosureInfo,
    BookMetadata,
    GeminiMetadataOutput,
    MetadataProvenance,
    MetadataRequest,
)

logger = logging.getLogger(__name__)


class MetadataConfigurationError(RuntimeError):
    """Raised when Gemini API key is missing and manual metadata overrides were not supplied."""


SYSTEM_INSTRUCTION = (
    "You are a professional Amazon Kindle Direct Publishing (KDP) metadata specialist. "
    "Given a compact digest of a book (verified PDF metadata, front-matter excerpt, and chapter summaries), "
    "return structured JSON metadata for Kindle publishing.\n"
    "Rules:\n"
    "1. NEVER invent or guess an author name. Only set 'author' if it is explicitly stated in Verified PDF Author "
    "or clearly printed as the author in the front-matter excerpt; otherwise return null.\n"
    "2. Preserve the book's actual subject matter and tone without fabricating claims.\n"
    "3. Produce concise, high-signal KDP keywords (max 7) and BISAC-style categories (max 3).\n"
    "4. Detect the primary ISO 639-1 language code (e.g., 'en', 'es', 'fr', 'de', 'hi')."
)


def _strip_code_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


class AiMetadataService:
    """Generates and validates structured book metadata using Google's Gemini API."""

    def __init__(self, client: Any | None = None) -> None:
        self.settings = get_settings()
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        api_key = (self.settings.gemini_api_key or "").strip()
        if not api_key:
            raise MetadataConfigurationError(
                "GEMINI_API_KEY is not configured. Add GEMINI_API_KEY to .env or supply manual metadata overrides."
            )
        return genai.Client(api_key=api_key)

    def generate_metadata(
        self,
        *,
        analysis: dict[str, Any],
        request: MetadataRequest | None = None,
    ) -> BookMetadata:
        req = request or MetadataRequest()
        verified_info = dict(analysis.get("verified_document_info", {}))
        verified_author = verified_info.get("author")
        verified_title = verified_info.get("title")
        detected_language = analysis.get("detected_language") or "en"

        # If user supplied explicit title & description manually, allow bypassing Gemini cleanly
        if req.title_override and req.description_override and not (self.settings.gemini_api_key or "").strip() and self._client is None:
            return self._assemble_metadata(
                ai_output=GeminiMetadataOutput(
                    title=req.title_override,
                    subtitle=req.subtitle_override,
                    description=req.description_override,
                    author=req.author_override or verified_author,
                    keywords=req.keywords_override or [],
                    suggested_categories=req.categories_override or [],
                    language=req.language_override or detected_language,
                ),
                verified_info=verified_info,
                request=req,
                source_model=None,
                generation_mode="user_provided",
                ai_assisted=False,
            )

        client = self._get_client()
        digest = str(analysis.get("ai_digest") or "").strip()
        if not digest:
            raise ValueError("Document analysis digest is empty; run PDF extraction first.")

        prompt = (
            "Generate Kindle Direct Publishing (KDP) JSON metadata from the following compact document digest.\n\n"
            f"{digest}"
        )

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
            response_mime_type="application/json",
            response_schema=GeminiMetadataOutput,
        )

        response = client.models.generate_content(
            model=self.settings.gemini_model,
            contents=prompt,
            config=config,
        )

        raw_text = getattr(response, "text", None)
        if not raw_text and getattr(response, "parsed", None) is not None:
            parsed = response.parsed
            if isinstance(parsed, GeminiMetadataOutput):
                ai_out = parsed
            else:
                ai_out = GeminiMetadataOutput.model_validate(parsed)
        else:
            if not raw_text:
                raise RuntimeError("Gemini returned an empty response.")
            cleaned_json = _strip_code_fences(raw_text)
            ai_out = GeminiMetadataOutput.model_validate_json(cleaned_json)

        # Guard against AI-invented author details when PDF had no verified author
        if ai_out.author and not verified_author:
            # Allow only if AI author string appears explicitly in the front-matter excerpt
            front_lower = digest[:3000].lower()
            if ai_out.author.strip().lower() not in front_lower:
                ai_out.author = None

        return self._assemble_metadata(
            ai_output=ai_out,
            verified_info=verified_info,
            request=req,
            source_model=self.settings.gemini_model,
            generation_mode="gemini",
            ai_assisted=True,
        )

    @staticmethod
    def _assemble_metadata(
        *,
        ai_output: GeminiMetadataOutput,
        verified_info: dict[str, Any],
        request: MetadataRequest,
        source_model: str | None,
        generation_mode: str,
        ai_assisted: bool,
    ) -> BookMetadata:
        verified_author = verified_info.get("author")
        overridden: list[str] = []
        ai_fields: list[str] = []

        def pick(field_name: str, override_val: Any, ai_val: Any) -> Any:
            if override_val is not None:
                overridden.append(field_name)
                return override_val
            if ai_assisted and ai_val is not None:
                ai_fields.append(field_name)
            return ai_val

        title = pick("title", request.title_override, ai_output.title)
        subtitle = pick("subtitle", request.subtitle_override, ai_output.subtitle)
        description = pick("description", request.description_override, ai_output.description)
        keywords = pick("keywords", request.keywords_override, ai_output.keywords)
        categories = pick("suggested_categories", request.categories_override, ai_output.suggested_categories)
        language = pick("language", request.language_override, ai_output.language)

        # Author strictly comes from override or verified document evidence
        if request.author_override is not None:
            author = request.author_override.strip() or None
            overridden.append("author")
        else:
            author = verified_author or ai_output.author

        return BookMetadata(
            title=title,
            subtitle=subtitle,
            description=description,
            author=author,
            keywords=keywords,
            suggested_categories=categories,
            language=language or "en",
            ai_disclosure=AIDisclosureInfo(
                ai_generated_text=False,
                ai_generated_images=False,
                ai_assisted_metadata=ai_assisted,
            ),
            provenance=MetadataProvenance(
                verified_from_pdf={
                    k: v for k, v in verified_info.items() if v is not None
                },
                ai_generated_fields=ai_fields,
                user_overridden_fields=overridden,
            ),
            source_model=source_model,
            generation_mode=generation_mode,
        )
