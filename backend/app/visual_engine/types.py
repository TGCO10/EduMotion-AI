"""Typed contracts for the hybrid visual pipeline.

The rest of the application must not depend directly on LTX, ComfyUI or any one
rendering tool.  Providers implement :class:`VisualProvider`; the visual director
chooses a :class:`VisualType`; the compositor only consumes generated assets.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class VisualType(str, Enum):
    CINEMATIC_VIDEO = "cinematic_video"
    ANIMATED_IMAGE = "animated_image"
    MOTION_GRAPHIC = "motion_graphic"
    DIAGRAM = "diagram"
    CHART = "chart"
    TIMELINE = "timeline"
    MAP = "map"
    EXISTING_BROLL = "existing_broll"
    MINIMAL_TITLE = "minimal_title"


VISUAL_TYPES = {item.value for item in VisualType}

#: Types that are best produced as motion footage.
VIDEO_TYPES = {VisualType.CINEMATIC_VIDEO.value}

#: Types that can start from a generated still image.
IMAGE_TYPES = {VisualType.ANIMATED_IMAGE.value}

#: Types that are always drawn programmatically (crisp, deterministic).
MOTION_TYPES = {
    VisualType.MOTION_GRAPHIC.value,
    VisualType.DIAGRAM.value,
    VisualType.CHART.value,
    VisualType.TIMELINE.value,
    VisualType.MAP.value,
    VisualType.MINIMAL_TITLE.value,
}

#: Types that may use an imported Flow/B-roll clip.
BROLL_TYPES = {VisualType.EXISTING_BROLL.value}

STYLE_VERSION = "2026.1"

DEFAULT_NEGATIVE_PROMPT = (
    "photorealistic, 3d render, blurry, garbled text, watermark, distorted, "
    "letters, words, numbers, captions, subtitles, equations, logos, UI, "
    "low quality, jpeg artifacts, extra limbs, deformed hands, duplicate subject, "
    "split screen, collage, border, frame"
)

#: Camera vocabulary shared by the director, providers and compositor.
SHOT_TYPES = {"wide", "medium", "close_up", "macro", "aerial", "top_down"}
CAMERA_MOVEMENTS = {
    "slow_push_in", "push_in", "pull_out", "pan_left", "pan_right", "tilt",
    "orbit", "tracking", "static",
}
CAMERA_ANGLES = {"eye_level", "low_angle", "high_angle", "top_down"}
TRANSITIONS = {"cut", "dissolve", "match_cut", "wipe", "fade", "continuous"}


@dataclass
class ProviderHealth:
    """Capability/readiness report returned by every provider."""

    name: str
    ready: bool
    configured: bool = True
    detail: str = ""
    capabilities: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "ready": bool(self.ready),
            "configured": bool(self.configured),
            "detail": self.detail,
            "capabilities": list(self.capabilities),
        }


@dataclass
class SceneGenerationRequest:
    """Everything a provider needs to produce one scene asset."""

    scene: Dict[str, Any]
    visual_type: str
    prompt: str
    negative_prompt: str
    animation_prompt: str
    seed: int
    width: int
    height: int
    fps: int
    duration: float
    output_dir: str
    style: Dict[str, Any] = field(default_factory=dict)
    reference_image: Optional[str] = None
    force: bool = False

    @property
    def scene_id(self) -> str:
        return str(self.scene.get("scene_id") or "scene")


@dataclass
class GeneratedAsset:
    """A generated/rendered asset plus honest provenance metadata."""

    provider: str
    path: Optional[str] = None
    media_type: str = "video"  # video | image
    generated: bool = True
    fallback: bool = False
    ai_generated: bool = False
    error: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "provider": self.provider,
            "path": self.path,
            "media_type": self.media_type,
            "generated": bool(self.generated),
            "fallback": bool(self.fallback),
            "ai_generated": bool(self.ai_generated),
            "error": self.error,
            "metadata": dict(self.metadata),
        }


def normalise_visual_type(value: Any) -> str:
    """Return a valid visual type or an empty string (meaning: infer)."""
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "video": VisualType.CINEMATIC_VIDEO.value,
        "cinematic": VisualType.CINEMATIC_VIDEO.value,
        "image": VisualType.ANIMATED_IMAGE.value,
        "still": VisualType.ANIMATED_IMAGE.value,
        "animation": VisualType.MOTION_GRAPHIC.value,
        "graphic": VisualType.MOTION_GRAPHIC.value,
        "motion": VisualType.MOTION_GRAPHIC.value,
        "flowchart": VisualType.DIAGRAM.value,
        "process": VisualType.DIAGRAM.value,
        "hierarchy": VisualType.DIAGRAM.value,
        "broll": VisualType.EXISTING_BROLL.value,
        "b_roll": VisualType.EXISTING_BROLL.value,
        "title": VisualType.MINIMAL_TITLE.value,
    }
    text = aliases.get(text, text)
    return text if text in VISUAL_TYPES else ""
