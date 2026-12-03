"""
Continuous cinematic video renderer.

The lecture is rendered as ONE evolving shot. Timeline beats from Gemini only
drive gradual camera moves and progressive board reveals; the presenter's motion
uses absolute video time so it never resets at a beat boundary.

If character images are supplied, they are animated as 2.5D presenters with
parallax, breathing, blinking and lip-sync. Otherwise an improved continuously
moving drawn presenter is used. The original audio is always the soundtrack.
"""
import bisect
import hashlib
import math
import os
import re
import subprocess
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from .avatar import normalize_avatar_config
from .broll import open_broll_clips
from .character_image import Camera, PreparedCharacter, composite_character


FPS = int(os.getenv("VIDEO_FPS", "24"))
FRAME_W = 1280
FRAME_H = 720
PRESENTER_W = 430
BOARD_X = PRESENTER_W
BOARD_W = FRAME_W - PRESENTER_W
CROSSFADE_SECONDS = 0.9

THEMES: Dict[str, Dict[str, Any]] = {
    "classroom": {
        "bg_top": (240, 246, 252), "bg_bottom": (206, 224, 244),
        "board": (255, 253, 246), "ink": (25, 38, 58),
        "panel_top": (40, 76, 126), "panel_bottom": (22, 43, 76),
    },
    "ocean": {
        "bg_top": (224, 248, 250), "bg_bottom": (170, 216, 232),
        "board": (246, 253, 255), "ink": (13, 61, 78),
        "panel_top": (18, 108, 130), "panel_bottom": (8, 58, 82),
    },
    "sunset": {
        "bg_top": (255, 243, 224), "bg_bottom": (255, 207, 176),
        "board": (255, 251, 242), "ink": (82, 39, 30),
        "panel_top": (191, 82, 62), "panel_bottom": (116, 41, 45),
    },
    "neutral": {
        "bg_top": (246, 246, 246), "bg_bottom": (224, 224, 224),
        "board": (255, 255, 255), "ink": (28, 28, 28),
        "panel_top": (78, 82, 92), "panel_bottom": (42, 45, 52),
    },
}

MOUTH_PARAMS = {
    "rest": (0.06, 0.55),
    "lips_together": (0.02, 0.48),
    "mid": (0.42, 0.66),
    "open": (0.88, 0.76),
    "wide": (0.70, 1.02),
    "pucker": (0.26, 0.28),
    "teeth": (0.32, 0.90),
}

MOTION_SCALE = {"calm": 0.55, "normal": 1.0, "energetic": 1.55}

CAMERA_PRESETS = {
    "wide": (0.96, 0.0, 0.0),
    "medium": (1.02, 0.0, 0.0),
    "close": (1.10, 0.05, 0.0),
    "push": (1.00, 0.0, 0.0),
    "pull": (1.12, -0.05, 0.0),
    "pan_left": (1.04, 0.45, 0.0),
    "pan_right": (1.04, -0.45, 0.0),
}

_FONT_CANDIDATES = {
    False: (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ),
    True: (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/System/Library/Fonts/Helvetica Bold.ttc",
    ),
}


@lru_cache(maxsize=96)
def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for path in _FONT_CANDIDATES[bold]:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()  # type: ignore[return-value]


def _seed(text: str) -> int:
    return int(hashlib.sha1(str(text).encode("utf-8")).hexdigest()[:8], 16)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _smooth(value: float) -> float:
    value = _clamp(value)
    return value * value * (3 - 2 * value)


def _number(value: Any, fallback: float = 0.0) -> float:
    """Parse AI-provided numbers tolerantly (``"70%"``, ``"1,200"``, etc.)."""
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"-?\d+(?:\.\d+)?", str(value or ""))
    if not match:
        return fallback
    try:
        return float(match.group(0))
    except ValueError:
        return fallback


def _shade(color: Tuple[int, int, int], factor: float) -> Tuple[int, int, int]:
    return tuple(max(0, min(255, int(c * factor))) for c in color)


def _with_alpha(color: Tuple[int, int, int], alpha: int) -> Tuple[int, int, int, int]:
    return color + (max(0, min(255, int(alpha))),)


def _hex_to_rgb(value: str) -> Tuple[int, int, int]:
    value = value.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def _content_lines(text: str, limit: int = 5) -> List[str]:
    """Split list content on real or escaped newlines from model output."""
    normalized = str(text or "").replace("\\n", "\n")
    return [line.strip() for line in normalized.splitlines() if line.strip()][:limit]


def _wrap(text: str, width: int) -> List[str]:
    words = str(text).split()
    lines: List[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


class AnimatedVideoRenderer:
    """Draws every frame of the final continuous video and streams it to FFmpeg."""

    def __init__(
        self,
        scenes: List[Dict[str, Any]],
        lipsync_cues: List[Dict[str, Any]],
        avatar_config: Any = None,
        character_images: Optional[List[Dict[str, Any]]] = None,
        broll_clips: Optional[List[Dict[str, Any]]] = None,
    ):
        self.scenes = self._normalise_scenes(scenes)
        self.config = normalize_avatar_config(avatar_config)
        self.theme = THEMES[self.config["background_theme"]]
        self.accent = _hex_to_rgb(self.config["accent_color"])
        self.skin = _hex_to_rgb(self.config["skin_tone"])
        self.hair = _hex_to_rgb(self.config["hair_color"])
        self.shirt = _hex_to_rgb(self.config["shirt_color"])
        self.motion = MOTION_SCALE[self.config["motion"]]
        self.global_seed = (_seed(self.config["style"]) % 900) + 100

        cues = []
        for cue in lipsync_cues or []:
            try:
                cues.append((float(cue.get("time", 0.0)), str(cue.get("mouth_shape", "rest"))))
            except (TypeError, ValueError):
                continue
        cues.sort(key=lambda item: item[0])
        self.cue_times = [c[0] for c in cues]
        self.cues = cues

        self.base_frame = self._build_background()
        self.panel_clear = self.base_frame.crop((0, 0, PRESENTER_W, FRAME_H))
        self.blank_board = Image.new("RGB", (BOARD_W, FRAME_H), self.theme["board"])
        self.frame = self.base_frame.copy()

        self.beats = [self._build_beat(scene, idx) for idx, scene in enumerate(self.scenes)]
        self.full_boards = [
            self._draw_board(self.beats[idx], idx, self.beats[idx]["end_time"] - 0.01)
            for idx in range(len(self.beats))
        ]
        self.camera_keys = [self._camera_key(scene) for scene in self.scenes]

        self.main_character, self.supporting_characters, self.pose_characters = (
            self._prepare_characters(character_images or [])
        )
        self.broll_clips = open_broll_clips(broll_clips or [], FRAME_W, FRAME_H, FPS)

    @staticmethod
    def _normalise_scenes(scenes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        result = []
        for idx, scene in enumerate(scenes or []):
            if not isinstance(scene, dict):
                continue
            start = float(scene.get("start_time", 0.0) or 0.0)
            end = float(scene.get("end_time", start + 10.0) or start + 10.0)
            if end <= start:
                end = start + 5.0
            result.append({**scene, "start_time": start, "end_time": end})
        if not result:
            result = [{"scene_id": "beat_1", "start_time": 0.0, "end_time": 10.0, "presenter": {}, "visual_elements": []}]
        return result

    # ── Character images ───────────────────────────────────────────────────────

    def _prepare_characters(
        self, images: List[Dict[str, Any]]
    ) -> Tuple[Optional[PreparedCharacter], List[PreparedCharacter], Dict[str, PreparedCharacter]]:
        mode = self.config["presenter_mode"]
        if mode == "drawn" or not images:
            return None, [], {}

        chosen_id = self.config.get("character_asset_id") or ""
        primary = next((i for i in images if i.get("id") == chosen_id), None)
        primary = primary or next((i for i in images if i.get("is_primary")), None)
        primary = primary or next((i for i in images if i.get("role") == "presenter"), None)
        primary = primary or images[0]

        pose_characters: Dict[str, PreparedCharacter] = {}
        for item in images:
            if not item.get("path"):
                continue
            if str(item.get("role") or "presenter") != "presenter":
                continue
            pose = str(item.get("pose") or "default").strip().lower() or "default"
            if pose in pose_characters or len(pose_characters) >= 10:
                continue
            try:
                pose_characters[pose] = PreparedCharacter(
                    str(item["path"]),
                    (PRESENTER_W, FRAME_H),
                    self.config,
                    remove_background=self.config["remove_background"],
                    mirror=self.config["mirror_character"],
                )
            except (OSError, ValueError):
                continue

        main = pose_characters.get("default")
        if main is None and primary.get("path"):
            try:
                main = PreparedCharacter(
                    str(primary.get("path", "")),
                    (PRESENTER_W, FRAME_H),
                    self.config,
                    remove_background=self.config["remove_background"],
                    mirror=self.config["mirror_character"],
                )
            except (OSError, ValueError):
                main = None
        if main is None and pose_characters:
            main = next(iter(pose_characters.values()))

        supporting = []
        for item in images:
            if item is primary or not item.get("path"):
                continue
            if str(item.get("role") or "supporting") not in ("supporting", "prop"):
                continue
            if len(supporting) >= 2:
                break
            try:
                supporting.append(PreparedCharacter(
                    str(item["path"]), (210, 290), self.config,
                    remove_background=self.config["remove_background"],
                    mirror=False,
                ))
            except (OSError, ValueError):
                continue
        return main, supporting, pose_characters

    # ── Background and board ───────────────────────────────────────────────────

    def _build_background(self) -> Image.Image:
        top, bottom = self.theme["bg_top"], self.theme["bg_bottom"]
        strip = Image.new("RGB", (1, FRAME_H))
        for y in range(FRAME_H):
            ratio = y / max(1, FRAME_H - 1)
            strip.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3)))
        frame = strip.resize((FRAME_W, FRAME_H))
        draw = ImageDraw.Draw(frame)

        # Presenter stage: soft spotlight, floor glow and accent divider.
        for radius in range(320, 40, -28):
            shade = _shade(self.theme["panel_bottom"], 1.0 + (320 - radius) / 900)
            draw.ellipse([PRESENTER_W / 2 - radius, 250 - radius, PRESENTER_W / 2 + radius, 250 + radius], fill=shade)
        draw.rectangle([0, 0, PRESENTER_W - 1, FRAME_H], fill=self.theme["panel_bottom"])
        draw.rectangle([0, FRAME_H - 84, PRESENTER_W, FRAME_H], fill=_shade(self.theme["panel_bottom"], 0.78))
        draw.rectangle([PRESENTER_W - 4, 0, PRESENTER_W, FRAME_H], fill=self.accent)
        return frame

    def _build_beat(self, scene: Dict[str, Any], idx: int) -> Dict[str, Any]:
        elements = scene.get("visual_elements") or []
        title = str(scene.get("title") or "").strip()
        if not title:
            first_title = next((e for e in elements if isinstance(e, dict) and str(e.get("type", "")).lower() == "title"), None)
            title = str(first_title.get("content", ""))[:80] if first_title else f"Chapter {idx + 1}"
            if first_title:
                elements = [e for e in elements if e is not first_title]

        explanation = str(scene.get("explanation") or scene.get("educational_emphasis") or "").strip()
        y = 108
        layout = []
        for element in elements[:9]:
            if not isinstance(element, dict):
                continue
            kind = str(element.get("type", "label")).lower()
            content = str(element.get("content", "")).strip()
            data = element.get("data") if isinstance(element.get("data"), dict) else {}
            if kind == "character":
                continue
            if not content:
                if kind == "metric":
                    content = f"{data.get('value', '')} {data.get('label', '')}".strip()
                elif kind == "flowchart":
                    content = " -> ".join(str(s) for s in data.get("steps", []) or [])
                elif kind == "timeline":
                    content = " -> ".join(
                        str(event.get("label", ""))
                        for event in data.get("events", []) or []
                        if isinstance(event, dict)
                    )
            if not content:
                continue
            detail = str(element.get("detail", "")).strip()[:160]
            source = str(element.get("source", "")).strip()[:40]
            try:
                reveal = float(element.get("reveal_at", 0.0) or 0.0)
            except (TypeError, ValueError):
                reveal = 0.0
            reveal = min(0.85, max(0.0, reveal))
            position = str(element.get("position") or "center").lower()

            if kind in ("diagram", "flowchart"):
                height = 112
                width = BOARD_W - 110
            elif kind == "timeline":
                height = 142
                width = BOARD_W - 110
            elif kind == "comparison":
                height = 176
                width = BOARD_W - 110
            elif kind == "metric":
                height = 116
                width = BOARD_W - 110
            elif kind == "chart":
                height = 170
                width = BOARD_W - 110
            elif kind == "list":
                height = min(200, 34 * max(1, len(_content_lines(content))) + 24)
                width = BOARD_W - 110
            elif kind in ("equation", "highlight", "quote", "callout"):
                height = 88
                width = BOARD_W - 110
            else:
                lines = max(1, len(_wrap(content, 56)))
                height = 36 * lines + (26 if detail else 0)
                width = BOARD_W - 110
            if y + height > FRAME_H - 120:
                break
            x = 44 if position != "right" else 74
            layout.append({
                "type": kind, "content": content[:180], "detail": detail, "data": data,
                "source": source, "reveal_at": reveal, "x": x, "y": y,
                "width": width, "height": height,
            })
            y += height + 16

        return {
            "start_time": scene["start_time"], "end_time": scene["end_time"],
            "title": title[:90], "explanation": explanation[:420],
            "elements": layout,
            "sources": [str(label)[:40] for label in (scene.get("sources") or [])][:6],
            "emphasis": str(scene.get("educational_emphasis", ""))[:140],
            "motion_intent": str(scene.get("motion_intent", ""))[:180],
            "seed": _seed(str(scene.get("scene_id", idx))) % 10000,
        }

    def _draw_element(self, draw: ImageDraw.ImageDraw, element: Dict[str, Any], alpha: int) -> None:
        kind = element["type"]
        content = element["content"]
        detail = element["detail"]
        data = element.get("data") or {}
        x, y, w = element["x"], element["y"], element["width"]
        ink = _with_alpha(self.theme["ink"], alpha)
        accent = _with_alpha(self.accent, alpha)
        white = (255, 255, 255, alpha)
        muted = _with_alpha(_shade(self.theme["ink"], 0.78), alpha)

        if kind == "title":
            draw.text((x, y), content[:62], font=_font(32, True), fill=ink)
            draw.line([x, y + 44, x + min(w, len(content) * 18), y + 44], fill=accent, width=5)
        elif kind == "highlight":
            draw.rounded_rectangle([x, y, x + w, y + 58], radius=12, fill=_with_alpha(self.accent, min(alpha, 230)))
            draw.text((x + 18, y + 15), content[:62], font=_font(21, True), fill=white)
        elif kind == "equation":
            draw.rounded_rectangle([x, y, x + w, y + 60], radius=10, fill=(255, 255, 255, min(alpha, 220)), outline=accent, width=3)
            draw.text((x + 18, y + 16), content[:58], font=_font(23, True), fill=ink)
        elif kind in ("diagram", "flowchart"):
            steps = data.get("steps") if isinstance(data.get("steps"), list) else []
            parts = [str(s).strip() for s in steps if str(s).strip()][:5]
            if not parts:
                parts = [p.strip() for p in content.replace("->", "→").split("→") if p.strip()][:5]
            if len(parts) < 2:
                parts = [content[:30]]
            box_w = min(178, (w - 20) // max(1, len(parts)) - 18)
            for i, part in enumerate(parts):
                bx = x + i * (box_w + 20)
                color = _with_alpha(self.accent, alpha) if i % 2 == 0 else _with_alpha(_shade(self.theme["ink"], 0.82), alpha)
                draw.rounded_rectangle([bx, y + 16, bx + box_w, y + 78], radius=10, fill=color)
                for line_no, line in enumerate(_wrap(part, 18)[:2]):
                    draw.text((bx + 12, y + 28 + line_no * 19), line[:20], font=_font(15, True), fill=white)
                if i < len(parts) - 1:
                    draw.line([bx + box_w + 2, y + 47, bx + box_w + 16, y + 47], fill=accent, width=4)
                    draw.polygon([(bx + box_w + 18, y + 47), (bx + box_w + 11, y + 42), (bx + box_w + 11, y + 52)], fill=accent)
        elif kind == "timeline":
            events = data.get("events") if isinstance(data.get("events"), list) else []
            events = [e for e in events if isinstance(e, dict)][:5]
            if not events:
                labels = [p.strip() for p in content.replace("->", "→").split("→") if p.strip()][:5]
                events = [{"label": label, "detail": ""} for label in labels]
            if events:
                line_y = y + 38
                draw.line([x + 14, line_y, x + w - 18, line_y], fill=accent, width=4)
                step = (w - 40) / max(1, len(events) - 1) if len(events) > 1 else 0
                for i, event in enumerate(events):
                    ex = x + 18 + i * step
                    draw.ellipse([ex - 8, line_y - 8, ex + 8, line_y + 8], fill=accent, outline=white, width=2)
                    label = str(event.get("label", ""))[:22]
                    note = str(event.get("detail", ""))[:24]
                    draw.text((ex - 34, line_y - 34), label, font=_font(14, True), fill=ink)
                    if note:
                        draw.text((ex - 34, line_y + 16), note, font=_font(12), fill=muted)
        elif kind == "comparison":
            left = data.get("left") if isinstance(data.get("left"), dict) else {}
            right = data.get("right") if isinstance(data.get("right"), dict) else {}
            if not left and not right:
                pieces = content.split(" vs ", 1)
                left = {"title": pieces[0], "points": []}
                right = {"title": pieces[1] if len(pieces) > 1 else "", "points": []}
            gap = 14
            panel_w = (w - gap) // 2
            for side, panel, color in (
                (0, left, _with_alpha(self.accent, alpha)),
                (1, right, _with_alpha(_shade(self.theme["ink"], 0.78), alpha)),
            ):
                px = x + side * (panel_w + gap)
                draw.rounded_rectangle([px, y + 8, px + panel_w, y + 160], radius=10, fill=(255, 255, 255, min(alpha, 230)), outline=color, width=3)
                draw.rectangle([px, y + 8, px + panel_w, y + 40], fill=color)
                draw.text((px + 10, y + 15), str(panel.get("title", "") or "—")[:28], font=_font(15, True), fill=white)
                points = panel.get("points") if isinstance(panel.get("points"), list) else []
                for pi, point in enumerate([str(p) for p in points][:3]):
                    draw.text((px + 12, y + 54 + pi * 30), "• " + point[:30], font=_font(14), fill=ink)
        elif kind == "metric":
            value = str(data.get("value") or content).strip()[:22]
            label = str(data.get("label") or detail or "").strip()[:42]
            draw.rounded_rectangle([x, y + 4, x + w, y + 102], radius=14, fill=(255, 255, 255, min(alpha, 225)), outline=accent, width=3)
            draw.text((x + 22, y + 14), value, font=_font(42, True), fill=accent)
            if label:
                draw.text((x + 24, y + 70), label, font=_font(15), fill=muted)
        elif kind == "chart":
            labels = data.get("labels") if isinstance(data.get("labels"), list) else []
            values = data.get("values") if isinstance(data.get("values"), list) else []
            bars = []
            if labels and values:
                bars = [(str(label), _number(value)) for label, value in zip(labels, values)][:7]
            if not bars:
                items = [i.strip() for i in content.split(",") if i.strip()][:7]
                for item in items:
                    label, _, raw_value = item.partition(":")
                    value = _number(raw_value) if raw_value.strip() else 24 + (_seed(item) % 5) * 14
                    bars.append((label.strip() or item[:11], value))
            if bars:
                max_h = 100
                top = y + 18
                max_value = max([abs(value) for _, value in bars] + [1.0])
                bar_w = min(62, (w - 40) // len(bars) - 12)
                draw.line([x + 8, top + max_h, x + w - 8, top + max_h], fill=ink, width=3)
                for i, (label, value) in enumerate(bars):
                    height = max(10, int(max_h * abs(value) / max_value))
                    bx = x + 18 + i * (bar_w + 12)
                    draw.rectangle([bx, top + max_h - height, bx + bar_w, top + max_h], fill=accent)
                    draw.text((bx, top + max_h + 7), str(label)[:11], font=_font(12), fill=ink)
                    draw.text((bx, top + max_h - height - 18), str(value)[:7], font=_font(11, True), fill=muted)
        elif kind == "list":
            items = _content_lines(content) or [content]
            for i, item in enumerate(items):
                draw.ellipse([x + 4, y + i * 34 + 5, x + 22, y + i * 34 + 23], fill=accent)
                draw.text((x + 12, y + i * 34 + 8), str(i + 1), font=_font(12, True), fill=white)
                draw.text((x + 32, y + i * 34 + 2), item[:58], font=_font(19), fill=ink)
        elif kind == "arrow":
            draw.line([x, y + 20, x + w - 30, y + 20], fill=accent, width=4)
            draw.polygon([(x + w - 16, y + 20), (x + w - 34, y + 10), (x + w - 34, y + 30)], fill=accent)
            draw.text((x + 8, y + 30), content[:64], font=_font(18), fill=ink)
        elif kind in ("quote", "callout"):
            draw.rounded_rectangle([x, y + 4, x + w, y + 76], radius=12, fill=(255, 255, 255, min(alpha, 220)), outline=accent, width=2)
            draw.rectangle([x, y + 4, x + 8, y + 76], fill=accent)
            prefix = "“" if kind == "quote" else "!"
            draw.text((x + 22, y + 14), f"{prefix} {content}"[:78], font=_font(17, True), fill=ink)
        else:
            for line_no, line in enumerate(_wrap(content, 56)[:3]):
                draw.text((x + 4, y + line_no * 34), line[:64], font=_font(20), fill=ink)
        if detail and kind not in ("metric", "timeline", "comparison"):
            draw.text((x + 4, y + element["height"] - 24), "↳ " + detail[:62], font=_font(14), fill=muted)
        source = str(element.get("source") or "").strip()
        if source:
            badge = f"[{source}]"
            badge_w = max(36, len(badge) * 9 + 14)
            draw.rounded_rectangle([x + w - badge_w, y + 2, x + w, y + 24], radius=8, fill=_with_alpha(self.accent, min(alpha, 230)))
            draw.text((x + w - badge_w + 7, y + 6), badge, font=_font(12, True), fill=white)

    def _draw_board(self, beat: Dict[str, Any], idx: int, t: float) -> Image.Image:
        board = self.blank_board.copy()
        overlay = Image.new("RGBA", (BOARD_W, FRAME_H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        ink = self.theme["ink"]

        draw.rectangle([0, 0, BOARD_W, 10], fill=_with_alpha(self.accent, 255))
        draw.text((34, 26), beat["title"][:58], font=_font(27, True), fill=ink)
        draw.line([34, 68, min(BOARD_W - 34, 34 + len(beat["title"]) * 16), 68], fill=self.accent, width=4)
        if beat.get("sources"):
            source_text = "Sources: " + " · ".join(beat["sources"][:4])
            draw.text((BOARD_W - 34 - len(source_text) * 7, 30), source_text[:62], font=_font(12, True), fill=_with_alpha(_shade(self.theme["ink"], 0.72), 230))

        duration = max(0.1, beat["end_time"] - beat["start_time"])
        progress = _clamp((t - beat["start_time"]) / duration)
        for element in beat["elements"]:
            local = _smooth((progress - element["reveal_at"]) / 0.10)
            if local <= 0.01:
                continue
            alpha = int(255 * local)
            shifted = dict(element)
            shifted["y"] = element["y"] + int((1 - local) * 16)
            self._draw_element(draw, shifted, alpha)

        explanation = beat["explanation"] or beat["emphasis"]
        if explanation:
            lines = _wrap(explanation, 82)[:2]
            draw.rounded_rectangle([24, FRAME_H - 116, BOARD_W - 24, FRAME_H - 34], radius=12, fill=(24, 32, 48, 238))
            for line_no, line in enumerate(lines):
                draw.text((42, FRAME_H - 102 + line_no * 30), line[:86], font=_font(17), fill=(245, 248, 255, 255))

        draw.rectangle([24, FRAME_H - 20, BOARD_W - 24, FRAME_H - 14], fill=(210, 216, 226, 255))
        draw.rectangle([24, FRAME_H - 20, 24 + int((BOARD_W - 48) * progress), FRAME_H - 14], fill=_with_alpha(self.accent, 255))
        board = Image.alpha_composite(board.convert("RGBA"), overlay).convert("RGB")
        return board

    # ── Camera and lip-sync ────────────────────────────────────────────────────

    def _camera_key(self, scene: Dict[str, Any]) -> Tuple[float, float, float]:
        presenter = scene.get("presenter") or {}
        name = str(presenter.get("camera") or "medium").lower()
        return CAMERA_PRESETS.get(name, CAMERA_PRESETS["medium"])

    def _camera_at(self, t: float) -> Camera:
        if not self.scenes:
            return Camera()
        centers = [(s["start_time"] + s["end_time"]) / 2 for s in self.scenes]
        if t <= centers[0]:
            zoom, sx, sy = self.camera_keys[0]
        elif t >= centers[-1]:
            zoom, sx, sy = self.camera_keys[-1]
        else:
            idx = bisect.bisect_right(centers, t) - 1
            mix = _smooth((t - centers[idx]) / max(0.1, centers[idx + 1] - centers[idx]))
            a, b = self.camera_keys[idx], self.camera_keys[idx + 1]
            zoom = a[0] + (b[0] - a[0]) * mix
            sx = a[1] + (b[1] - a[1]) * mix
            sy = a[2] + (b[2] - a[2]) * mix

        scene, idx = self._scene_at(t)
        local = _clamp((t - scene["start_time"]) / max(0.1, scene["end_time"] - scene["start_time"]))
        # A sine envelope makes within-beat camera moves continuous at beat
        # boundaries: the effect is zero at both ends, so nothing snaps.
        envelope = math.sin(math.pi * local)
        name = str((scene.get("presenter") or {}).get("camera") or "").lower()
        if name == "push":
            zoom += 0.07 * envelope
        elif name == "pull":
            zoom -= 0.07 * envelope
        elif name == "pan_left":
            sx += 0.35 * envelope
        elif name == "pan_right":
            sx -= 0.35 * envelope
        return Camera(zoom=max(0.85, zoom), shift_x=sx, shift_y=sy)

    def _mouth_state(self, t: float) -> Tuple[float, float]:
        if not self.cues:
            return MOUTH_PARAMS["rest"]
        idx = bisect.bisect_right(self.cue_times, t) - 1
        if idx < 0:
            return MOUTH_PARAMS["rest"]
        current = MOUTH_PARAMS.get(self.cues[idx][1], MOUTH_PARAMS["rest"])
        previous = MOUTH_PARAMS.get(self.cues[idx - 1][1], MOUTH_PARAMS["rest"]) if idx > 0 else current
        gap = max(0.02, min(0.10, self.cue_times[idx] - (self.cue_times[idx - 1] if idx > 0 else self.cue_times[idx] - 0.1)))
        blend = _smooth((t - self.cue_times[idx]) / gap)
        openness = previous[0] + (current[0] - previous[0]) * blend
        width = previous[1] + (current[1] - previous[1]) * blend
        if openness > 0.2:
            openness += 0.022 * math.sin(2 * math.pi * 8.5 * t)
        return _clamp(openness, 0.02, 1.0), _clamp(width, 0.2, 1.08)

    def _blink_state(self, t: float) -> float:
        cycle = 3.8 + (self.global_seed % 11) * 0.13
        phase = (t + self.global_seed * 0.017) % cycle
        if phase > 0.14:
            return 0.0
        return 1.0 - _smooth(abs(phase - 0.07) / 0.07)

    # ── Presenter ──────────────────────────────────────────────────────────────

    def _draw_avatar(self, draw: ImageDraw.ImageDraw, scene: Dict[str, Any], t: float, seed: int) -> None:
        """Fallback drawn presenter, animated on absolute time (never per scene)."""
        phase = 2 * math.pi * 0.31 * t + seed
        breathe = math.sin(phase) * 2.4 * self.motion
        tilt = math.sin(phase * 0.61) * 5.0 * self.motion
        head_x = PRESENTER_W / 2 + tilt
        head_y = 172 + breathe
        blink = self._blink_state(t)
        gaze = math.sin(t * 0.63 + seed) * 2.2 + 1.5
        openness, width = self._mouth_state(t)

        presenter = scene.get("presenter") or {}
        gesture = str(presenter.get("gesture", "resting")).lower()
        expression = str(presenter.get("expression", "neutral")).lower()
        gesture_phase = math.sin(t * 1.15 + seed)

        draw.rounded_rectangle(
            [105, 320 + breathe, 325, 690], radius=28,
            fill=self.shirt, outline=_shade(self.shirt, 0.62), width=4,
        )
        draw.polygon([(196, 320 + breathe), (215, 370 + breathe), (234, 320 + breathe)], fill=(255, 255, 255))
        draw.polygon(
            [(207, 360 + breathe), (216, 360 + breathe), (222, 430 + breathe),
             (211, 448 + breathe), (201, 430 + breathe)],
            fill=self.accent,
        )

        if gesture == "pointing":
            hand_r = (400 + gesture_phase * 8 * self.motion, 296 + gesture_phase * 10 * self.motion)
            hand_l = (100 + gesture_phase * 4 * self.motion, 470)
        elif gesture == "raising_hand":
            hand_r = (330 + gesture_phase * 13 * self.motion, 205 + gesture_phase * 14 * self.motion)
            hand_l = (100 + gesture_phase * 4 * self.motion, 470)
        elif gesture == "explaining":
            hand_r = (355 + gesture_phase * 20 * self.motion, 330 - gesture_phase * 28 * self.motion)
            hand_l = (70 - gesture_phase * 18 * self.motion, 340 + gesture_phase * 26 * self.motion)
        elif gesture == "writing":
            hand_r = (345 + gesture_phase * 8 * self.motion, 430 + math.cos(t * 1.8) * 12 * self.motion)
            hand_l = (104, 470)
        else:
            hand_r = (330 + gesture_phase * 7 * self.motion, 470 + gesture_phase * 8 * self.motion)
            hand_l = (92 - gesture_phase * 7 * self.motion, 470 - gesture_phase * 8 * self.motion)

        for shoulder, hand in (((126, 352 + breathe), hand_l), ((304, 352 + breathe), hand_r)):
            elbow = ((shoulder[0] + hand[0]) / 2, (shoulder[1] + hand[1]) / 2 + 18)
            draw.line([shoulder, elbow, hand], fill=_shade(self.shirt, 0.82), width=18, joint="curve")
            draw.ellipse([hand[0] - 14, hand[1] - 14, hand[0] + 14, hand[1] + 14], fill=self.skin, outline=_shade(self.skin, 0.8), width=2)

        draw.rectangle([head_x - 18, head_y + 48, head_x + 18, head_y + 94], fill=_shade(self.skin, 0.92))
        draw.ellipse([head_x - 64, head_y - 74, head_x + 64, head_y + 74], fill=self.skin, outline=_shade(self.skin, 0.72), width=3)
        draw.ellipse([head_x - 76, head_y - 8, head_x - 56, head_y + 24], fill=_shade(self.skin, 0.94))
        draw.ellipse([head_x + 56, head_y - 8, head_x + 76, head_y + 24], fill=_shade(self.skin, 0.94))

        style = self.config["style"]
        hair_color = (210, 212, 216) if style == "mentor" else self.hair
        draw.pieslice([head_x - 66, head_y - 80, head_x + 66, head_y + 16], 180, 360, fill=hair_color)
        if style == "student":
            draw.polygon(
                [(head_x - 60, head_y - 26), (head_x + 58, head_y - 36),
                 (head_x + 46, head_y - 4), (head_x - 42, head_y + 6)],
                fill=hair_color,
            )
        if style == "scientist":
            for ex in (head_x - 27, head_x + 27):
                draw.ellipse([ex - 21, head_y - 16, ex + 21, head_y + 20], outline=ink_color(self.theme), width=3)
            draw.line([head_x - 6, head_y, head_x + 6, head_y], fill=ink_color(self.theme), width=3)

        brow_dy = -4 if openness > 0.45 or expression == "excited" else (2 if expression == "thinking" else 0)
        draw.line([head_x - 48, head_y - 24 + brow_dy, head_x - 14, head_y - 31 + brow_dy], fill=_shade(self.hair, 0.85), width=4)
        draw.line([head_x + 14, head_y - 31 + brow_dy, head_x + 48, head_y - 24 + brow_dy], fill=_shade(self.hair, 0.85), width=4)

        eye_ry = max(1, int(10 * (1 - blink)))
        for ex in (head_x - 27, head_x + 27):
            draw.ellipse(
                [ex - 14, head_y - 12 - eye_ry, ex + 14, head_y - 12 + eye_ry],
                fill=(255, 255, 255), outline=ink_color(self.theme), width=2,
            )
            if blink < 0.8:
                draw.ellipse([ex - 5 + gaze, head_y - 18, ex + 5 + gaze, head_y - 6], fill=(30, 36, 48))
        draw.line([head_x - 3, head_y - 6, head_x - 9, head_y + 19, head_x + 5, head_y + 21], fill=_shade(self.skin, 0.76), width=3)

        mx, my = head_x, head_y + 48
        if openness < 0.12:
            draw.line([mx - 17, my, mx + 17, my], fill=_shade(self.skin, 0.62), width=3)
        else:
            mw, mh = 10 + 24 * width, 4 + 26 * openness
            draw.ellipse([mx - mw / 2, my - mh / 2, mx + mw / 2, my + mh / 2], fill=(92, 28, 36))
            draw.ellipse([mx - mw / 2 + 3, my - mh / 2 + 2, mx + mw / 2 - 3, my - mh / 2 + 7], fill=(255, 255, 255))
            if openness > 0.55:
                draw.ellipse([mx - 7, my + mh / 2 - 8, mx + 7, my + mh / 2], fill=(206, 78, 92))

        for cx in (head_x - 42, head_x + 42):
            draw.ellipse([cx - 9, head_y + 28, cx + 9, head_y + 42], fill=_shade(self.skin, 0.93))
        if openness > 0.3:
            for wave in range(2):
                r = 13 + wave * 12 + int(openness * 6)
                draw.arc([mx + 28, my - r, mx + 28 + 2 * r, my + r], start=300, end=60, fill=self.accent, width=3)
        draw.ellipse([head_x - 4, 438 + breathe, head_x + 4, 446 + breathe], fill=self.accent)
        draw.ellipse([head_x - 4, 472 + breathe, head_x + 4, 480 + breathe], fill=self.accent)

    def _scene_at(self, t: float) -> Tuple[Dict[str, Any], int]:
        for idx, scene in enumerate(self.scenes):
            if t < scene["end_time"]:
                return scene, idx
        return self.scenes[-1], len(self.scenes) - 1

    def _pose_for_scene(self, scene: Dict[str, Any]) -> str:
        presenter = scene.get("presenter") or {}
        gesture = str(presenter.get("gesture") or "").lower()
        expression = str(presenter.get("expression") or "").lower()
        if gesture == "pointing":
            return "pointing"
        if gesture == "writing":
            return "writing"
        if gesture == "explaining":
            return "explaining"
        if gesture in ("resting", "idle"):
            return "idle"
        if expression in ("happy", "excited", "thinking", "concerned"):
            return expression
        return "default"

    def _broll_at(self, t: float):
        for clip in self.broll_clips:
            frame = clip.frame_at(t)
            if frame is None:
                continue
            local = clip.local_time(t)
            fade_in = _smooth(local / 0.45)
            fade_out = _smooth((clip.duration - local) / 0.55)
            alpha = _clamp(min(fade_in, fade_out))
            return frame, alpha, clip
        return None

    # ── Frame / video ──────────────────────────────────────────────────────────

    def render_frame(self, t: float) -> Image.Image:
        """Draw the frame at absolute time ``t`` (reused-buffer semantics)."""
        frame = self.frame
        scene, idx = self._scene_at(t)
        beat = self.beats[idx]

        frame.paste(self.panel_clear, (0, 0))
        board = self._draw_board(beat, idx, t)
        frame.paste(board, (BOARD_X, 0))

        # Dissolve the previous board out instead of hard-cutting to a new slide.
        local = t - beat["start_time"]
        if idx > 0 and local < CROSSFADE_SECONDS:
            alpha = int(255 * (1 - _smooth(local / CROSSFADE_SECONDS)))
            if alpha > 2:
                mask = Image.new("L", (BOARD_W, FRAME_H), alpha)
                frame.paste(self.full_boards[idx - 1], (BOARD_X, 0), mask)

        camera = self._camera_at(t)
        draw = ImageDraw.Draw(frame)

        # Slow ambient motion behind the presenter reinforces parallax.
        glow_x = int(PRESENTER_W / 2 + camera.shift_x * 18)
        draw.ellipse([glow_x - 120, 96, glow_x + 120, 336], outline=_with_alpha(self.accent, 40), width=3)

        character = self.pose_characters.get(self._pose_for_scene(scene)) or self.main_character
        if character:
            sprite = character.animate(
                t, camera, self.motion, self.global_seed,
                mouth_state=self._mouth_state(t), blink=self._blink_state(t),
            )
            composite_character(frame, sprite, (0, 0), shadow=True)
        else:
            self._draw_avatar(draw, scene, t, self.global_seed)

        for support_idx, character in enumerate(self.supporting_characters):
            support_camera = Camera(
                zoom=camera.zoom * 0.92,
                shift_x=-camera.shift_x * 0.4,
                shift_y=camera.shift_y * 0.4,
            )
            sprite = character.animate(t, support_camera, self.motion * 0.6, self.global_seed + support_idx * 37)
            x = BOARD_X + BOARD_W - 218 - support_idx * 172
            y = 372 + int(math.sin(2 * math.pi * 0.21 * t + support_idx) * 7 * self.motion)
            composite_character(frame, sprite, (x, y), shadow=False)

        broll = self._broll_at(t)
        if broll:
            broll_frame, alpha, clip = broll
            if alpha >= 0.999:
                frame.paste(broll_frame, (0, 0))
            elif alpha > 0.01:
                frame.paste(Image.blend(frame.copy(), broll_frame, alpha), (0, 0))
            if alpha > 0.5:
                overlay = ImageDraw.Draw(frame)
                label = f"{clip.purpose.upper()} · {clip.label}"
                overlay.rectangle([0, FRAME_H - 42, FRAME_W, FRAME_H], fill=(9, 15, 25))
                overlay.text((24, FRAME_H - 31), label[:118], font=_font(15, True), fill=(240, 245, 255))

        # No full-frame accent sweep here: the frame is RGB, so an RGBA fill
        # with a low alpha would be drawn as a solid diagonal stripe.
        return frame

    def render_video(self, audio_path: str, output_path: str, duration: float) -> None:
        if duration <= 0:
            raise RuntimeError("Cannot render: audio duration is zero.")
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{FRAME_W}x{FRAME_H}", "-r", str(FPS), "-i", "-",
            "-i", audio_path,
            "-filter_complex", "[0:v]format=yuv420p[v]",
            "-map", "[v]", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-c:a", "aac", "-b:a", "192k",
            "-t", f"{duration:.3f}",
            output_path,
        ]
        process = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
        )
        assert process.stdin is not None
        frames = max(1, int(math.ceil(duration * FPS)))
        try:
            for index in range(frames):
                process.stdin.write(self.render_frame(index / FPS).tobytes())
            process.stdin.close()
            stderr = process.stderr.read().decode("utf-8", "replace") if process.stderr else ""
            code = process.wait()
        except Exception:
            process.kill()
            process.wait()
            raise
        finally:
            for clip in self.broll_clips:
                clip.close()
        if code != 0:
            raise RuntimeError(f"FFmpeg cinematic render failed: {stderr[-800:]}")


def ink_color(theme: Dict[str, Any]) -> Tuple[int, int, int]:
    return tuple(theme["ink"])
