"""
Avatar appearance, source and motion configuration.

The same normalisation helper is used by the API (so saved settings are clean)
and by the frame renderer (so missing/invalid values never break a render).

``presenter_mode`` values:
  * ``auto``   - use an uploaded character image when one exists, else draw one
  * ``image``  - force the uploaded image presenter
  * ``drawn``  - force the procedurally drawn presenter
"""
import re
from typing import Any, Dict


AVATAR_STYLES = ("teacher", "scientist", "mentor", "student")
ART_STYLES = ("ghibli", "pixel", "anime", "none")
BACKGROUND_THEMES = ("classroom", "ocean", "sunset", "neutral")
MOTION_LEVELS = ("calm", "normal", "energetic")
PRESENTER_MODES = ("auto", "image", "drawn")
CHARACTER_POSES = (
    "default", "idle", "explaining", "pointing", "thinking",
    "writing", "happy", "excited", "concerned",
)

DEFAULT_AVATAR_CONFIG: Dict[str, Any] = {
    "style": "teacher",
    "skin_tone": "#F2C9A0",
    "hair_color": "#33251C",
    "shirt_color": "#2F6FED",
    "accent_color": "#FF6B35",
    "background_theme": "classroom",
    "motion": "normal",
    "presenter_mode": "auto",
    "art_style": "ghibli",
    "character_asset_id": "",
    "remove_background": True,
    "mirror_character": False,
    "mouth_x": 0.50,
    "mouth_y": 0.42,
    "mouth_width": 0.22,
    "mouth_height": 0.09,
}

_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _color(value: Any, fallback: str) -> str:
    if isinstance(value, str) and _COLOR_RE.match(value.strip()):
        return value.strip().upper()
    return fallback


def _choice(value: Any, choices: tuple, fallback: str) -> str:
    if isinstance(value, str) and value.strip().lower() in choices:
        return value.strip().lower()
    return fallback


def _number(value: Any, fallback: float, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, number))


def normalize_avatar_config(config: Any) -> Dict[str, Any]:
    """Return a complete, validated config dictionary with all keys present."""
    source = config if isinstance(config, dict) else {}
    result = dict(DEFAULT_AVATAR_CONFIG)
    result["style"] = _choice(source.get("style"), AVATAR_STYLES, DEFAULT_AVATAR_CONFIG["style"])
    result["background_theme"] = _choice(
        source.get("background_theme"), BACKGROUND_THEMES, DEFAULT_AVATAR_CONFIG["background_theme"]
    )
    result["motion"] = _choice(source.get("motion"), MOTION_LEVELS, DEFAULT_AVATAR_CONFIG["motion"])
    result["presenter_mode"] = _choice(
        source.get("presenter_mode"), PRESENTER_MODES, DEFAULT_AVATAR_CONFIG["presenter_mode"]
    )
    result["art_style"] = _choice(
        source.get("art_style"), ART_STYLES, DEFAULT_AVATAR_CONFIG["art_style"]
    )
    for key in ("skin_tone", "hair_color", "shirt_color", "accent_color"):
        result[key] = _color(source.get(key), DEFAULT_AVATAR_CONFIG[key])

    asset_id = source.get("character_asset_id")
    result["character_asset_id"] = str(asset_id).strip()[:100] if asset_id is not None else ""

    for key in ("remove_background", "mirror_character"):
        value = source.get(key, DEFAULT_AVATAR_CONFIG[key])
        result[key] = value if isinstance(value, bool) else bool(DEFAULT_AVATAR_CONFIG[key])

    result["mouth_x"] = _number(source.get("mouth_x"), 0.50, 0.05, 0.95)
    result["mouth_y"] = _number(source.get("mouth_y"), 0.42, 0.05, 0.95)
    result["mouth_width"] = _number(source.get("mouth_width"), 0.22, 0.05, 0.60)
    result["mouth_height"] = _number(source.get("mouth_height"), 0.09, 0.02, 0.30)
    return result
