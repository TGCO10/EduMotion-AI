"""Deterministic, GPU-free motion graphics rendered with Pillow + FFmpeg.

The engine deliberately never asks a diffusion model to draw text.  Titles,
labels, formulas and citations are laid out in code, and the diagram is animated
in a teaching sequence: reveal, connect, compare, highlight.
"""
from __future__ import annotations

import math
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter

from ...animation.static_slides import _font, _shade, _text_width, _wrap
from ..style import build_style_profile
from .base import ffmpeg_available

FFMPEG = os.getenv("FFMPEG_BINARY", "ffmpeg")

Color = Tuple[int, int, int]


def _rgb(value: Any, fallback: Color) -> Color:
    text = str(value or "").strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) == 6:
        try:
            return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
        except ValueError:
            pass
    return fallback


def _palette(style: Optional[Dict[str, Any]]) -> Dict[str, Color]:
    profile = build_style_profile([], "")
    palette = (style or {}).get("palette") if isinstance(style, dict) else None
    raw = palette if isinstance(palette, dict) else profile["palette"]
    return {
        "background": _rgb(raw.get("background"), (15, 30, 38)),
        "surface": _rgb(raw.get("surface"), (23, 52, 62)),
        "text": _rgb(raw.get("text"), (244, 241, 232)),
        "muted": _rgb(raw.get("muted"), (157, 184, 189)),
        "accent": _rgb(raw.get("accent"), (242, 165, 65)),
        "accent_secondary": _rgb(raw.get("accent_secondary"), (79, 209, 197)),
    }


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _ease(value: float) -> float:
    value = _clamp(value)
    return value * value * (3 - 2 * value)


def _scene_elements(scene: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [item for item in (scene.get("visual_elements") or []) if isinstance(item, dict)]


def _clean_lines(value: Any, limit: int = 6) -> List[str]:
    text = str(value or "").replace("\\n", "\n")
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"^[-•*]\s+", "", raw.strip())
        if line:
            lines.append(line)
        if len(lines) >= limit:
            break
    return lines


def _hierarchy_tiers(scene: Dict[str, Any]) -> List[str]:
    """Extract named tiers from structured elements or fall back to labels."""
    for element in _scene_elements(scene):
        data = element.get("data") if isinstance(element.get("data"), dict) else {}
        tiers = data.get("tiers") or data.get("levels") or data.get("steps")
        if isinstance(tiers, list) and tiers:
            result = []
            for tier in tiers:
                if isinstance(tier, dict):
                    result.append(str(tier.get("label") or tier.get("title") or tier.get("name") or ""))
                else:
                    result.append(str(tier))
            result = [item for item in result if item.strip()]
            if result:
                return result[:4]
    labels = [
        str(element.get("content") or "").strip()
        for element in _scene_elements(scene)
        if str(element.get("type") or "").lower() in ("diagram", "flowchart", "comparison", "list")
    ]
    labels = [label for label in labels if label]
    return labels[:3]


def _draw_background(image: Image.Image, palette: Dict[str, Color]) -> ImageDraw.ImageDraw:
    width, height = image.size
    draw = ImageDraw.Draw(image)
    background = palette["background"]
    surface = palette["surface"]
    for y in range(0, height, 2):
        ratio = y / max(1, height - 1)
        colour = tuple(
            int(background[channel] * (1 - ratio) + surface[channel] * ratio)
            for channel in range(3)
        )
        draw.rectangle([0, y, width, y + 2], fill=colour)
    # Restrained dot grid so the frame reads as designed, not a slide template.
    for y in range(42, height, 56):
        for x in range(42, width, 56):
            draw.ellipse([x, y, x + 2, y + 2], fill=_shade(surface, 1.22))
    return draw


def _draw_title(draw: ImageDraw.ImageDraw, scene: Dict[str, Any], palette: Dict[str, Color], width: int) -> None:
    title = str(scene.get("title") or "").strip() or "Key idea"
    font = _font(40, True)
    lines = _wrap(title, font, int(width * 0.62))[:2]
    x, y = 72, 54
    draw.rounded_rectangle([x, y + 4, x + 10, y + 48], radius=5, fill=palette["accent"])
    for index, line in enumerate(lines):
        draw.text((x + 30, y - 4 + index * 46), line, font=font, fill=palette["text"])


def _draw_hierarchy(
    draw: ImageDraw.ImageDraw,
    scene: Dict[str, Any],
    palette: Dict[str, Color],
    width: int,
    height: int,
    progress: float,
) -> None:
    tiers = _hierarchy_tiers(scene) or ["Top management", "Middle management", "Lower management"]
    top = 170
    bottom = height - 300
    available = max(120, bottom - top)
    box_h = min(86, int(available / max(1, len(tiers)) * 0.58))
    gap = max(24, int((available - box_h * len(tiers)) / max(1, len(tiers) - 1))) if len(tiers) > 1 else 0
    x = int(width * 0.20)
    box_w = int(width * 0.46)
    palette_colors = [palette["accent"], palette["accent_secondary"], palette["muted"], palette["accent"]]

    centers: List[Tuple[int, int]] = []
    for index, tier in enumerate(tiers):
        reveal = _clamp((progress - index * 0.13) / 0.22)
        if reveal <= 0:
            continue
        y = top + index * (box_h + gap)
        colour = palette_colors[index % len(palette_colors)]
        box = [x, y, x + box_w, y + box_h]
        # Draw a connector from the previous tier as the reveal progresses.
        if index:
            prev_x, prev_y = centers[-1]
            line_end = y
            line_start = prev_y + box_h
            draw_progress = _ease(reveal)
            end_y = int(line_start + (line_end - line_start) * draw_progress)
            draw.line([prev_x, line_start, prev_x, end_y], fill=palette["accent_secondary"], width=4)
            if draw_progress > 0.85:
                draw.ellipse([prev_x - 6, end_y - 6, prev_x + 6, end_y + 6], fill=palette["accent_secondary"])
        # Animate the panel in from the left.
        slide = int((1 - _ease(reveal)) * 70)
        panel = [box[0] - slide, box[1], box[2] - slide, box[3]]
        draw.rounded_rectangle(panel, radius=14, fill=_shade(colour, 0.34), outline=colour, width=3)
        draw.rounded_rectangle([panel[0], panel[1], panel[0] + 11, panel[3]], radius=5, fill=colour)
        label_font = _font(26, True)
        lines = _wrap(tier, label_font, box_w - 70)[:2]
        text_y = panel[1] + max(8, (box_h - 34 * len(lines)) // 2)
        for line in lines:
            draw.text((panel[0] + 34, text_y), line, font=label_font, fill=palette["text"])
            text_y += 34
        centers.append((x + int(box_w * 0.5), y))

    # A side annotation makes the hierarchy feel authored rather than decorative.
    if progress > 0.55 and len(tiers) > 1:
        note = str(scene.get("explanation") or "").strip()
        if note:
            font = _font(20)
            lines = _wrap(note, font, int(width * 0.23))[:4]
            nx, ny = int(width * 0.72), top + 16
            for line in lines:
                draw.text((nx, ny), line, font=font, fill=palette["muted"])
                ny += 28


def _draw_flow(
    draw: ImageDraw.ImageDraw,
    scene: Dict[str, Any],
    palette: Dict[str, Color],
    width: int,
    height: int,
    progress: float,
) -> None:
    elements = _scene_elements(scene)
    steps: List[str] = []
    for element in elements:
        data = element.get("data") if isinstance(element.get("data"), dict) else {}
        raw = data.get("steps") or data.get("items")
        if isinstance(raw, list) and raw:
            steps = [str(item) for item in raw if str(item).strip()]
            break
        if str(element.get("type") or "").lower() in ("flowchart", "diagram", "list"):
            if element.get("content"):
                steps.extend(_clean_lines(element.get("content"), limit=4))
    if not steps:
        steps = _clean_lines(scene.get("slide_overlay_text") or scene.get("explanation"), limit=4)
    steps = steps[:5] or ["Concept", "Process", "Outcome"]

    count = len(steps)
    box_w = int(min(210, (width - 200) / max(1, count) - 22))
    box_h = 92
    total = count * box_w + (count - 1) * 26
    x = max(70, (width - total) // 2)
    y = int(height * 0.30)
    for index, step in enumerate(steps):
        reveal = _clamp((progress - index * 0.12) / 0.28)
        if reveal <= 0:
            continue
        bx = x + index * (box_w + 26)
        colour = palette["accent"] if index % 2 == 0 else palette["accent_secondary"]
        lift = int((1 - _ease(reveal)) * 34)
        draw.rounded_rectangle(
            [bx, y + lift, bx + box_w, y + box_h + lift],
            radius=16, fill=_shade(palette["surface"], 1.12), outline=colour, width=3,
        )
        font = _font(21, True)
        lines = _wrap(step, font, box_w - 34)[:3]
        ty = y + lift + max(8, (box_h - 27 * len(lines)) // 2)
        for line in lines:
            draw.text((bx + 18, ty), line, font=font, fill=palette["text"])
            ty += 27
        if index < count - 1:
            connector_start = bx + box_w
            connector_end = bx + box_w + 26
            draw_w = int((connector_end - connector_start) * _clamp((progress - index * 0.12 - 0.12) / 0.2))
            if draw_w > 0:
                draw.line([connector_start, y + box_h // 2 + lift, connector_start + draw_w, y + box_h // 2 + lift], fill=palette["muted"], width=4)
            if draw_w >= 20:
                draw.polygon([
                    [connector_end - 2, y + box_h // 2 + lift],
                    [connector_end - 14, y + box_h // 2 - 9 + lift],
                    [connector_end - 14, y + box_h // 2 + 9 + lift],
                ], fill=palette["muted"])


def _draw_chart(
    draw: ImageDraw.ImageDraw,
    scene: Dict[str, Any],
    palette: Dict[str, Color],
    width: int,
    height: int,
    progress: float,
) -> None:
    labels: List[str] = []
    values: List[float] = []
    for element in _scene_elements(scene):
        data = element.get("data") if isinstance(element.get("data"), dict) else {}
        if isinstance(data.get("labels"), list) and isinstance(data.get("values"), list):
            labels = [str(item) for item in data["labels"]]
            values = [float(item) for item in data["values"] if isinstance(item, (int, float)) or str(item).replace(".", "", 1).isdigit()]
            break
    if not labels or not values:
        labels = _clean_lines(scene.get("slide_overlay_text"), limit=4) or ["Value A", "Value B", "Value C"]
        values = [float(35 + (index * 22) % 60) for index in range(len(labels))]
    count = min(len(labels), len(values), 6)
    labels, values = labels[:count], values[:count]
    max_value = max(values) if values else 1.0
    chart_x, chart_w = int(width * 0.16), int(width * 0.68)
    base_y = height - 300
    chart_h = int(height * 0.34)
    bar_gap = chart_w / max(1, count)
    bar_w = int(bar_gap * 0.54)
    draw.line([chart_x, base_y, chart_x + chart_w, base_y], fill=palette["muted"], width=3)
    for index, (label, value) in enumerate(zip(labels, values)):
        reveal = _ease(_clamp((progress - index * 0.10) / 0.30))
        bh = int(chart_h * (value / max_value) * reveal)
        bx = int(chart_x + bar_gap * index + (bar_gap - bar_w) / 2)
        colour = palette["accent"] if index % 2 == 0 else palette["accent_secondary"]
        draw.rounded_rectangle([bx, base_y - bh, bx + bar_w, base_y], radius=8, fill=colour)
        font = _font(19, True)
        lines = _wrap(label, font, int(bar_gap) - 10)[:2]
        ty = base_y + 12
        for line in lines:
            draw.text((bx, ty), line, font=font, fill=palette["text"])
            ty += 24
        value_font = _font(22, True)
        draw.text((bx + 4, base_y - bh - 32), f"{value:g}", font=value_font, fill=palette["text"])


def _draw_timeline(
    draw: ImageDraw.ImageDraw,
    scene: Dict[str, Any],
    palette: Dict[str, Color],
    width: int,
    height: int,
    progress: float,
) -> None:
    events: List[Dict[str, str]] = []
    for element in _scene_elements(scene):
        data = element.get("data") if isinstance(element.get("data"), dict) else {}
        raw = data.get("events")
        if isinstance(raw, list) and raw:
            events = [
                {"label": str(item.get("label") or ""), "detail": str(item.get("detail") or "")}
                if isinstance(item, dict) else {"label": str(item), "detail": ""}
                for item in raw
            ]
            break
    if not events:
        lines = _clean_lines(scene.get("slide_overlay_text") or scene.get("explanation"), limit=5)
        events = [{"label": f"Step {index + 1}", "detail": line} for index, line in enumerate(lines)]
    events = events[:5]
    line_y = int(height * 0.44)
    left, right = int(width * 0.12), int(width * 0.88)
    draw.line([left, line_y, left + int((right - left) * _ease(progress)), line_y], fill=palette["muted"], width=5)
    for index, event in enumerate(events):
        fraction = index / max(1, len(events) - 1)
        reveal = _clamp((progress - index * 0.10) / 0.22)
        if reveal <= 0:
            continue
        cx = int(left + (right - left) * fraction)
        colour = palette["accent"] if index % 2 == 0 else palette["accent_secondary"]
        radius = int(10 * _ease(reveal))
        draw.ellipse([cx - radius, line_y - radius, cx + radius, line_y + radius], fill=colour)
        font = _font(19, True)
        label = _wrap(event["label"], font, 160)[:1]
        draw.text((cx - 30, line_y - 62), label[0] if label else "", font=font, fill=palette["text"])
        if event.get("detail"):
            detail_font = _font(16)
            detail = _wrap(event["detail"], detail_font, 170)[:2]
            dy = line_y + 26
            for line in detail:
                draw.text((cx - 30, dy), line, font=detail_font, fill=palette["muted"])
                dy += 22


def _draw_kinetic(
    draw: ImageDraw.ImageDraw,
    scene: Dict[str, Any],
    palette: Dict[str, Color],
    width: int,
    height: int,
    progress: float,
) -> None:
    lines = _clean_lines(scene.get("slide_overlay_text") or scene.get("explanation"), limit=3)
    if not lines:
        lines = [str(scene.get("title") or "Key idea")]
    y = int(height * 0.30)
    for index, line in enumerate(lines):
        reveal = _clamp((progress - index * 0.12) / 0.26)
        if reveal <= 0:
            continue
        font = _font(44 if index == 0 else 28, index == 0)
        offset = int((1 - _ease(reveal)) * 46)
        colour = palette["text"] if index == 0 else palette["muted"]
        draw.text((96, y + offset), line[:90], font=font, fill=colour)
        if index == 0:
            draw.rounded_rectangle([96, y + 62 + offset, 96 + int(180 * _ease(reveal)), y + 70 + offset], radius=4, fill=palette["accent"])
        y += 100 if index == 0 else 54
    # Soft accents anchor the frame without competing with the text.
    cx, cy = int(width * 0.78), int(height * 0.34)
    radius = int(70 + 18 * math.sin(progress * math.pi * 2))
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=_shade(palette["accent_secondary"], 0.8), width=3)
    draw.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], fill=palette["accent"])


def _draw_scene_frame(
    scene: Dict[str, Any],
    style: Optional[Dict[str, Any]],
    *,
    width: int,
    height: int,
    t: float,
    duration: float,
) -> Image.Image:
    palette = _palette(style)
    image = Image.new("RGB", (width, height), palette["background"])
    draw = _draw_background(image, palette)
    _draw_title(draw, scene, palette, width)
    progress = _clamp(t / max(0.1, duration))

    visual_type = str(scene.get("visual_type") or "").strip().lower()
    text = f"{scene.get('title', '')} {scene.get('explanation', '')}".lower()
    if visual_type == "diagram" and re.search(r"hierarch|tier|level|layer", text):
        _draw_hierarchy(draw, scene, palette, width, height, progress)
    elif visual_type in ("diagram", "motion_graphic"):
        if re.search(r"hierarch|tier|level|layer", text):
            _draw_hierarchy(draw, scene, palette, width, height, progress)
        else:
            _draw_flow(draw, scene, palette, width, height, progress)
    elif visual_type == "chart":
        _draw_chart(draw, scene, palette, width, height, progress)
    elif visual_type == "timeline":
        _draw_timeline(draw, scene, palette, width, height, progress)
    elif visual_type == "map":
        _draw_flow(draw, scene, palette, width, height, progress)
    elif visual_type == "minimal_title":
        _draw_kinetic(draw, scene, palette, width, height, progress)
    else:
        _draw_kinetic(draw, scene, palette, width, height, progress)

    # Very soft vignette; keeps the dedicated text overlay readable.
    vignette = Image.new("L", (width, height), 0)
    vdraw = ImageDraw.Draw(vignette)
    vdraw.rectangle([0, 0, width, height], fill=60)
    vdraw.ellipse([-width * 0.15, -height * 0.25, width * 1.15, height * 1.15], fill=0)
    vignette = vignette.filter(ImageFilter.GaussianBlur(90))
    image = Image.composite(Image.new("RGB", (width, height), (0, 0, 0)), image, vignette.point(lambda p: int(p * 0.55)))
    return image


def _frame_count(duration: float, fps: int) -> int:
    return max(1, int(round(max(0.1, float(duration)) * max(1, int(fps)))))


def render_motion_graphic(
    scene: Dict[str, Any],
    output_path: str | Path,
    *,
    style: Optional[Dict[str, Any]] = None,
    width: int = 1280,
    height: int = 720,
    fps: int = 24,
    duration: float = 4.0,
    ffmpeg: str = FFMPEG,
) -> Path:
    """Render one deterministic motion-graphic clip."""
    if not ffmpeg_available() and not Path(ffmpeg).exists():
        raise RuntimeError("ffmpeg is required for deterministic motion graphics.")
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    frames = _frame_count(duration, fps)
    command: Sequence[str] = [
        ffmpeg, "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{int(width)}x{int(height)}", "-r", str(int(fps)), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", str(destination),
    ]
    process = subprocess.Popen(
        list(command), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        assert process.stdin is not None
        for index in range(frames):
            t = index / max(1, fps)
            frame = _draw_scene_frame(
                scene, style, width=width, height=height, t=t, duration=duration
            )
            process.stdin.write(frame.tobytes())
        process.stdin.close()
        code = process.wait(timeout=300)
    except Exception:
        process.kill()
        process.wait(timeout=10)
        raise
    if code != 0:
        raise RuntimeError(f"Motion-graphic encoding failed with exit code {code}.")
    if not destination.exists() or destination.stat().st_size == 0:
        raise RuntimeError("Motion-graphic render produced an empty clip.")
    return destination
