"""Deterministic slide and text-overlay rendering with Pillow.

Diffusion models are good at pictures and bad at legible letters. These helpers
keep every title, bullet, number and formula crisp:
- ``render_scene_slide`` makes a complete PPT-style slide for mock/static clips.
- ``render_text_overlay`` makes a transparent lower-third for LTX clips.
"""
from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

from .ltx_client import scene_slide_text

_FONT_CANDIDATES = {
    False: (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ),
    True: (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/System/Library/Fonts/Helvetica Bold.ttc",
    ),
}

_PALETTES = (
    {"accent": (47, 111, 237), "soft": (232, 240, 254)},
    {"accent": (255, 107, 53), "soft": (255, 238, 228)},
    {"accent": (18, 148, 112), "soft": (226, 247, 239)},
    {"accent": (128, 78, 210), "soft": (240, 232, 252)},
)


@lru_cache(maxsize=96)
def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for path in _FONT_CANDIDATES[bold]:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()  # type: ignore[return-value]


def _palette(scene: Dict[str, Any]) -> Dict[str, Tuple[int, int, int]]:
    key = str(scene.get("scene_id") or scene.get("title") or "scene")
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()
    return _PALETTES[int(digest[:2], 16) % len(_PALETTES)]


def _shade(color: Tuple[int, int, int], factor: float) -> Tuple[int, int, int]:
    return tuple(max(0, min(255, int(channel * factor))) for channel in color)


def _text_lines(value: str) -> List[str]:
    normalized = str(value or "").replace("\\n", "\n")
    lines = []
    for raw in normalized.splitlines():
        line = raw.strip()
        if not line:
            continue
        line = re.sub(r"^[-•*]\s+", "", line)
        if line:
            lines.append(line)
    return lines


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> float:
    try:
        return float(draw.textlength(text, font=font))
    except AttributeError:  # Pillow < 8 fallback
        return float(draw.textsize(text, font=font)[0])


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> List[str]:
    words = str(text).split()
    if not words:
        return [""]
    # A scratch draw surface is enough to measure text before we know the image.
    scratch = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    lines: List[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or _text_width(scratch, candidate, font) <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
    if current:
        lines.append(current)
    return lines or [""]


def _wrap_many(
    lines: Sequence[str],
    font: ImageFont.FreeTypeFont,
    max_width: int,
    limit: int = 10,
) -> List[str]:
    result: List[str] = []
    for line in lines:
        result.extend(_wrap(line, font, max_width))
        if len(result) >= limit:
            break
    return [line for line in result if line][:limit]


def _title(scene: Dict[str, Any]) -> str:
    return str(scene.get("title") or "").strip() or "Key idea"


def _body_lines(scene: Dict[str, Any]) -> List[str]:
    text = scene_slide_text(scene)
    lines = _text_lines(text)
    title = _title(scene).casefold()
    if lines and lines[0].casefold() == title:
        lines = lines[1:]
    if not lines:
        lines = _text_lines(str(scene.get("explanation") or scene.get("educational_emphasis") or ""))
    return lines


def _draw_doodle_background(draw: ImageDraw.ImageDraw, width: int, height: int, palette: Dict[str, Tuple[int, int, int]]) -> None:
    accent = palette["accent"]
    # Soft dot grid, like a fresh whiteboard.
    for y in range(36, height, 42):
        for x in range(36, width, 42):
            draw.ellipse([x, y, x + 2, y + 2], fill=(210, 214, 220))
    # Playful corner doodles.
    draw.arc([width - 250, -70, width + 90, 230], start=110, end=260, fill=accent, width=5)
    draw.arc([width - 210, -30, width + 50, 190], start=110, end=260, fill=_shade(accent, 1.25), width=3)
    draw.ellipse([width - 132, 62, width - 62, 132], outline=accent, width=4)
    for angle in range(0, 360, 45):
        rad = math.radians(angle)
        x1 = width - 97 + math.cos(rad) * 48
        y1 = 97 + math.sin(rad) * 48
        x2 = width - 97 + math.cos(rad) * 64
        y2 = 97 + math.sin(rad) * 64
        draw.line([x1, y1, x2, y2], fill=accent, width=3)


def render_scene_slide(
    scene: Dict[str, Any],
    output_path: str | Path,
    *,
    width: int = 1280,
    height: int = 720,
) -> Path:
    """Render a complete, readable slide for mock/fallback clips."""
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    palette = _palette(scene)
    accent = palette["accent"]

    image = Image.new("RGB", (width, height), (249, 248, 242))
    draw = ImageDraw.Draw(image)
    # Subtle vertical gradient.
    for y in range(height):
        ratio = y / max(1, height - 1)
        colour = (
            int(249 - 10 * ratio),
            int(248 - 4 * ratio),
            int(242 + 10 * ratio),
        )
        draw.line([(0, y), (width, y)], fill=colour)

    draw.rectangle([0, 0, width, 14], fill=accent)
    _draw_doodle_background(draw, width, height, palette)

    left = 70
    right = width - 70
    title = _title(scene)
    title_font = _font(44, True)
    title_lines = _wrap(title, title_font, right - left - 10)[:2]
    y = 64
    for line in title_lines:
        draw.text((left, y), line, font=title_font, fill=(20, 28, 42))
        y += 54
    draw.line([left, y + 10, left + 220, y + 10], fill=accent, width=7)

    body_font = _font(29)
    small_font = _font(22)
    body = _body_lines(scene)
    body_lines = _wrap_many(body, body_font, right - left - 40, limit=9)
    y += 54
    for line in body_lines:
        if y > height - 150:
            break
        is_formula = bool(re.search(r"[=^]|\b\d+\s*[+\-*/]\s*\d+", line))
        font = _font(28, True) if is_formula else body_font
        draw.rounded_rectangle([left - 16, y - 8, right, y + 38], radius=8, fill=(255, 255, 255))
        draw.ellipse([left - 4, y + 6, left + 6, y + 16], fill=accent)
        draw.text((left + 20, y), line, font=font, fill=(30, 38, 52))
        y += 48

    if not body_lines:
        draw.text((left, y), "Visual concept for this beat", font=body_font, fill=(90, 98, 112))

    # Footer: timing, citations and branding.
    footer_y = height - 54
    draw.line([left, footer_y - 14, right, footer_y - 14], fill=(212, 216, 224), width=2)
    start = float(scene.get("start_time") or 0.0)
    end = float(scene.get("end_time") or start)
    label = f"{start:0.1f}s – {end:0.1f}s"
    draw.text((left, footer_y), label, font=small_font, fill=(90, 98, 112))
    sources = [str(item) for item in (scene.get("sources") or []) if str(item).strip()][:4]
    if sources:
        draw.text((left + 190, footer_y), "Sources: " + " · ".join(sources), font=small_font, fill=(90, 98, 112))
    brand = "EduMotion AI"
    brand_width = _text_width(draw, brand, small_font)
    draw.text((right - brand_width, footer_y), brand, font=_font(22, True), fill=accent)

    image.save(destination, format="PNG")
    return destination


def render_text_overlay(
    scene: Dict[str, Any],
    output_path: str | Path,
    *,
    width: int = 1280,
    height: int = 720,
) -> Path:
    """Render a transparent lower-third with crisp teaching text."""
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    palette = _palette(scene)
    accent = palette["accent"]

    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    margin = 44
    panel_h = 232
    panel_x = margin
    panel_y = height - panel_h - 34
    panel_w = width - margin * 2
    draw.rounded_rectangle(
        [panel_x, panel_y, panel_x + panel_w, panel_y + panel_h],
        radius=20,
        fill=(10, 17, 30, 214),
        outline=accent + (235,),
        width=3,
    )
    draw.rounded_rectangle(
        [panel_x, panel_y, panel_x + 12, panel_y + panel_h],
        radius=6,
        fill=accent + (255,),
    )

    title = _title(scene)
    title_font = _font(31, True)
    title_lines = _wrap(title, title_font, panel_w - 90)[:1]
    ty = panel_y + 24
    for line in title_lines:
        draw.text((panel_x + 36, ty), line, font=title_font, fill=(255, 255, 255, 255))
        ty += 38

    body = _body_lines(scene)
    body_font = _font(24)
    body_lines = _wrap_many(body, body_font, panel_w - 90, limit=4)
    by = ty + 10
    for line in body_lines:
        is_formula = bool(re.search(r"[=^]|\b\d+\s*[+\-*/]\s*\d+", line))
        font = _font(23, True) if is_formula else body_font
        draw.text((panel_x + 38, by), line, font=font, fill=(236, 242, 255, 250))
        by += 36

    sources = [str(item) for item in (scene.get("sources") or []) if str(item).strip()][:4]
    if sources:
        badge = "Sources: " + " · ".join(sources)
        badge_font = _font(17, True)
        badge_w = int(_text_width(draw, badge, badge_font)) + 26
        draw.rounded_rectangle(
            [panel_x + panel_w - badge_w - 20, panel_y + panel_h - 42,
             panel_x + panel_w - 20, panel_y + panel_h - 14],
            radius=8,
            fill=accent + (230,),
        )
        draw.text(
            (panel_x + panel_w - badge_w - 7, panel_y + panel_h - 37),
            badge,
            font=badge_font,
            fill=(255, 255, 255, 255),
        )

    image.save(destination, format="PNG")
    return destination
