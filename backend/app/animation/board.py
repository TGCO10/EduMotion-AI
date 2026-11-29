"""
Board animation engine.
Generates one SVG explanatory board per scene.
Visuals include titles, labels, diagrams, equations, arrows, highlights, lists, charts.
Each SVG is self-contained and can be rendered by Remotion or directly by FFmpeg.
"""
import os
from pathlib import Path
from typing import List, Dict, Any
import html

# Canvas dimensions (1280×720 is the right 2/3 of the composition)
BOARD_W = 854
BOARD_H = 720


def _escape(text: str) -> str:
    return html.escape(str(text))


def _wrap_text(text: str, chars_per_line: int = 55) -> List[str]:
    """Split text into lines of at most chars_per_line characters."""
    words = text.split()
    lines, current = [], ""
    for word in words:
        if len(current) + len(word) + 1 <= chars_per_line:
            current = (current + " " + word).strip()
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def _render_title(content: str, y: int) -> str:
    return (
        f'<text x="427" y="{y}" font-family="monospace" font-size="36" '
        f'font-weight="bold" fill="#000" text-anchor="middle">'
        f'{_escape(content)}</text>'
    )


def _render_label(content: str, y: int, x: int = 427) -> str:
    return (
        f'<text x="{x}" y="{y}" font-family="monospace" font-size="22" '
        f'fill="#000" text-anchor="middle">{_escape(content)}</text>'
    )


def _render_equation(content: str, y: int) -> str:
    # Box the equation in a bordered rectangle
    text_width = min(len(content) * 13 + 40, BOARD_W - 80)
    x = (BOARD_W - text_width) // 2
    return (
        f'<rect x="{x}" y="{y - 30}" width="{text_width}" height="44" '
        f'fill="white" stroke="#000" stroke-width="3"/>'
        f'<text x="427" y="{y}" font-family="monospace" font-size="24" '
        f'fill="#000" text-anchor="middle" font-style="italic">'
        f'{_escape(content)}</text>'
    )


def _render_highlight(content: str, y: int) -> str:
    text_width = min(len(content) * 11 + 40, BOARD_W - 80)
    x = (BOARD_W - text_width) // 2
    return (
        f'<rect x="{x}" y="{y - 24}" width="{text_width}" height="34" '
        f'fill="#000" stroke="#000" stroke-width="2"/>'
        f'<text x="427" y="{y}" font-family="monospace" font-size="20" '
        f'fill="white" text-anchor="middle" font-weight="bold">'
        f'{_escape(content)}</text>'
    )


def _render_arrow(content: str, y: int) -> str:
    return (
        f'<line x1="80" y1="{y}" x2="{BOARD_W - 80}" y2="{y}" '
        f'stroke="#000" stroke-width="3" marker-end="url(#arrowhead)"/>'
        f'<text x="427" y="{y - 8}" font-family="monospace" font-size="16" '
        f'fill="#000" text-anchor="middle">{_escape(content)}</text>'
    )


def _render_diagram(content: str, y: int) -> str:
    """Simple doodle-box diagram for concepts."""
    parts = [p.strip() for p in content.split("→") if p.strip()]
    if len(parts) <= 1:
        parts = [p.strip() for p in content.split("->") if p.strip()]
    if len(parts) <= 1:
        # Just render as labelled box
        return (
            f'<rect x="140" y="{y - 30}" width="574" height="50" '
            f'fill="white" stroke="#000" stroke-width="3"/>'
            f'<text x="427" y="{y}" font-family="monospace" font-size="20" '
            f'fill="#000" text-anchor="middle">{_escape(content)}</text>'
        )

    total = len(parts)
    box_w = min(130, (BOARD_W - 80) // total - 20)
    gap = (BOARD_W - 80 - total * box_w) // (total - 1) if total > 1 else 0
    svgs = []
    for i, part in enumerate(parts):
        bx = 40 + i * (box_w + gap)
        svgs.append(
            f'<rect x="{bx}" y="{y - 28}" width="{box_w}" height="44" '
            f'fill="white" stroke="#000" stroke-width="3"/>'
            f'<text x="{bx + box_w // 2}" y="{y}" font-family="monospace" '
            f'font-size="14" fill="#000" text-anchor="middle">{_escape(part[:18])}</text>'
        )
        if i < total - 1:
            ax = bx + box_w
            ay = y - 6
            svgs.append(
                f'<line x1="{ax}" y1="{ay}" x2="{ax + gap}" y2="{ay}" '
                f'stroke="#000" stroke-width="2" marker-end="url(#arrowhead)"/>'
            )
    return "\n  ".join(svgs)


def _render_list(content: str, y_start: int) -> str:
    items = [l.strip().lstrip("-•*").strip() for l in content.split("\n") if l.strip()]
    out = []
    for i, item in enumerate(items[:8]):
        yi = y_start + i * 30
        out.append(
            f'<rect x="60" y="{yi - 14}" width="10" height="10" fill="#000"/>'
            f'<text x="82" y="{yi}" font-family="monospace" font-size="18" '
            f'fill="#000">{_escape(item[:60])}</text>'
        )
    return "\n  ".join(out)


def _render_chart(content: str, y: int) -> str:
    """Very simple bar chart from comma-separated values."""
    items = [i.strip() for i in content.split(",") if i.strip()]
    if not items:
        return _render_label(content, y)
    chart_h, bar_w = 120, max(20, min(60, (BOARD_W - 100) // len(items) - 10))
    out = [f'<line x1="60" y1="{y}" x2="{BOARD_W - 60}" y2="{y}" stroke="#000" stroke-width="2"/>']
    for i, item in enumerate(items[:10]):
        bx = 70 + i * (bar_w + 10)
        height = max(20, (len(item) % 7 + 1) * 15)  # deterministic height from label
        by = y - height
        out.append(
            f'<rect x="{bx}" y="{by}" width="{bar_w}" height="{height}" '
            f'fill="#000" stroke="#000" stroke-width="1"/>'
            f'<text x="{bx + bar_w // 2}" y="{y + 16}" font-family="monospace" '
            f'font-size="11" fill="#000" text-anchor="middle">{_escape(item[:10])}</text>'
        )
    return "\n  ".join(out)


def _build_board_svg(scene: Dict[str, Any]) -> str:
    """Build the complete SVG for a board scene."""
    visual_elements = scene.get("visual_elements", [])
    scene_id = scene.get("scene_id", "scene_1")
    start_time = scene.get("start_time", 0.0)
    end_time = scene.get("end_time", 0.0)
    educational_emphasis = scene.get("educational_emphasis", "")

    arrowhead_def = (
        '<defs>'
        '<marker id="arrowhead" markerWidth="10" markerHeight="7" '
        'refX="10" refY="3.5" orient="auto">'
        '<polygon points="0 0, 10 3.5, 0 7" fill="#000"/>'
        '</marker>'
        '</defs>'
    )

    # Border + background
    header = (
        f'<rect x="0" y="0" width="{BOARD_W}" height="{BOARD_H}" '
        f'fill="white" stroke="#000" stroke-width="5"/>'
        f'<rect x="0" y="0" width="{BOARD_W}" height="8" fill="#000"/>'
    )

    content_parts = []
    y_cursor = 70  # start below header

    for el in visual_elements:
        el_type = el.get("type", "label")
        content = el.get("content", "")
        if y_cursor >= BOARD_H - 60:
            break  # overflow guard

        if el_type == "title":
            content_parts.append(_render_title(content, y_cursor))
            y_cursor += 55
        elif el_type == "equation":
            content_parts.append(_render_equation(content, y_cursor))
            y_cursor += 60
        elif el_type == "highlight":
            content_parts.append(_render_highlight(content, y_cursor))
            y_cursor += 50
        elif el_type == "arrow":
            content_parts.append(_render_arrow(content, y_cursor))
            y_cursor += 50
        elif el_type == "diagram":
            content_parts.append(_render_diagram(content, y_cursor))
            y_cursor += 70
        elif el_type == "list":
            items_count = len([l for l in content.split("\n") if l.strip()])
            content_parts.append(_render_list(content, y_cursor))
            y_cursor += max(items_count * 30 + 10, 50)
        elif el_type == "chart":
            content_parts.append(_render_chart(content, y_cursor + 100))
            y_cursor += 160
        else:  # label / text / default
            lines = _wrap_text(content, 60)
            for line in lines[:4]:
                content_parts.append(_render_label(line, y_cursor))
                y_cursor += 28
            y_cursor += 10

    # Footer: educational emphasis label
    if educational_emphasis:
        footer_y = BOARD_H - 20
        content_parts.append(
            f'<rect x="0" y="{BOARD_H - 36}" width="{BOARD_W}" height="36" fill="#000"/>'
            f'<text x="10" y="{footer_y}" font-family="monospace" font-size="14" '
            f'fill="white">{_escape(educational_emphasis[:90])}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg"
     viewBox="0 0 {BOARD_W} {BOARD_H}" width="{BOARD_W}" height="{BOARD_H}"
     id="board_{scene_id}"
     data-start="{start_time}" data-end="{end_time}">
  {arrowhead_def}
  {header}
  {'  '.join(content_parts)}
</svg>"""


def generate_board_frames(
    scenes: List[Dict[str, Any]],
    output_dir: str,
):
    """Generate one SVG board frame per scene and save to output_dir."""
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    for idx, scene in enumerate(scenes):
        scene_id = scene.get("scene_id", f"scene_{idx+1}")
        svg_content = _build_board_svg(scene)
        out_path = Path(output_dir) / f"board_{scene_id}.svg"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(svg_content)
