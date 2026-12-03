"""Lecture-level visual style profile.

Every scene of a lecture shares one palette, lighting language and treatment so
adjacent generated assets feel like they belong to the same film.  The profile is
deterministic for a given topic so repeated renders stay visually stable.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable, List

from .types import STYLE_VERSION

#: Curated palettes; each is a complete, coherent colour story.
PALETTES: List[Dict[str, Any]] = [
    {
        "name": "teal_amber",
        "background": "#0F2830",
        "surface": "#173B47",
        "text": "#F4F1E8",
        "muted": "#9DB8BD",
        "accent": "#F2A541",
        "accent_secondary": "#4FD1C5",
    },
    {
        "name": "ink_rose",
        "background": "#201A2B",
        "surface": "#2E253D",
        "text": "#F6F0EA",
        "muted": "#B8A9C9",
        "accent": "#E86A92",
        "accent_secondary": "#F2C879",
    },
    {
        "name": "midnight_blue",
        "background": "#0B1B33",
        "surface": "#14294A",
        "text": "#EAF1FB",
        "muted": "#91A9C9",
        "accent": "#5AA9E6",
        "accent_secondary": "#F6BD60",
    },
    {
        "name": "forest_paper",
        "background": "#12241D",
        "surface": "#1D362C",
        "text": "#F1F4EC",
        "muted": "#A8C0B2",
        "accent": "#7BC96F",
        "accent_secondary": "#E4D6A7",
    },
    {
        "name": "charcoal_coral",
        "background": "#1C1C1C",
        "surface": "#2C2C2C",
        "text": "#F3EFE8",
        "muted": "#B1ACA3",
        "accent": "#FF7A5C",
        "accent_secondary": "#63C5DA",
    },
]

TREATMENTS = ("cinematic_documentary", "editorial_explainer", "clean_technical")


def _digest(value: str) -> str:
    return hashlib.sha1(str(value or "lecture").encode("utf-8")).hexdigest()


def build_style_profile(
    scenes: Iterable[Dict[str, Any]],
    topic: str = "",
    *,
    seed: str = "",
) -> Dict[str, Any]:
    """Derive a stable, lecture-wide style profile from the topic."""
    scene_list = [scene for scene in scenes if isinstance(scene, dict)]
    key = f"{topic}|{seed}" if topic or seed else "|".join(
        str(scene.get("scene_id") or scene.get("title") or "") for scene in scene_list
    )
    digest = _digest(key or "lecture")
    palette_index = int(digest[:8], 16) % len(PALETTES)
    treatment = TREATMENTS[int(digest[8:12], 16) % len(TREATMENTS)]
    recurring = []
    for scene in scene_list[:6]:
        title = str(scene.get("title") or "").strip()
        if title:
            recurring.append(title)
    return {
        "version": STYLE_VERSION,
        "visual_treatment": treatment,
        "lighting": "soft_directional",
        "mood": "focused",
        "camera_grammar": "measured_push_and_reveal",
        "palette": PALETTES[palette_index],
        "recurring_motifs": recurring[:3],
        "aspect_ratio": "16:9",
        "text_safe_area": "lower_third",
    }


def normalise_style_profile(value: Any, fallback_topic: str = "") -> Dict[str, Any]:
    """Return a valid style profile, filling missing fields from a fresh one."""
    base = build_style_profile([], fallback_topic)
    if not isinstance(value, dict):
        return base
    profile = dict(base)
    for key in (
        "version", "visual_treatment", "lighting", "mood", "camera_grammar",
        "aspect_ratio", "text_safe_area",
    ):
        if isinstance(value.get(key), str) and value[key].strip():
            profile[key] = value[key].strip()[:80]
    palette = value.get("palette")
    if isinstance(palette, dict):
        merged = dict(base["palette"])
        for key, item in palette.items():
            if isinstance(item, str) and item.strip():
                merged[str(key)[:40]] = item.strip()[:40]
        profile["palette"] = merged
    motifs = value.get("recurring_motifs")
    if isinstance(motifs, list):
        profile["recurring_motifs"] = [str(item)[:120] for item in motifs[:4] if str(item).strip()]
    return profile
