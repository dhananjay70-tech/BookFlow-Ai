"""OCR detection and text extraction service for scanned PDF pages."""

from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
from PIL import Image

from app.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class OcrPageResult:
    text: str
    used_ocr: bool
    engine: str | None = None
    warning: str | None = None


class OcrService:
    """Runs OCR selectively on scanned or image-only PDF pages."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._tesseract_path = self._resolve_tesseract_path()

    def _resolve_tesseract_path(self) -> str | None:
        configured = (self.settings.tesseract_cmd or "").strip()
        if configured and Path(configured).exists():
            return configured

        on_path = shutil.which("tesseract")
        if on_path:
            return on_path

        common_windows_paths = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ]
        for candidate in common_windows_paths:
            if os.path.exists(candidate):
                return candidate
        return None

    @property
    def is_tesseract_available(self) -> bool:
        if self.settings.ocr_engine.lower() == "disabled":
            return False
        if self._tesseract_path is None:
            return False
        try:
            import pytesseract  # noqa: F401

            return True
        except ImportError:
            return False

    def is_scanned_page_candidate(
        self,
        *,
        extracted_text: str,
        image_count: int,
        image_coverage_ratio: float,
    ) -> bool:
        """Determine whether a PDF page appears to be a scanned image page needing OCR."""
        cleaned_len = len("".join(extracted_text.split()))
        threshold = self.settings.scanned_text_threshold

        # Has substantial selectable text already -> not scanned
        if cleaned_len >= threshold:
            return False

        # Very little text AND contains image(s) or significant raster area -> scanned candidate
        if image_count > 0 and (image_coverage_ratio >= 0.15 or cleaned_len < threshold):
            return True

        return False

    def ocr_pdf_page(self, page: fitz.Page, dpi: int | None = None) -> OcrPageResult:
        """Render a PyMuPDF page to a bitmap and extract text with Tesseract OCR."""
        if self.settings.ocr_engine.lower() == "disabled":
            return OcrPageResult(
                text="",
                used_ocr=False,
                engine=None,
                warning="OCR is disabled by configuration (OCR_ENGINE=disabled).",
            )

        if not self.is_tesseract_available:
            return OcrPageResult(
                text="",
                used_ocr=False,
                engine=None,
                warning=(
                    "Scanned page detected, but Tesseract OCR binary is unavailable. "
                    "Install Tesseract OCR and set TESSERACT_CMD if not on PATH."
                ),
            )

        import pytesseract

        if self._tesseract_path:
            pytesseract.pytesseract.tesseract_cmd = self._tesseract_path

        render_dpi = dpi or self.settings.ocr_dpi
        pix: fitz.Pixmap | None = None
        try:
            pix = page.get_pixmap(dpi=render_dpi, alpha=False)
            mode = "RGB" if pix.n >= 3 else "L"
            img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
            ocr_text: str = pytesseract.image_to_string(img)
            return OcrPageResult(
                text=ocr_text.strip(),
                used_ocr=True,
                engine="tesseract",
                warning=None,
            )
        except Exception as exc:
            logger.warning("OCR failed on page %s: %s", page.number + 1, exc)
            return OcrPageResult(
                text="",
                used_ocr=False,
                engine="tesseract",
                warning=f"OCR failed on page {page.number + 1}: {exc}",
            )
        finally:
            pix = None

    def capabilities(self) -> dict[str, Any]:
        return {
            "ocr_engine_setting": self.settings.ocr_engine,
            "tesseract_available": self.is_tesseract_available,
            "tesseract_path_configured": bool(self._tesseract_path),
        }
