"""
Semi-automatic Google Flow workflow.

Flow is a consumer studio, not an API.  The app therefore writes precise
character-sheet and B-roll prompts.  The user renders those in Flow, uploads the
results, and the renderer rigs/composites them locally.
"""
from typing import Any, Dict, List, Optional

from .animation.avatar import CHARACTER_POSES, normalize_avatar_config


STYLE_DESCRIPTIONS = {
    "ghibli": "hand-painted Studio Ghibli inspired anime, warm watercolour backgrounds, soft cel shading",
    "pixel": "detailed 32-bit pixel art, crisp limited palette, clean pixel clusters",
    "anime": "clean modern anime illustration, expressive eyes, polished cel shading",
    "none": "faithful stylised illustration of the uploaded photo, natural proportions",
}

POSE_DESCRIPTIONS = {
    "default": "relaxed neutral standing pose, facing the camera",
    "idle": "relaxed idle standing pose, arms slightly away from the body",
    "explaining": "one hand open toward the viewer as if explaining an idea",
    "pointing": "one arm extended to the side, pointing at an unseen board",
    "thinking": "hand near the chin, thoughtful expression, looking slightly up",
    "writing": "one hand raised as if holding a marker, writing on an unseen board",
    "happy": "warm smile, open friendly posture",
    "excited": "energetic smile, animated open gesture",
    "concerned": "concerned thoughtful expression, hand near the chest",
}

NEGATIVE_PROMPT = (
    "text, letters, watermark, logo, extra fingers, extra limbs, deformed hands, "
    "blurry, low resolution, cropped head, duplicate character, multiple people, "
    "busy background, photorealistic skin texture"
)


def _scene_get(scene: Any, key: str, default: Any = "") -> Any:
    if isinstance(scene, dict):
        return scene.get(key, default)
    return getattr(scene, key, default)


def character_sheet_prompts(
    character_name: str = "the presenter",
    art_style: str = "ghibli",
) -> List[Dict[str, str]]:
    """Prompts for a consistent character sheet in every pose the rig needs."""
    style = STYLE_DESCRIPTIONS.get(art_style, STYLE_DESCRIPTIONS["ghibli"])
    prompts = []
    for pose in CHARACTER_POSES:
        pose_text = POSE_DESCRIPTIONS[pose]
        prompts.append({
            "pose": pose,
            "title": f"{pose.replace('_', ' ').title()} pose",
            "prompt": (
                f"Full-body character sheet of {character_name}, {style}. "
                f"{pose_text}. Same character, same face, same outfit and same colours "
                "in every image. Centered, head to toe visible, front three-quarter view, "
                "plain pure-white background, even studio lighting, no shadows on the "
                "background. 3:4 portrait composition, high detail, clean silhouette."
            ),
            "negative_prompt": NEGATIVE_PROMPT,
        })
    return prompts


def broll_shot_list(
    main_topic: str,
    scenes: List[Any],
    art_style: str = "ghibli",
    max_shots: int = 6,
) -> List[Dict[str, Any]]:
    """Create a small, budget-capped list of decorative B-roll shots."""
    style = STYLE_DESCRIPTIONS.get(art_style, STYLE_DESCRIPTIONS["ghibli"])
    topic = str(main_topic or "the lecture topic").strip() or "the lecture topic"
    shots: List[Dict[str, Any]] = []

    shots.append({
        "shot_id": "broll_intro",
        "start_time": 0.0,
        "duration": 4.5,
        "title": "Cold open / topic atmosphere",
        "prompt": (
            f"Cinematic educational B-roll, {style}. A beautiful atmospheric shot that "
            f"introduces {topic}. Slow push-in camera, shallow depth of field, no people "
            "speaking, no text, no diagrams, no logos. 16:9 widescreen, 5 seconds."
        ),
        "reason": "Covers the opening seconds with a cinematic establishing shot.",
    })

    if not scenes or len(shots) >= max_shots:
        return shots

    # Prefer beats with a concrete visual subject; spread shots across the lesson.
    candidates = list(scenes)
    step = max(1, len(candidates) // max(1, max_shots - 1))
    chosen = candidates[::step][: max(1, max_shots - 1)]
    for index, scene in enumerate(chosen, start=1):
        title = str(_scene_get(scene, "title", "") or f"Beat {index}").strip()
        explanation = str(_scene_get(scene, "explanation", "") or "").strip()
        visual_prompt = str(_scene_get(scene, "visual_prompt", "") or "").strip()
        start = float(_scene_get(scene, "start_time", 0.0) or 0.0)
        start = max(start, 0.0)
        if shots and start < shots[-1]["start_time"] + shots[-1]["duration"] + 0.5:
            start = shots[-1]["start_time"] + shots[-1]["duration"] + 0.5
        shots.append({
            "shot_id": f"broll_{index}",
            "start_time": round(start, 2),
            "duration": 4.0,
            "title": title[:120],
            "prompt": (
                f"Cinematic educational B-roll, {style}. Visual metaphor for '{title}' "
                f"within a lesson about {topic}. "
                f"{(visual_prompt or explanation)[:240]} "
                "Slow lateral camera move, atmospheric lighting, no people speaking, "
                "no on-screen text, no diagrams, no logos. 16:9 widescreen, 4 seconds."
            ),
            "reason": f"Decorative concept shot for the beat '{title}'.",
        })
        if len(shots) >= max_shots:
            break
    return shots


def build_flow_prompts(
    project: Any,
    storyboard: Any = None,
    avatar_config: Optional[Dict[str, Any]] = None,
    character_name: str = "",
) -> Dict[str, Any]:
    """Return the full Flow prompt payload for a project."""
    config = normalize_avatar_config(avatar_config or getattr(project, "avatar_config", None))
    art_style = config.get("art_style", "ghibli")
    topic = (
        getattr(storyboard, "main_topic", None)
        if storyboard is not None
        else None
    ) or getattr(project, "title", "") or "Lecture"
    scenes = list(getattr(storyboard, "scenes", None) or []) if storyboard is not None else []
    name = (character_name or "the presenter").strip()[:120]

    return {
        "project_id": str(getattr(project, "id", "")),
        "art_style": art_style,
        "character_prompts": character_sheet_prompts(name, art_style),
        "broll_shots": broll_shot_list(topic, scenes, art_style, max_shots=6),
        "instructions": [
            "Open Google Flow and generate one character image for each pose prompt.",
            "Keep the same character description and seed where possible so the outfit stays consistent.",
            "Export character images as PNG with a plain white background.",
            "Upload each pose under Characters and tag its pose in the dropdown.",
            "Generate the listed B-roll shots; export MP4 at 16:9, 4-6 seconds, muted.",
            "Upload each clip under Flow Import with its start time and purpose.",
            "Run full processing or Save & Re-render to composite everything.",
        ],
    }
