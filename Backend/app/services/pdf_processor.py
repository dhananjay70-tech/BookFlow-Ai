"""Efficient page-by-page PDF text, layout, and image extraction using PyMuPDF."""

from __future__ import annotations

import hashlib
import logging
import re
import time
from pathlib import Path
from typing import Any, Callable

import fitz  # PyMuPDF

from app.services.ocr_service import OcrService
from app.utils.file_handler import get_job_images_dir

logger = logging.getLogger(__name__)

CAPTION_LINE_RE = re.compile(
    r"^(?:figure|fig\.?|image|photo|plate|table|chart|diagram)\s*\d*[\s:\.\-–—].{1,220}$",
    re.IGNORECASE,
)


class PdfProcessor:
    """Extracts page text, typography spans, TOC, metadata, and embedded images from a PDF."""

    def __init__(self, ocr_service: OcrService | None = None) -> None:
        self.ocr_service = ocr_service or OcrService()

    def extract_pdf(
        self,
        *,
        pdf_path: str | Path,
        job_id: str,
        ocr_mode: str = "auto",
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> dict[str, Any]:
        """Process a PDF page-by-page without holding all page bitmaps in memory."""
        source_path = Path(pdf_path)
        if not source_path.exists():
            raise FileNotFoundError(f"Source PDF not found: {source_path}")

        images_dir = get_job_images_dir(job_id)
        seen_image_hashes: dict[str, str] = {}
        pages_data: list[dict[str, Any]] = []
        extracted_images: list[dict[str, Any]] = []
        ocr_warnings: list[str] = []

        scanned_pages_detected = 0
        ocr_pages_processed = 0
        ocr_duration_seconds = 0.0
        total_words = 0

        with fitz.open(str(source_path)) as doc:
            total_pages = doc.page_count
            raw_meta = doc.metadata or {}
            verified_metadata = {
                "title": self._clean_meta(raw_meta.get("title")),
                "author": self._clean_meta(raw_meta.get("author")),
                "subject": self._clean_meta(raw_meta.get("subject")),
                "keywords": self._clean_meta(raw_meta.get("keywords")),
                "creator": self._clean_meta(raw_meta.get("creator")),
                "producer": self._clean_meta(raw_meta.get("producer")),
                "creation_date": self._clean_meta(raw_meta.get("creationDate")),
            }
            pdf_toc = [
                {"level": int(entry[0]), "title": str(entry[1]).strip(), "page_number": int(entry[2])}
                for entry in (doc.get_toc(simple=True) or [])
                if len(entry) >= 3 and str(entry[1]).strip()
            ]

            for page_idx in range(total_pages):
                page = doc.load_page(page_idx)
                page_number = page_idx + 1
                page_rect = page.rect
                page_area = max(1.0, float(page_rect.width * page_rect.height))

                text_dict = page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)
                blocks, plain_text = self._extract_blocks(text_dict)

                # Calculate raster image footprint & extract embedded images
                page_images_raw = page.get_images(full=True)
                image_coverage_ratio = self._estimate_image_coverage(page, page_images_raw, page_area)

                is_scanned = self.ocr_service.is_scanned_page_candidate(
                    extracted_text=plain_text,
                    image_count=len(page_images_raw),
                    image_coverage_ratio=image_coverage_ratio,
                )
                if is_scanned:
                    scanned_pages_detected += 1

                used_ocr = False
                ocr_engine: str | None = None
                should_ocr = (
                    (ocr_mode == "always")
                    or (ocr_mode == "auto" and is_scanned)
                )

                if should_ocr:
                    ocr_t0 = time.perf_counter()
                    ocr_res = self.ocr_service.ocr_pdf_page(page)
                    ocr_duration_seconds += max(0.0, time.perf_counter() - ocr_t0)
                    if ocr_res.used_ocr and ocr_res.text:
                        plain_text = ocr_res.text
                        blocks = self._blocks_from_ocr_text(ocr_res.text)
                        used_ocr = True
                        ocr_engine = ocr_res.engine
                        ocr_pages_processed += 1
                    elif ocr_res.warning and ocr_res.warning not in ocr_warnings:
                        ocr_warnings.append(ocr_res.warning)

                page_images = self._extract_page_images(
                    doc=doc,
                    page=page,
                    page_number=page_number,
                    images_dir=images_dir,
                    plain_text=plain_text,
                    seen_hashes=seen_image_hashes,
                )
                extracted_images.extend(page_images)

                words = plain_text.split()
                word_count = len(words)
                total_words += word_count

                pages_data.append(
                    {
                        "page_number": page_number,
                        "text": plain_text,
                        "char_count": len(plain_text),
                        "word_count": word_count,
                        "is_scanned_candidate": is_scanned,
                        "used_ocr": used_ocr,
                        "ocr_engine": ocr_engine,
                        "image_count": len(page_images),
                        "images": page_images,
                        "blocks": blocks,
                    }
                )

                page = None  # Free page memory promptly on large PDFs
                if progress_callback and (page_number == total_pages or page_number % 5 == 0):
                    progress_callback(page_number, total_pages)

        return {
            "total_pages": total_pages,
            "scanned_pages_detected": scanned_pages_detected,
            "ocr_pages_processed": ocr_pages_processed,
            "ocr_duration_seconds": round(ocr_duration_seconds, 4),
            "ocr_warnings": ocr_warnings,
            "word_count": total_words,
            "images_extracted": len(extracted_images),
            "verified_pdf_metadata": verified_metadata,
            "pdf_toc": pdf_toc,
            "images": extracted_images,
            "pages": pages_data,
        }

    @staticmethod
    def _clean_meta(value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        if text.lower() in {"anonymous", "unknown", "none", "null", "n/a", "unspecified", "untitled"}:
            return None
        return text

    @staticmethod
    def _extract_blocks(text_dict: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
        blocks_out: list[dict[str, Any]] = []
        paragraphs: list[str] = []

        for block in text_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            lines_out: list[dict[str, Any]] = []
            block_lines_text: list[str] = []

            for line in block.get("lines", []):
                spans = line.get("spans", [])
                line_text = "".join(span.get("text", "") for span in spans).strip()
                if not line_text:
                    continue
                max_size = max((float(s.get("size", 11.0)) for s in spans), default=11.0)
                is_bold = any(bool(int(s.get("flags", 0)) & 16) or "bold" in str(s.get("font", "")).lower() for s in spans)
                lines_out.append(
                    {
                        "text": line_text,
                        "font_size": round(max_size, 2),
                        "is_bold": is_bold,
                        "bbox": [round(float(v), 2) for v in line.get("bbox", [0, 0, 0, 0])],
                    }
                )
                block_lines_text.append(line_text)

            if block_lines_text:
                joined = " ".join(block_lines_text)
                paragraphs.append(joined)
                blocks_out.append(
                    {
                        "text": joined,
                        "lines": lines_out,
                        "bbox": [round(float(v), 2) for v in block.get("bbox", [0, 0, 0, 0])],
                    }
                )

        return blocks_out, "\n\n".join(paragraphs)

    @staticmethod
    def _blocks_from_ocr_text(text: str) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        for para in [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]:
            lines = [
                {"text": ln.strip(), "font_size": 11.0, "is_bold": False, "bbox": [0, 0, 0, 0]}
                for ln in para.splitlines()
                if ln.strip()
            ]
            if lines:
                blocks.append({"text": " ".join(l["text"] for l in lines), "lines": lines, "bbox": [0, 0, 0, 0]})
        return blocks

    @staticmethod
    def _estimate_image_coverage(
        page: fitz.Page,
        page_images_raw: list[Any],
        page_area: float,
    ) -> float:
        if not page_images_raw:
            return 0.0
        covered = 0.0
        for img_info in page_images_raw:
            xref = img_info[0]
            try:
                for rect in page.get_image_rects(xref):
                    covered += max(0.0, float(rect.width * rect.height))
            except Exception:
                continue
        return min(1.0, covered / page_area)

    def _extract_page_images(
        self,
        *,
        doc: fitz.Document,
        page: fitz.Page,
        page_number: int,
        images_dir: Path,
        plain_text: str,
        seen_hashes: dict[str, str],
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        captions = [
            ln.strip() for ln in plain_text.splitlines() if CAPTION_LINE_RE.match(ln.strip())
        ]
        caption_idx = 0

        for idx, img_info in enumerate(page.get_images(full=True), start=1):
            xref = img_info[0]
            try:
                base_img = doc.extract_image(xref)
            except Exception:
                continue

            if not base_img or not base_img.get("image"):
                continue

            width = int(base_img.get("width", 0))
            height = int(base_img.get("height", 0))
            # Filter tiny decorative bullets/1px artifacts
            if width < 24 or height < 24:
                continue

            raw_bytes: bytes = base_img["image"]
            ext = str(base_img.get("ext", "png")).lower()
            if ext not in {"png", "jpg", "jpeg", "webp", "gif"}:
                ext = "png"

            img_hash = hashlib.sha256(raw_bytes).hexdigest()
            if img_hash in seen_hashes:
                # Skip duplicate embedded logos/watermarks across pages
                continue

            image_id = f"p{page_number}_img{idx}"
            filename = f"{image_id}.{ext}"
            out_path = images_dir / filename
            out_path.write_bytes(raw_bytes)
            seen_hashes[img_hash] = filename

            caption = None
            if caption_idx < len(captions):
                caption = captions[caption_idx]
                caption_idx += 1

            results.append(
                {
                    "image_id": image_id,
                    "page_number": page_number,
                    "filename": filename,
                    "relative_path": f"images/{filename}",
                    "width": width,
                    "height": height,
                    "ext": ext,
                    "caption": caption,
                }
            )

        return results
