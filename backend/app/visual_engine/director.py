"""Visual director and scene planner.

The director turns validated storyboard beats into an explicit visual plan:
which treatment each beat needs, which camera move supports it, and which
deterministic teaching labels stay in code-rendered overlays.  It is deliberately
rule-based and deterministic so offline rendering is reproducible and a model's
weak visual choice cannot turn every beat into a GPU request.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, Iterable, List, Optional

from .types import (
    BROLL_TYPES,
    CAMERA_ANGLES,
    CAMERA_MOVEMENTS,
    IMAGE_TYPES,
    MOTION_TYPES,
    SHOT_TYPES,
    TRANSITIONS,
    VIDEO_TYPES,
    VisualType,
    normalise_visual_type,
)

#: Never ask for more than this many GPU video shots in one lecture.
MAX_CINEMATIC_SHOTS = 3

_DIAGRAM_HINTS = re.compile(
    r"\b(hierarch|tier|level|layer|process|workflow|flow|step|cycle|pipeline|"
    r"structure|framework|org(?:anisation|anization)?|chain|relationship)\b",
    re.IGNORECASE,
)
_TIMELINE_HINTS = re.compile(
    r"\b(timeline|history|histor|century|decade|year|era|chronolog|evolution|"
    r"stage|phase)\b",
    re.IGNORECASE,
)
_CHART_HINTS = re.compile(
    r"\b(chart|graph|percentage|percent|rate|distribution|comparison|metric|"
    r"growth|share|statistic|data)\b",
    re.IGNORECASE,
)
_MAP_HINTS = re.compile(
    r"\b(map|geograph|region|country|continent|city|location|spatial|route)\b",
    re.IGNORECASE,
)
_CINEMATIC_HINTS = re.compile(
    r"\b(cinematic|establish|atmosphere|real world|factory|office|city|landscape|"
    r"laboratory|workshop|street|nature|ocean|space)\b",
    re.IGNORECASE,
)

_VIDEO_SAFE_MOVEMENTS = CAMERA_MOVEMENTS
_ELEMENT_TYPE_MAP = {
    "chart": VisualType.CHART.value,
    "timeline": VisualType.TIMELINE.value,
    "flowchart": VisualType.DIAGRAM.value,
    "diagram": VisualType.DIAGRAM.value,
    "comparison": VisualType.DIAGRAM.value,
    "metric": VisualType.CHART.value,
    "equation": VisualType.MOTION_GRAPHIC.value,
    "list": VisualType.MOTION_GRAPHIC.value,
    "quote": VisualType.MOTION_GRAPHIC.value,
    "title": VisualType.MINIMAL_TITLE.value,
}


def _text(scene: Dict[str, Any]) -> str:
    parts = [
        scene.get("title"),
        scene.get("explanation"),
        scene.get("educational_emphasis"),
        scene.get("motion_intent"),
        scene.get("transcript_ref"),
    ]
    return " ".join(str(part) for part in parts if part)


def infer_visual_type(scene: Dict[str, Any], index: int = 0) -> str:
    """Choose a visual treatment from the beat's teaching content."""
    explicit = normalise_visual_type(scene.get("visual_type"))
    if explicit:
        return explicit

    elements = [element for element in (scene.get("visual_elements") or []) if isinstance(element, dict)]
    element_types = [str(element.get("type") or "").lower() for element in elements]
    text = _text(scene)

    # Structured data wins: charts, timelines and diagrams teach themselves.
    if "chart" in element_types or "metric" in element_types:
        return VisualType.CHART.value
    if "timeline" in element_types:
        return VisualType.TIMELINE.value
    if "flowchart" in element_types or "diagram" in element_types:
        return VisualType.DIAGRAM.value
    if "comparison" in element_types:
        return VisualType.DIAGRAM.value

    if _TIMELINE_HINTS.search(text):
        return VisualType.TIMELINE.value
    if _CHART_HINTS.search(text):
        return VisualType.CHART.value
    if _MAP_HINTS.search(text):
        return VisualType.MAP.value
    if _DIAGRAM_HINTS.search(text):
        return VisualType.DIAGRAM.value
    if _CINEMATIC_HINTS.search(text):
        return VisualType.CINEMATIC_VIDEO.value

    # Default rhythm: a moving still, with occasional kinetic typography.
    return (
        VisualType.ANIMATED_IMAGE.value
        if index % 3 != 1
        else VisualType.MOTION_GRAPHIC.value
    )


def _normalise_camera(scene: Dict[str, Any], visual_type: str, index: int) -> Dict[str, str]:
    camera = scene.get("camera") if isinstance(scene.get("camera"), dict) else {}
    shot = str(camera.get("shot_type") or "").strip().lower()
    movement = str(camera.get("movement") or "").strip().lower()
    angle = str(camera.get("angle") or "").strip().lower()
    if shot not in SHOT_TYPES:
        shot = ["wide", "medium", "close_up", "top_down"][index % 4]
    if movement not in CAMERA_MOVEMENTS:
        if visual_type in MOTION_TYPES:
            movement = "static"
        else:
            movement = ["slow_push_in", "pan_right", "pull_out", "pan_left"][index % 4]
    if angle not in CAMERA_ANGLES:
        angle = "top_down" if visual_type in MOTION_TYPES else "eye_level"
    return {"shot_type": shot, "movement": movement, "angle": angle}


def _normalise_transition(value: Any, index: int, visual_type: str) -> str:
    text = str(value or "").strip().lower()
    if text not in TRANSITIONS:
        if visual_type in MOTION_TYPES:
            text = "fade" if index else "cut"
        else:
            text = "dissolve"
    return text


def _stable_seed(scene: Dict[str, Any]) -> int:
    key = str(scene.get("scene_id") or scene.get("title") or "scene")
    return int(hashlib.sha1(key.encode("utf-8")).hexdigest()[:8], 16) % (2**31 - 1)


def _animation_prompt(scene: Dict[str, Any], camera: Dict[str, str], visual_type: str) -> str:
    existing = str(scene.get("animation_prompt") or "").strip()
    if existing:
        return existing[:500]
    movement = camera["movement"].replace("_", " ")
    if visual_type == VisualType.CINEMATIC_VIDEO.value:
        return f"Continuous {movement} shot with natural subject motion."
    if visual_type == VisualType.ANIMATED_IMAGE.value:
        return f"Slow {movement} across the still image, subtle parallax and depth."
    if visual_type == VisualType.DIAGRAM.value:
        return "Elements appear in teaching order while connectors draw between them."
    if visual_type == VisualType.CHART.value:
        return "Bars or values grow from the baseline as their labels fade in."
    if visual_type == VisualType.TIMELINE.value:
        return "A timeline draws left to right, revealing each event in sequence."
    if visual_type == VisualType.MAP.value:
        return "Regions highlight in sequence while the camera settles on the key area."
    return "Kinetic type and shapes build in a deliberate teaching sequence."


def plan_visuals(
    scenes: Iterable[Dict[str, Any]],
    *,
    max_cinematic: int = MAX_CINEMATIC_SHOTS,
) -> List[Dict[str, Any]]:
    """Return normalised scene dictionaries with a coherent visual plan."""
    planned: List[Dict[str, Any]] = []
    cinematic_count = 0
    previous_type = ""

    for index, raw in enumerate(scenes or []):
        if not isinstance(raw, dict):
            continue
        scene = dict(raw)
        visual_type = infer_visual_type(scene, index)

        # A GPU shot is a scarce resource: cap it and keep it meaningful.
        if visual_type == VisualType.CINEMATIC_VIDEO.value:
            if cinematic_count >= max_cinematic:
                visual_type = VisualType.ANIMATED_IMAGE.value
            else:
                cinematic_count += 1
        # Avoid the same structured treatment for every adjacent beat.
        if visual_type == previous_type and visual_type in (
            VisualType.ANIMATED_IMAGE.value,
            VisualType.MINIMAL_TITLE.value,
        ):
            visual_type = VisualType.MOTION_GRAPHIC.value

        camera = _normalise_camera(scene, visual_type, index)
        scene["visual_type"] = visual_type
        scene["camera"] = camera
        scene["scene_transition"] = _normalise_transition(
            scene.get("scene_transition"), index, visual_type
        )
        scene["animation_prompt"] = _animation_prompt(scene, camera, visual_type)
        scene.setdefault("reference_image_prompt", "")
        render_config = scene.get("render_config")
        if not isinstance(render_config, dict):
            render_config = {}
        render_config.setdefault("provider", "auto")
        render_config.setdefault("seed", _stable_seed(scene))
        render_config.setdefault("priority", "normal")
        render_config.setdefault("requested_type", visual_type)
        scene["render_config"] = render_config
        planned.append(scene)
        previous_type = visual_type

    return planned


def scene_visual_summary(scene: Dict[str, Any]) -> Dict[str, Any]:
    """Small, API-safe summary of a scene's visual plan for the frontend."""
    camera = scene.get("camera") if isinstance(scene.get("camera"), dict) else {}
    return {
        "visual_type": normalise_visual_type(scene.get("visual_type")) or VisualType.ANIMATED_IMAGE.value,
        "shot_type": camera.get("shot_type") or "medium",
        "movement": camera.get("movement") or "static",
        "angle": camera.get("angle") or "eye_level",
        "transition": str(scene.get("scene_transition") or "dissolve"),
    }
