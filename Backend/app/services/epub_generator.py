"""Kindle-compatible EPUB 3 generator using EbookLib."""

from __future__ import annotations

import html
import mimetypes
from pathlib import Path
from typing import Any

from ebooklib import epub

from app.schemas.book import BookMetadata, EpubRequest
from app.utils.file_handler import get_job_generated_dir


BOOK_CSS = """
body {
  font-family: Georgia, "Times New Roman", serif;
  line-height: 1.65;
  margin: 1.2em;
  color: #1f2937;
}
h1, h2, h3 {
  font-family: Georgia, serif;
  line-height: 1.25;
  color: #111827;
  margin-top: 1.2em;
  margin-bottom: 0.6em;
}
h1 { font-size: 1.8em; }
h2 { font-size: 1.35em; }
p {
  margin: 0.6em 0;
  text-align: left;
}
.title-page {
  text-align: center;
  margin-top: 18%;
}
.book-title {
  font-size: 2.2em;
  font-weight: bold;
  margin-bottom: 0.4em;
}
.book-subtitle {
  font-size: 1.25em;
  color: #4b5563;
  margin-bottom: 1.5em;
}
.book-author {
  font-size: 1.15em;
  font-weight: bold;
  margin-top: 2em;
}
.copyright-page {
  margin-top: 20%;
  font-size: 0.9em;
  color: #4b5563;
}
figure {
  margin: 1.2em auto;
  text-align: center;
  page-break-inside: avoid;
}
figure img {
  max-width: 100%;
  height: auto;
}
figcaption {
  font-size: 0.85em;
  color: #4b5563;
  margin-top: 0.4em;
  font-style: italic;
}
.closing-section {
  margin-top: 2em;
}
"""


def _xhtml_page(*, title: str, lang: str, body_html: str) -> bytes:
    safe_title = html.escape(title)
    safe_lang = html.escape(lang or "en")
    doc = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE html>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" '
        f'xmlns:epub="http://www.idpf.org/2007/ops" '
        f'xml:lang="{safe_lang}" lang="{safe_lang}">\n'
        "<head>\n"
        '  <meta charset="utf-8" />\n'
        f"  <title>{safe_title}</title>\n"
        '  <link rel="stylesheet" type="text/css" href="style/book.css" />\n'
        "</head>\n"
        f"<body>\n{body_html}\n</body>\n"
        "</html>\n"
    )
    return doc.encode("utf-8")


class EpubGenerator:
    """Builds a validated EPUB 3 archive from analyzed chapters, images, metadata, and cover."""

    def generate_epub(
        self,
        *,
        job_id: str,
        analysis: dict[str, Any],
        metadata: BookMetadata,
        cover_path: str | None = None,
        options: EpubRequest | None = None,
    ) -> dict[str, Any]:
        opts = options or EpubRequest()
        gen_dir = get_job_generated_dir(job_id)
        lang = metadata.language or analysis.get("detected_language") or "en"

        book = epub.EpubBook()
        book.set_identifier(f"urn:uuid:bookflow-{job_id}")
        book.set_title(metadata.title)
        book.set_language(lang)

        if metadata.author:
            book.add_author(metadata.author)
        if metadata.subtitle:
            book.add_metadata("DC", "description", f"{metadata.subtitle}\n\n{metadata.description}")
        elif metadata.description:
            book.add_metadata("DC", "description", metadata.description)

        for kw in metadata.keywords:
            book.add_metadata("DC", "subject", kw)

        css_item = epub.EpubItem(
            uid="book_css",
            file_name="style/book.css",
            media_type="text/css",
            content=BOOK_CSS.encode("utf-8"),
        )
        book.add_item(css_item)

        has_cover = False
        if cover_path and Path(cover_path).exists():
            cover_bytes = Path(cover_path).read_bytes()
            cover_ext = Path(cover_path).suffix.lower().lstrip(".") or "jpg"
            cover_filename = f"cover.{cover_ext}"
            book.set_cover(cover_filename, cover_bytes, create_page=True)
            has_cover = True

        spine_items: list[Any] = []
        toc_entries: list[epub.Link] = []

        if has_cover:
            spine_items.append("cover")

        # 1. Title Page
        if opts.include_title_page:
            subtitle_html = (
                f'<p class="book-subtitle">{html.escape(metadata.subtitle)}</p>'
                if metadata.subtitle
                else ""
            )
            author_html = (
                f'<p class="book-author">{html.escape(metadata.author)}</p>'
                if metadata.author
                else ""
            )
            title_body = (
                '<section class="title-page" epub:type="titlepage">\n'
                f'  <h1 class="book-title">{html.escape(metadata.title)}</h1>\n'
                f"  {subtitle_html}\n"
                f"  {author_html}\n"
                "</section>"
            )
            title_item = epub.EpubHtml(
                title="Title Page", file_name="title_page.xhtml", lang=lang
            )
            title_item.content = _xhtml_page(title=metadata.title, lang=lang, body_html=title_body)
            title_item.add_item(css_item)
            book.add_item(title_item)
            spine_items.append(title_item)
            toc_entries.append(epub.Link("title_page.xhtml", "Title Page", "title_page"))

        # 2. Copyright Page (where applicable)
        verified_info = analysis.get("verified_document_info", {})
        c_holder = opts.copyright_holder or verified_info.get("copyright_holder") or metadata.author
        c_year = opts.copyright_year or verified_info.get("copyright_year")
        front_matter = analysis.get("front_matter_paragraphs", [])

        if opts.include_copyright_page and (c_holder or c_year or front_matter):
            lines = [f"<p><strong>{html.escape(metadata.title)}</strong></p>"]
            if c_year or c_holder:
                holder_txt = html.escape(c_holder or "")
                year_txt = html.escape(str(c_year or ""))
                lines.append(f"<p>Copyright &#169; {year_txt} {holder_txt}</p>".strip())
            for para in front_matter[:6]:
                lines.append(f"<p>{html.escape(para)}</p>")
            copy_body = '<section class="copyright-page" epub:type="copyright-page">\n' + "\n".join(lines) + "\n</section>"
            copy_item = epub.EpubHtml(
                title="Copyright", file_name="copyright.xhtml", lang=lang
            )
            copy_item.content = _xhtml_page(title="Copyright", lang=lang, body_html=copy_body)
            copy_item.add_item(css_item)
            book.add_item(copy_item)
            spine_items.append(copy_item)
            toc_entries.append(epub.Link("copyright.xhtml", "Copyright", "copyright"))

        # 3. Navigation / Table of Contents
        nav_item = epub.EpubNav()
        nav_item.add_item(css_item)
        book.add_item(nav_item)
        if opts.include_toc:
            spine_items.append(nav_item)

        # 4. Chapters + Embedded Images
        chapters = analysis.get("chapters", [])
        embedded_image_count = 0
        added_image_filenames: set[str] = set()

        def _attach_chapter_images(images: list[dict[str, Any]]) -> list[str]:
            nonlocal embedded_image_count
            img_blocks: list[str] = []
            for img_meta in images:
                rel_path = img_meta.get("relative_path")
                if not rel_path:
                    continue
                disk_path = gen_dir / rel_path
                if not disk_path.exists():
                    continue
                epub_img_path = f"images/{disk_path.name}"
                if epub_img_path not in added_image_filenames:
                    media_type, _ = mimetypes.guess_type(str(disk_path))
                    epub_img = epub.EpubImage(
                        uid=f"img_{disk_path.stem}",
                        file_name=epub_img_path,
                        media_type=media_type or "image/png",
                        content=disk_path.read_bytes(),
                    )
                    book.add_item(epub_img)
                    added_image_filenames.add(epub_img_path)
                    embedded_image_count += 1

                caption = img_meta.get("caption")
                alt_text = html.escape(caption or f"Illustration {disk_path.stem}")
                caption_html = f"<figcaption>{html.escape(caption)}</figcaption>" if caption else ""
                img_blocks.append(
                    f'<figure><img src="{html.escape(epub_img_path)}" alt="{alt_text}" />{caption_html}</figure>'
                )
            return img_blocks

        chapter_items: list[epub.EpubHtml] = []
        for ch in chapters:
            idx = int(ch.get("chapter_index", len(chapter_items) + 1))
            ch_title = str(ch.get("title") or f"Chapter {idx}").strip()
            file_name = f"chapter_{idx:03d}.xhtml"

            body_parts = [f'<section epub:type="chapter">', f"<h1>{html.escape(ch_title)}</h1>"]
            for para in ch.get("paragraphs", []):
                cleaned = para.strip()
                if cleaned:
                    body_parts.append(f"<p>{html.escape(cleaned)}</p>")
            body_parts.extend(_attach_chapter_images(ch.get("images", [])))
            body_parts.append("</section>")

            ch_item = epub.EpubHtml(title=ch_title, file_name=file_name, lang=lang)
            ch_item.content = _xhtml_page(title=ch_title, lang=lang, body_html="\n".join(body_parts))
            ch_item.add_item(css_item)
            book.add_item(ch_item)
            spine_items.append(ch_item)
            chapter_items.append(ch_item)
            toc_entries.append(epub.Link(file_name, ch_title, f"ch_{idx:03d}"))

        # 5. Closing Section
        closing_sections = analysis.get("closing_sections", [])
        if opts.include_closing_section:
            closing_parts = ['<section class="closing-section" epub:type="backmatter">']
            if closing_sections:
                for sec in closing_sections:
                    sec_title = str(sec.get("title") or "Closing Notes").strip()
                    closing_parts.append(f"<h1>{html.escape(sec_title)}</h1>")
                    for para in sec.get("paragraphs", []):
                        if para.strip():
                            closing_parts.append(f"<p>{html.escape(para.strip())}</p>")
                    closing_parts.extend(_attach_chapter_images(sec.get("images", [])))
            else:
                closing_parts.append("<h1>Closing Notes</h1>")
                note = opts.closing_note or (
                    f"Thank you for reading {metadata.title}."
                    + (f" Written by {metadata.author}." if metadata.author else "")
                )
                closing_parts.append(f"<p>{html.escape(note)}</p>")
            closing_parts.append("</section>")

            closing_item = epub.EpubHtml(
                title="Closing Section", file_name="closing.xhtml", lang=lang
            )
            closing_item.content = _xhtml_page(
                title="Closing Section", lang=lang, body_html="\n".join(closing_parts)
            )
            closing_item.add_item(css_item)
            book.add_item(closing_item)
            spine_items.append(closing_item)
            toc_entries.append(epub.Link("closing.xhtml", "Closing Section", "closing"))

        book.toc = tuple(toc_entries)
        book.add_item(epub.EpubNcx())
        book.spine = spine_items

        epub_path = gen_dir / "book.epub"
        epub.write_epub(str(epub_path), book, {"epub3_pages": False})

        return {
            "generated_epub_path": str(epub_path),
            "file_size_bytes": epub_path.stat().st_size,
            "chapter_count": len(chapter_items),
            "image_count": embedded_image_count,
            "has_cover": has_cover,
        }
