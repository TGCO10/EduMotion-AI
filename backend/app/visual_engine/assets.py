"""Scene asset planning, generation, validation, caching and fallback."""
from __future__ import annotations

import asyncio
import concurrent.futures
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from ..animation.ltx_client import scene_seed, scene_visual_prompt
from .cache import SceneAssetCache, asset_cache_key
from .providers.base import ProviderError
from .registry import ProviderRegistry
from .types import (
    BROLL_TYPES,
    DEFAULT_NEGATIVE_PROMPT,
    IMAGE_TYPES,
    MOTION_TYPES,
    GeneratedAsset,
    SceneGenerationRequest,
    VIDEO_TYPES,
)

logger = logging.getLogger(__name__)

_FATAL_TOKENS = (
    "connect", "timeout", "timed out", "refused", "getaddrinfo", "nodename",
    "network", "unreachable", "not configured",
)


@dataclass
class SceneAsset:
    scene_id: str
    index: int
    path: str
    media_type: str
    provider: str
    model_version: str = ""
    requested_type: str = ""
    visual_type: str = ""
    fallback: bool = False
    ai_generated: bool = False
    error: str = ""
    cache_key: str = ""
    cached: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def manifest(self) -> Dict[str, Any]:
        return {
            "scene_id": self.scene_id,
            "index": self.index,
            "requested_type": self.requested_type,
            "visual_type": self.visual_type,
            "provider": self.provider,
            "model_version": self.model_version,
            "media_type": self.media_type,
            "fallback": bool(self.fallback),
            "ai_generated": bool(self.ai_generated),
            "error": self.error,
            "cache_key": self.cache_key,
            "cached": bool(self.cached),
            "asset_filename": Path(self.path).name if self.path else "",
            "metadata": dict(self.metadata),
        }


def _run_async(coroutine):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coroutine)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coroutine).result()


def _is_fatal(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(token in text for token in _FATAL_TOKENS)


def _select_broll(scene: Dict[str, Any], clips: Optional[Sequence[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    if not clips:
        return None
    wanted = str(scene.get("render_config", {}).get("broll_id") or "")
    if wanted:
        for clip in clips:
            if str(clip.get("id") or "") == wanted and Path(str(clip.get("path") or "")).exists():
                return clip
    start = float(scene.get("start_time") or 0.0)
    end = float(scene.get("end_time") or start)
    candidates = [clip for clip in clips if Path(str(clip.get("path") or "")).exists()]
    if not candidates:
        return None
    inside = [
        clip for clip in candidates
        if start <= float(clip.get("start_time") or 0.0) < max(end, start + 0.1)
    ]
    pool = inside or candidates
    return min(pool, key=lambda clip: abs(float(clip.get("start_time") or 0.0) - start))


def _fallback_used(requested_type: str, provider_name: str, had_error: bool) -> bool:
    if requested_type in BROLL_TYPES:
        return provider_name == "motion_graphics"
    if requested_type in MOTION_TYPES:
        return provider_name != "motion_graphics"
    if requested_type in VIDEO_TYPES or requested_type in IMAGE_TYPES:
        return provider_name == "motion_graphics" or had_error
    return had_error


def generate_scene_asset(
    scene: Dict[str, Any],
    index: int,
    *,
    registry: ProviderRegistry,
    cache: SceneAssetCache,
    style: Dict[str, Any],
    work_dir: str | Path,
    width: int,
    height: int,
    fps: int,
    duration: float,
    negative_prompt: str = DEFAULT_NEGATIVE_PROMPT,
    broll_clips: Optional[Sequence[Dict[str, Any]]] = None,
    force: bool = False,
    mock: bool = False,
    disabled: Optional[set] = None,
    cache_version: str = "1",
) -> SceneAsset:
    """Generate one scene, preferring cache then configured providers."""
    scene_id = str(scene.get("scene_id") or f"scene_{index + 1}")
    requested_type = str(scene.get("visual_type") or "animated_image")
    prompt = scene_visual_prompt(scene)
    seed = int(scene.get("render_config", {}).get("seed") or scene_seed(scene, index))
    work = Path(work_dir) / f"{index:03d}_{scene_id}"
    work.mkdir(parents=True, exist_ok=True)
    disabled = disabled if disabled is not None else set()

    if requested_type in BROLL_TYPES:
        clip = _select_broll(scene, broll_clips)
        if clip:
            return SceneAsset(
                scene_id=scene_id, index=index, path=str(clip["path"]),
                media_type="video", provider="existing_broll",
                model_version="imported", requested_type=requested_type,
                visual_type=requested_type, fallback=False, ai_generated=False,
                metadata={"label": clip.get("label", ""), "purpose": clip.get("purpose", "")},
            )

    candidates = registry.candidates(requested_type)
    if mock:
        candidates = [provider for provider in candidates if provider.name == "motion_graphics"] or candidates
    errors: List[str] = []

    for provider in candidates:
        if provider.name in disabled:
            errors.append(f"{provider.name}: skipped after earlier fatal failure")
            continue
        key = asset_cache_key(
            scene,
            provider=provider.name,
            model_version=provider.model_version,
            visual_type=requested_type,
            prompt=prompt,
            seed=seed,
            width=width,
            height=height,
            fps=fps,
            duration=duration,
            style=style,
            cache_version=cache_version,
        )
        if not force:
            hit = cache.lookup(key)
            if hit:
                asset = SceneAsset(
                    scene_id=scene_id, index=index, path=str(hit["path"]),
                    media_type=str(hit.get("media_type") or "video"),
                    provider=str(hit.get("provider") or provider.name),
                    model_version=str(hit.get("model_version") or provider.model_version),
                    requested_type=requested_type,
                    visual_type=requested_type,
                    fallback=bool(hit.get("fallback")),
                    ai_generated=bool(hit.get("ai_generated")),
                    error=str(hit.get("error") or ""),
                    cache_key=key, cached=True,
                )
                logger.info("[visual] scene %s cache hit (%s)", scene_id, provider.name)
                return asset

        request = SceneGenerationRequest(
            scene=scene, visual_type=requested_type, prompt=prompt,
            negative_prompt=negative_prompt,
            animation_prompt=str(scene.get("animation_prompt") or ""),
            seed=seed, width=width, height=height, fps=fps,
            duration=duration, output_dir=str(work), style=style,
            force=force,
        )
        try:
            generated: GeneratedAsset = _run_async(provider.generate(request))
        except ProviderError as exc:
            errors.append(f"{provider.name}: {exc}")
            logger.warning("[visual] scene %s provider %s failed: %s", scene_id, provider.name, exc)
            if _is_fatal(exc):
                disabled.add(provider.name)
            continue
        except Exception as exc:  # noqa: BLE001 - provider boundary must never crash render
            errors.append(f"{provider.name}: {exc}")
            logger.warning("[visual] scene %s provider %s crashed: %s", scene_id, provider.name, exc)
            if _is_fatal(exc):
                disabled.add(provider.name)
            continue

        if not generated.path:
            errors.append(f"{provider.name}: provider returned no asset")
            continue

        fallback = _fallback_used(requested_type, provider.name, False)
        entry = cache.store(
            key, generated.path,
            provider=generated.provider or provider.name,
            model_version=str(generated.metadata.get("model_version") or provider.model_version),
            prompt=prompt,
            media_type=generated.media_type,
            fallback=fallback or generated.fallback,
            ai_generated=generated.ai_generated,
            settings={
                "width": width, "height": height, "fps": fps,
                "duration": round(float(duration), 3), "seed": seed,
            },
            error="; ".join(errors),
        )
        realised = (
            "motion_graphic"
            if provider.name == "motion_graphics" and requested_type not in MOTION_TYPES
            else requested_type
        )
        return SceneAsset(
            scene_id=scene_id, index=index, path=str(entry["path"]),
            media_type=generated.media_type,
            provider=generated.provider or provider.name,
            model_version=str(entry.get("model_version") or provider.model_version),
            requested_type=requested_type, visual_type=realised,
            fallback=bool(entry.get("fallback")),
            ai_generated=generated.ai_generated,
            error="; ".join(errors),
            cache_key=key, cached=False,
            metadata=dict(generated.metadata),
        )

    # Should be unreachable when motion graphics is installed, but fail clearly.
    raise RuntimeError(
        f"No visual provider could render scene {scene_id}: " + ("; ".join(errors) or "none configured")
    )


def prepare_scene_assets(
    scenes: Iterable[Dict[str, Any]],
    *,
    registry: ProviderRegistry,
    cache_dir: str | Path,
    style: Dict[str, Any],
    work_dir: str | Path,
    width: int,
    height: int,
    fps: int,
    cache_enabled: bool = True,
    cache_version: str = "1",
    broll_clips: Optional[Sequence[Dict[str, Any]]] = None,
    force_indices: Optional[Iterable[int]] = None,
    force_all: bool = False,
    mock: bool = False,
) -> List[SceneAsset]:
    """Generate assets for the full timeline, sharing one fatal-provider set."""
    cache = SceneAssetCache(cache_dir, enabled=cache_enabled)
    force_set = {int(index) for index in (force_indices or [])}
    assets: List[SceneAsset] = []
    disabled: set = set()
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        duration = float(scene.get("duration") or (float(scene.get("end_time") or 0) - float(scene.get("start_time") or 0)))
        assets.append(generate_scene_asset(
            scene, index,
            registry=registry, cache=cache, style=style, work_dir=work_dir,
            width=width, height=height, fps=fps, duration=max(0.25, duration),
            broll_clips=broll_clips,
            force=force_all or index in force_set,
            mock=mock, disabled=disabled, cache_version=cache_version,
        ))
    return assets


def manifest_summary(assets: Iterable[SceneAsset]) -> Dict[str, Any]:
    items = [asset.manifest() for asset in assets]
    return {
        "scenes": items,
        "scene_count": len(items),
        "generated_count": sum(1 for item in items if item["ai_generated"]),
        "fallback_count": sum(1 for item in items if item["fallback"]),
        "providers": sorted({item["provider"] for item in items}),
    }
