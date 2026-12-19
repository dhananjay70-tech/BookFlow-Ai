"""Professional Kindle eBook cover generator and custom cover validator using Pillow."""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.utils.file_handler import get_job_generated_dir

KDP_COVER_WIDTH = 1600
KDP_COVER_HEIGHT = 2560

THEMES: dict[str, dict[str, tuple[int, int, int]]] = {
    "midnight": {
        "bg_top": (15, 23, 42),
        "bg_bottom": (30, 41, 59),
        "accent": (217, 167, 74),
        "title": (248, 250, 252),
        "subtitle": (203, 213, 225),
        "border": (71, 85, 105),
    },
    "ivory": {
        "bg_top": (250, 246, 238),
        "bg_bottom": (235, 227, 212),
        "accent": (146, 64, 14),
        "title": (28, 25, 23),
        "subtitle": (87, 83, 78),
        "border": (168, 162, 158),
    },
    "forest": {
        "bg_top": (14, 41, 35),
        "bg_bottom": (24, 68, 56),
        "accent": (212, 175, 55),
        "title": (244, 249, 246),
        "subtitle": (195, 221, 213),
        "border": (63, 114, 98),
    },
    "crimson": {
        "bg_top": (62, 16, 24),
        "bg_bottom": (96, 24, 36),
        "accent": (238, 198, 126),
        "title": (253, 246, 246),
        "subtitle": (230, 200, 205),
        "border": (145, 62, 76),
    },
    "slate": {
        "bg_top": (24, 24, 27),
        "bg_bottom": (50, 50, 58),
        "accent": (96, 165, 250),
        "title": (250, 250, 250),
        "subtitle": (212, 212, 216),
        "border": (82, 82, 91),
    },
}


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.lstrip("#")
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def _load_font(size: int, *, serif: bool = True, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates: list[str] = []
    if serif:
        if bold:
            candidates.extend([
                r"C:\Windows\Fonts\georgiab.ttf",
                r"C:\Windows\Fonts\timesbd.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            ])
        else:
            candidates.extend([
                r"C:\Windows\Fonts\georgia.ttf",
                r"C:\Windows\Fonts\times.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
            ])
    else:
        if bold:
            candidates.extend([
                r"C:\Windows\Fonts\segoeuib.ttf",
                r"C:\Windows\Fonts\arialbd.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            ])
        else:
            candidates.extend([
                r"C:\Windows\Fonts\segoeui.ttf",
                r"C:\Windows\Fonts\arial.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ])

    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue

    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _wrap_text_to_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


class CoverGenerator:
    """Generates KDP-ready 1600x2560 eBook covers and validates user-uploaded replacements."""

    def generate_cover(
        self,
        *,
        job_id: str,
        title: str,
        subtitle: str | None = None,
        author: str | None = None,
        theme: str = "midnight",
        accent_color: str | None = None,
    ) -> dict[str, Any]:
        palette = dict(THEMES.get(theme, THEMES["midnight"]))
        if accent_color:
            palette["accent"] = _hex_to_rgb(accent_color)

        img = Image.new("RGB", (KDP_COVER_WIDTH, KDP_COVER_HEIGHT))
        draw = ImageDraw.Draw(img)

        # Vertical smooth gradient background
        r1, g1, b1 = palette["bg_top"]
        r2, g2, b2 = palette["bg_bottom"]
        for y in range(KDP_COVER_HEIGHT):
            t = y / (KDP_COVER_HEIGHT - 1)
            r = int(r1 + (r2 - r1) * t)
            g = int(g1 + (g2 - g1) * t)
            b = int(b1 + (b2 - b1) * t)
            draw.line([(0, y), (KDP_COVER_WIDTH, y)], fill=(r, g, b))

        # Subtle editorial double border frame
        margin = 96
        draw.rectangle(
            [(margin, margin), (KDP_COVER_WIDTH - margin, KDP_COVER_HEIGHT - margin)],
            outline=palette["border"],
            width=3,
        )
        inner_margin = 122
        draw.rectangle(
            [(inner_margin, inner_margin), (KDP_COVER_WIDTH - inner_margin, KDP_COVER_HEIGHT - inner_margin)],
            outline=palette["accent"],
            width=2,
        )

        # Top geometric emblem
        cx = KDP_COVER_WIDTH // 2
        emblem_y = 330
        diamond = [(cx, emblem_y - 34), (cx + 34, emblem_y), (cx, emblem_y + 34), (cx - 34, emblem_y)]
        draw.polygon(diamond, outline=palette["accent"], fill=None)
        draw.line([(cx - 260, emblem_y), (cx - 60, emblem_y)], fill=palette["accent"], width=3)
        draw.line([(cx + 60, emblem_y), (cx + 260, emblem_y)], fill=palette["accent"], width=3)

        # Adaptive title sizing
        safe_title = (title or "Untitled Book").strip()
        max_text_width = KDP_COVER_WIDTH - 360
        title_size = 128 if len(safe_title) <= 28 else (104 if len(safe_title) <= 55 else 84)
        title_font = _load_font(title_size, serif=True, bold=True)
        title_lines = _wrap_text_to_width(draw, safe_title, title_font, max_text_width)
        if not title_lines:
            title_lines = textwrap.wrap(safe_title, width=18)

        # Center title block vertically around upper-middle third
        line_spacing = int(title_size * 1.24)
        y_cursor = 560
        for line in title_lines[:6]:
            bbox = draw.textbbox((0, 0), line, font=title_font)
            line_w = bbox[2] - bbox[0]
            draw.text(((KDP_COVER_WIDTH - line_w) // 2, y_cursor), line, font=title_font, fill=palette["title"])
            y_cursor += line_spacing

        # Accent divider bar under title
        y_cursor += 48
        draw.line([(cx - 180, y_cursor), (cx + 180, y_cursor)], fill=palette["accent"], width=5)
        y_cursor += 70

        # Subtitle
        if subtitle and subtitle.strip():
            sub_font = _load_font(52, serif=False, bold=False)
            sub_lines = _wrap_text_to_width(draw, subtitle.strip(), sub_font, max_text_width)
            for line in sub_lines[:4]:
                bbox = draw.textbbox((0, 0), line, font=sub_font)
                line_w = bbox[2] - bbox[0]
                draw.text(((KDP_COVER_WIDTH - line_w) // 2, y_cursor), line, font=sub_font, fill=palette["subtitle"])
                y_cursor += 72

        # Bottom emblem & verified author (never fabricate an author!)
        footer_rule_y = KDP_COVER_HEIGHT - 410
        draw.line([(cx - 120, footer_rule_y), (cx + 120, footer_rule_y)], fill=palette["accent"], width=3)

        if author and author.strip():
            author_font = _load_font(58, serif=False, bold=True)
            author_lines = _wrap_text_to_width(draw, author.strip().upper(), author_font, max_text_width)
            ay = KDP_COVER_HEIGHT - 340
            for line in author_lines[:2]:
                bbox = draw.textbbox((0, 0), line, font=author_font)
                line_w = bbox[2] - bbox[0]
                draw.text(((KDP_COVER_WIDTH - line_w) // 2, ay), line, font=author_font, fill=palette["title"])
                ay += 72

        out_dir = get_job_generated_dir(job_id)
        out_path = out_dir / "cover.jpg"
        img.save(str(out_path), format="JPEG", quality=95, subsampling=0)

        return {
            "cover_path": str(out_path),
            "width": KDP_COVER_WIDTH,
            "height": KDP_COVER_HEIGHT,
            "format": "JPEG",
            "file_size_bytes": out_path.stat().st_size,
            "theme": theme,
        }

    def store_custom_cover(self, *, job_id: str, raw_bytes: bytes) -> dict[str, Any]:
        """Validate and normalize a user-supplied custom cover image to KDP-safe RGB JPEG."""
        from io import BytesIO

        if not raw_bytes:
            raise ValueError("Uploaded cover image is empty.")

        with Image.open(BytesIO(raw_bytes)) as img:
            img.load()
            width, height = img.size
            if width < 400 or height < 600:
                raise ValueError(
                    f"Cover dimensions ({width}x{height}) are too small. Minimum supported is 400x600 (KDP recommends 1600x2560)."
                )
            rgb_img = img.convert("RGB")
            out_dir = get_job_generated_dir(job_id)
            out_path = out_dir / "cover.jpg"
            rgb_img.save(str(out_path), format="JPEG", quality=95, subsampling=0)

        return {
            "cover_path": str(out_path),
            "width": width,
            "height": height,
            "format": "JPEG",
            "file_size_bytes": out_path.stat().st_size,
            "theme": "custom",
        }
