"""Hybrid visual pipeline: director, providers, cache and compositor."""
from .assets import SceneAsset, generate_scene_asset, manifest_summary, prepare_scene_assets
from .cache import SceneAssetCache, asset_cache_key
from .compositor import compose_visual_video
from .director import infer_visual_type, plan_visuals, scene_visual_summary
from .registry import ProviderRegistry, build_registry
from .style import build_style_profile, normalise_style_profile
from .types import (
    CAMERA_ANGLES,
    CAMERA_MOVEMENTS,
    DEFAULT_NEGATIVE_PROMPT,
    IMAGE_TYPES,
    MOTION_TYPES,
    SHOT_TYPES,
    TRANSITIONS,
    VIDEO_TYPES,
    GeneratedAsset,
    ProviderHealth,
    SceneGenerationRequest,
    VisualType,
    normalise_visual_type,
)

__all__ = [
    "SceneAsset", "generate_scene_asset", "manifest_summary", "prepare_scene_assets",
    "SceneAssetCache", "asset_cache_key", "compose_visual_video",
    "infer_visual_type", "plan_visuals", "scene_visual_summary",
    "ProviderRegistry", "build_registry",
    "build_style_profile", "normalise_style_profile",
    "CAMERA_ANGLES", "CAMERA_MOVEMENTS", "DEFAULT_NEGATIVE_PROMPT",
    "IMAGE_TYPES", "MOTION_TYPES", "SHOT_TYPES", "TRANSITIONS", "VIDEO_TYPES",
    "GeneratedAsset", "ProviderHealth", "SceneGenerationRequest",
    "VisualType", "normalise_visual_type",
]
