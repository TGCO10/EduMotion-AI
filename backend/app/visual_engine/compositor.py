"""Provider-independent hybrid compositor.

The compositor owns only timing, motion, typography, transitions, the original
audio track and final validation.  It receives validated scene assets from the
provider registry and never assumes which engine produced them.
"""
from __future__ import annotations

import logging
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from ..animation.ltx_composer import (
    _concat_segments,
    _image_to_clip,
    _mux_original_audio,
    _run_ffmpeg,
    _segment_duration,
    normalise_scene_timeline,
)
from ..animation.static_slides import render_text_overlay
from ..audio import validate_audio_with_ffprobe, validate_video_output
from .assets import manifest_summary, prepare_scene_assets
from .director import plan_visuals
from .providers.animated_image import animate_image
from .registry import ProviderRegistry

logger = logging.getLogger(__name__)


def _fade_filter(transition: str, duration: float) -> str:
    """Short, intentional boundary treatment that preserves exact duration."""
    transition = str(transition or "cut").lower()
    fade = min(0.32, max(0.08, float(duration) / 4.0))
    if transition == "dissolve":
        return f",fade=t=in:st=0:d={fade:.3f}"
    if transition == "fade":
        out_start = max(0.0, float(duration) - fade)
        return f",fade=t=in:st=0:d={fade:.3f},fade=t=out:st={out_start:.3f}:d={fade:.3f}"
    if transition == "wipe":
        return f",fade=t=in:st=0:d={fade:.3f}"
    return ""


def _video_with_overlay(
    clip_path: Path,
    overlay_path: Path,
    duration: float,
    output_path: Path,
    *,
    width: int,
    height: int,
    fps: int,
    transition: str = "cut",
) -> Path:
    fade = _fade_filter(transition, duration)
    filter_complex = (
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},fps={fps},format=yuv420p[base];"
        f"[base][1:v]overlay=0:0:format=auto,format=yuv420p{fade}[v]"
    )
    _run_ffmpeg([
        "ffmpeg", "-y", "-loglevel", "error",
        "-stream_loop", "-1", "-i", str(clip_path),
        "-loop", "1", "-i", str(overlay_path),
        "-filter_complex", filter_complex,
        "-map", "[v]", "-an", "-t", f"{_segment_duration(duration):.3f}",
        "-r", str(fps),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", str(output_path),
    ], label="scene composition")
    return output_path


def compose_visual_video(
    audio_path: str,
    scenes: Iterable[Dict[str, Any]],
    output_path: str,
    *,
    registry: ProviderRegistry,
    style: Dict[str, Any],
    cache_dir: str | Path,
    work_dir: str = "",
    duration: Optional[float] = None,
    width: int = 1280,
    height: int = 720,
    fps: int = 24,
    cache_enabled: bool = True,
    cache_version: str = "1",
    broll_clips: Optional[Sequence[Dict[str, Any]]] = None,
    force_indices: Optional[Iterable[int]] = None,
    force_all: bool = False,
    mock: bool = False,
) -> Dict[str, Any]:
    """Render a complete lecture film and return its honest render manifest."""
    if not str(output_path):
        raise RuntimeError("Cannot compose: output path is required.")
    audio = Path(audio_path)
    if not audio.exists():
        raise RuntimeError(f"Original audio file not found: {audio_path}")
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    if duration is None or float(duration) <= 0:
        duration = validate_audio_with_ffprobe(str(audio))["duration"]
    duration = float(duration)
    if duration <= 0:
        raise RuntimeError("Cannot compose: audio duration is zero.")

    planned = plan_visuals(scenes)
    timeline = normalise_scene_timeline(planned, duration)
    parent = Path(work_dir) if work_dir else destination.parent
    parent.mkdir(parents=True, exist_ok=True)
    work = parent / f"_visual_work_{uuid.uuid4().hex[:10]}"
    work.mkdir(parents=True, exist_ok=True)

    try:
        assets = prepare_scene_assets(
            timeline,
            registry=registry,
            cache_dir=cache_dir,
            style=style,
            work_dir=work,
            width=width,
            height=height,
            fps=fps,
            cache_enabled=cache_enabled,
            cache_version=cache_version,
            broll_clips=broll_clips,
            force_indices=force_indices,
            force_all=force_all,
            mock=mock,
        )
        if len(assets) < len(timeline):
            raise RuntimeError("Visual generation did not return an asset for every scene.")

        segments: List[Path] = []
        for index, scene in enumerate(timeline):
            scene_duration = float(scene["duration"])
            asset = assets[index]
            asset_path = Path(asset.path)
            overlay = work / f"overlay_{index:03d}.png"
            render_text_overlay(scene, overlay, width=width, height=height)
            segment = work / f"seg_{index:03d}.mp4"
            transition = str(scene.get("scene_transition") or "cut")

            if not asset_path.exists():
                # A cached path can disappear between lookup and composition.
                logger.warning("[visual] asset missing for scene %s; using slide", index + 1)
                from ..animation.static_slides import render_scene_slide
                slide = work / f"slide_{index:03d}.png"
                render_scene_slide(scene, slide, width=width, height=height)
                _image_to_clip(slide, scene_duration, segment)
            elif asset.media_type == "image":
                animated = work / f"animated_{index:03d}.mp4"
                movement = str((scene.get("camera") or {}).get("movement") or "slow_push_in")
                animate_image(
                    asset_path, animated, movement=movement,
                    width=width, height=height, fps=fps, duration=scene_duration,
                )
                _video_with_overlay(
                    animated, overlay, scene_duration, segment,
                    width=width, height=height, fps=fps, transition=transition,
                )
            else:
                _video_with_overlay(
                    asset_path, overlay, scene_duration, segment,
                    width=width, height=height, fps=fps, transition=transition,
                )
            segments.append(segment)

        silent = work / "silent_concat.mp4"
        _concat_segments(segments, silent)
        _mux_original_audio(silent, audio, destination, duration)
        meta = validate_video_output(str(destination))
        manifest = manifest_summary(assets)
        manifest.update({
            "pipeline": "hybrid",
            "width": width,
            "height": height,
            "fps": fps,
            "duration": meta.get("duration"),
            "video_streams": meta.get("video_streams"),
            "audio_streams": meta.get("audio_streams"),
            "style": style,
            "scenes": [
                {
                    **item,
                    "start_time": round(float(timeline[item["index"]]["start_time"]), 3),
                    "end_time": round(float(timeline[item["index"]]["end_time"]), 3),
                    "transition": timeline[item["index"]].get("scene_transition", "cut"),
                }
                for item in manifest["scenes"]
            ],
        })
        logger.info("[visual] final hybrid video written -> %s", destination)
        return {"output_path": str(destination), "manifest": manifest}
    finally:
        shutil.rmtree(work, ignore_errors=True)
