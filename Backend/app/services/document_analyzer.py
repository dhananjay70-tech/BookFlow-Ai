"""Analyzes extracted PDF structure into chapters, headings, verified provenance, and compact AI digests."""

from __future__ import annotations

import re
import statistics
from typing import Any

CHAPTER_PATTERN_RE = re.compile(
    r"^(?:"
    r"(?:chapter|part|book|section)\s+(?:\d+|[ivxlcdm]+)(?:\s*[:.\-–—]\s*.+)?|"
    r"(?:prologue|epilogue|introduction|preface|foreword|afterword|conclusion|"
    r"acknowledgments?|acknowledgements?|about the author|appendix(?:\s+[a-z0-9]+)?)"
    r")$",
    re.IGNORECASE,
)

AUTHOR_LINE_RE = re.compile(
    r"^(?:by|written\s+by|author\s*:)\s+([A-Z][A-Za-z.'\-]+(?:\s+[A-Z][A-Za-z.'\-]+){0,4})$",
    re.MULTILINE,
)

COPYRIGHT_RE = re.compile(
    r"(?:copyright|©)\s*(?:\(c\))?\s*(\d{4})\s*(?:by\s+)?([^\n\r,.]{2,80})?",
    re.IGNORECASE,
)

CLOSING_TITLE_RE = re.compile(
    r"^(?:epilogue|afterword|conclusion|acknowledgments?|acknowledgements?|about the author|appendix|index|glossary)",
    re.IGNORECASE,
)

FRONT_MATTER_RE = re.compile(
    r"^(?:title page|copyright|dedication|table of contents|contents|preface|foreword)$",
    re.IGNORECASE,
)


class DocumentAnalyzer:
    """Segments extracted pages into ordered chapters and produces compact Gemini digests."""

    def analyze(self, extraction: dict[str, Any]) -> dict[str, Any]:
        pages: list[dict[str, Any]] = extraction.get("pages", [])
        pdf_toc: list[dict[str, Any]] = extraction.get("pdf_toc", [])
        verified_pdf_meta: dict[str, Any] = dict(extraction.get("verified_pdf_metadata", {}))

        body_font_size = self._estimate_body_font_size(pages)
        headings = self._detect_headings(pages, pdf_toc, body_font_size)
        chapters, front_matter, closing_sections = self._segment_chapters(pages, headings)

        # Verify author/title/copyright strictly from source PDF evidence
        front_text = "\n".join(p.get("text", "") for p in pages[:3])
        verified_author = verified_pdf_meta.get("author")
        if not verified_author:
            match = AUTHOR_LINE_RE.search(front_text)
            if match:
                candidate = match.group(1).strip()
                if 2 <= len(candidate) <= 80:
                    verified_author = candidate

        copyright_year = None
        copyright_holder = None
        c_match = COPYRIGHT_RE.search(front_text)
        if c_match:
            copyright_year = c_match.group(1)
            holder = (c_match.group(2) or "").strip()
            if holder and not holder.lower().startswith("all rights"):
                copyright_holder = holder

        verified_info = {
            "title": verified_pdf_meta.get("title"),
            "author": verified_author,
            "subject": verified_pdf_meta.get("subject"),
            "keywords": verified_pdf_meta.get("keywords"),
            "copyright_year": copyright_year,
            "copyright_holder": copyright_holder or verified_author,
        }

        total_pages = int(extraction.get("total_pages", len(pages)))
        scanned_pages = int(extraction.get("scanned_pages_detected", 0))
        is_predominantly_scanned = total_pages > 0 and (scanned_pages / total_pages) >= 0.5

        detected_language = self._detect_language_hint(pages)

        analysis = {
            "total_pages": total_pages,
            "word_count": int(extraction.get("word_count", 0)),
            "is_predominantly_scanned": is_predominantly_scanned,
            "scanned_pages_detected": scanned_pages,
            "ocr_pages_processed": int(extraction.get("ocr_pages_processed", 0)),
            "body_font_size": body_font_size,
            "detected_language": detected_language,
            "verified_document_info": verified_info,
            "headings": headings,
            "front_matter_paragraphs": front_matter,
            "chapters": chapters,
            "closing_sections": closing_sections,
        }
        digest = self.build_ai_digest(extraction=extraction, analysis=analysis)
        analysis["ai_digest"] = digest
        analysis["digest_char_count"] = len(digest)
        return analysis

    @staticmethod
    def _estimate_body_font_size(pages: list[dict[str, Any]]) -> float:
        sizes: list[float] = []
        for page in pages[:25]:
            for block in page.get("blocks", []):
                for line in block.get("lines", []):
                    text = line.get("text", "")
                    if len(text) >= 20:
                        sizes.append(float(line.get("font_size", 11.0)))
        if not sizes:
            return 11.0
        return round(float(statistics.median(sizes)), 2)

    def _detect_headings(
        self,
        pages: list[dict[str, Any]],
        pdf_toc: list[dict[str, Any]],
        body_font_size: float,
    ) -> list[dict[str, Any]]:
        if pdf_toc:
            # Prefer embedded PDF outline when it provides real chapter/section entries
            normalized_toc = []
            for item in pdf_toc:
                title = item.get("title", "").strip()
                page_num = int(item.get("page_number", 1))
                if title and page_num >= 1:
                    normalized_toc.append(
                        {
                            "level": max(1, min(3, int(item.get("level", 1)))),
                            "title": title[:160],
                            "page_number": page_num,
                            "source": "toc",
                        }
                    )
            if normalized_toc:
                return normalized_toc

        detected: list[dict[str, Any]] = []
        seen_keys: set[tuple[int, str]] = set()

        for page in pages:
            page_num = int(page["page_number"])
            for block in page.get("blocks", []):
                for line in block.get("lines", []):
                    text = line.get("text", "").strip()
                    if not text or len(text) > 120 or len(text) < 3:
                        continue
                    font_size = float(line.get("font_size", body_font_size))
                    is_bold = bool(line.get("is_bold", False))

                    is_pattern = bool(CHAPTER_PATTERN_RE.match(text))
                    is_large_font = font_size >= (body_font_size + 2.0) and len(text.split()) <= 14
                    is_bold_short = is_bold and font_size >= (body_font_size + 0.5) and len(text.split()) <= 10 and not text.endswith(".")

                    if is_pattern or is_large_font or is_bold_short:
                        # Skip noisy running page numbers or single-word punctuation
                        if text.isdigit():
                            continue
                        level = 1 if (is_pattern or font_size >= body_font_size + 4.0) else 2
                        key = (page_num, text.lower())
                        if key not in seen_keys:
                            seen_keys.add(key)
                            detected.append(
                                {
                                    "level": level,
                                    "title": text,
                                    "page_number": page_num,
                                    "source": "pattern" if is_pattern else "font",
                                }
                            )
        return detected

    def _segment_chapters(
        self,
        pages: list[dict[str, Any]],
        headings: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str], list[dict[str, Any]]]:
        if not pages:
            return [], [], []

        level1_headings = [h for h in headings if h.get("level", 1) == 1]
        if not level1_headings:
            level1_headings = headings

        # Map page_number -> headings starting on that page
        headings_by_page: dict[int, list[dict[str, Any]]] = {}
        for h in level1_headings:
            headings_by_page.setdefault(int(h["page_number"]), []).append(h)

        front_matter_paragraphs: list[str] = []
        chapters: list[dict[str, Any]] = []
        closing_sections: list[dict[str, Any]] = []

        current_chapter: dict[str, Any] | None = None
        seen_chapter_title_on_page: set[str] = set()

        def flush_chapter() -> None:
            nonlocal current_chapter
            if current_chapter is None:
                return
            if current_chapter["paragraphs"] or current_chapter["images"]:
                joined = " ".join(current_chapter["paragraphs"])
                current_chapter["word_count"] = len(joined.split())
                if CLOSING_TITLE_RE.match(current_chapter["title"]):
                    closing_sections.append(current_chapter)
                else:
                    chapters.append(current_chapter)
            current_chapter = None

        for page in pages:
            page_num = int(page["page_number"])
            page_headings = headings_by_page.get(page_num, [])
            page_text = page.get("text", "")
            page_paragraphs = [p.strip() for p in re.split(r"\n{2,}", page_text) if p.strip()]
            page_images = list(page.get("images", []))

            if page_headings:
                # Start new chapter at the primary heading on this page
                primary = page_headings[0]
                title = primary["title"].strip()

                if FRONT_MATTER_RE.match(title) and not chapters:
                    front_matter_paragraphs.extend(page_paragraphs)
                    continue

                flush_chapter()
                current_chapter = {
                    "chapter_index": len(chapters) + len(closing_sections) + 1,
                    "title": title,
                    "start_page": page_num,
                    "end_page": page_num,
                    "word_count": 0,
                    "paragraphs": [],
                    "images": [],
                }
                seen_chapter_title_on_page = {title.lower()}
                for para in page_paragraphs:
                    # Avoid duplicating exact chapter title as the very first paragraph
                    if para.strip().lower() in seen_chapter_title_on_page and not current_chapter["paragraphs"]:
                        seen_chapter_title_on_page.discard(para.strip().lower())
                        continue
                    current_chapter["paragraphs"].append(para)
                current_chapter["images"].extend(page_images)
            else:
                if current_chapter is None:
                    # Content before first detected chapter heading
                    if page_num <= 2 and len(" ".join(page_paragraphs).split()) < 140 and level1_headings:
                        front_matter_paragraphs.extend(page_paragraphs)
                    else:
                        current_chapter = {
                            "chapter_index": len(chapters) + 1,
                            "title": "Chapter 1" if level1_headings else "Section 1",
                            "start_page": page_num,
                            "end_page": page_num,
                            "word_count": 0,
                            "paragraphs": list(page_paragraphs),
                            "images": list(page_images),
                        }
                else:
                    current_chapter["end_page"] = page_num
                    current_chapter["paragraphs"].extend(page_paragraphs)
                    current_chapter["images"].extend(page_images)

        flush_chapter()

        # Guarantee original content is never empty if pages had text
        if not chapters and pages:
            all_paras = [
                p.strip()
                for pg in pages
                for p in re.split(r"\n{2,}", pg.get("text", ""))
                if p.strip()
            ]
            all_imgs = [img for pg in pages for img in pg.get("images", [])]
            if all_paras or all_imgs:
                chapters.append(
                    {
                        "chapter_index": 1,
                        "title": "Full Text",
                        "start_page": 1,
                        "end_page": len(pages),
                        "word_count": len(" ".join(all_paras).split()),
                        "paragraphs": all_paras,
                        "images": all_imgs,
                    }
                )

        # Re-number chapter_index sequentially 1..N
        for idx, ch in enumerate(chapters, start=1):
            ch["chapter_index"] = idx

        return chapters, front_matter_paragraphs, closing_sections

    @staticmethod
    def _detect_language_hint(pages: list[dict[str, Any]]) -> str:
        sample = " ".join(p.get("text", "")[:500] for p in pages[:5]).strip()
        if not sample:
            return "en"
        # Basic script-based detection for multilingual books while preserving UTF-8
        devanagari = sum(1 for c in sample if "\u0900" <= c <= "\u097F")
        cjk = sum(1 for c in sample if "\u4e00" <= c <= "\u9fff")
        arabic = sum(1 for c in sample if "\u0600" <= c <= "\u06FF")
        cyrillic = sum(1 for c in sample if "\u0400" <= c <= "\u04FF")
        total = max(1, len(sample))
        if devanagari / total > 0.15:
            return "hi"
        if cjk / total > 0.10:
            return "zh"
        if arabic / total > 0.15:
            return "ar"
        if cyrillic / total > 0.15:
            return "ru"
        return "en"

    @staticmethod
    def build_ai_digest(
        *,
        extraction: dict[str, Any],
        analysis: dict[str, Any],
        max_chars: int = 12000,
    ) -> str:
        """Build a concise digest of front matter and representative chapter excerpts for Gemini."""
        pages = extraction.get("pages", [])
        chapters = analysis.get("chapters", [])
        verified = analysis.get("verified_document_info", {})

        lines: list[str] = [
            f"Total Pages: {analysis.get('total_pages', 0)}",
            f"Total Words: {analysis.get('word_count', 0)}",
            f"Detected Language Hint: {analysis.get('detected_language', 'en')}",
            f"Verified PDF Title: {verified.get('title') or 'NONE'}",
            f"Verified PDF Author: {verified.get('author') or 'UNKNOWN'}",
            f"Verified Subject: {verified.get('subject') or 'NONE'}",
            "",
            "--- FRONT MATTER EXCERPT (Pages 1-2) ---",
        ]
        front_excerpt = "\n".join(p.get("text", "")[:1500] for p in pages[:2]).strip()
        lines.append(front_excerpt[:2400])
        lines.append("")
        lines.append("--- CHAPTER SUMMARIES & REPRESENTATIVE EXCERPTS ---")

        # Uniformly sample up to 20 chapters if book is very large
        if len(chapters) > 20:
            step = len(chapters) / 20.0
            sampled = [chapters[int(i * step)] for i in range(20)]
        else:
            sampled = chapters

        for ch in sampled:
            paras = ch.get("paragraphs", [])
            opening = " ".join(paras[:2])[:420]
            lines.append(
                f"[Chapter {ch['chapter_index']}: {ch['title']} "
                f"(pp. {ch['start_page']}-{ch['end_page']}, {ch['word_count']} words)]"
            )
            if opening:
                lines.append(opening)
            lines.append("")

        digest = "\n".join(lines).strip()
        return digest[:max_chars]
