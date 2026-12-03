"""Compose LTX-Video (or static fallback) clips into the final lecture MP4.

Every scene becomes a silent segment of exactly its storyboard duration:
- a silent LTX clip trimmed/looped to the beat, or a deterministic Pillow slide;
- a crisp transparent text overlay (``slide_overlay_text``) drawn by Pillow;
- all segments concatenated, then the original lecture audio muxed as the only
  audio track.

The pipeline never crashes because the Colab tunnel is unavailable: failed
scenes fall back to readable static slides.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from ..audio import validate_audio_with_ffprobe, validate_video_output
from .ltx_client import LTXVideoClient, generate_scene_clips
from .static_slides import render_scene_slide, render_text_overlay

logger = logging.getLogger(__name__)

OUTPUT_WIDTH = 1280
OUTPUT_HEIGHT = 720
OUTPUT_FPS = int(os.getenv("VIDEO_FPS", "24"))
FFMPEG = os.getenv("FFMPEG_BINARY", "ffmpeg")


def _number(value: Any, fallback: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def normalise_scene_timeline(scenes: Iterable[Dict[str, Any]], duration: float) -> List[Dict[str, Any]]:
    """Return contiguous, non-overlapping scenes covering the whole audio."""
    duration = max(_number(duration, 1.0), 1.0)
    items: List[Dict[str, Any]] = []
    for raw in scenes or []:
        if not isinstance(raw, dict):
            continue
        scene = dict(raw)
        start = max(0.0, min(_number(scene.get("start_time"), 0.0), duration))
        end = min(duration, max(start + 0.25, _number(scene.get("end_time"), start + 5.0)))
        items.append({**scene, "start_time": start, "end_time": end})

    if not items:
        items = [{
            "scene_id": "beat_1", "start_time": 0.0, "end_time": duration,
            "title": "Lecture overview",
        }]

    items.sort(key=lambda scene: (scene["start_time"], scene["end_time"]))
    items[0]["start_time"] = 0.0

    # Make the timeline a contiguous partition.  Overlaps are trimmed at the
    # current scene's start; genuine gaps extend the *previous* scene so later
    # transcript-synced timings are preserved.
    for index in range(1, len(items)):
        previous, current = items[index - 1], items[index]
        if current["start_time"] < previous["end_time"]:
            current["start_time"] = previous["end_time"]
        elif current["start_time"] > previous["end_time"]:
            previous["end_time"] = current["start_time"]
        if current["end_time"] <= current["start_time"]:
            current["end_time"] = min(duration, current["start_time"] + 0.5)

    items[-1]["end_time"] = duration
    if items[-1]["start_time"] >= duration:
        items[-1]["start_time"] = max(0.0, duration - 0.5)
        items[-1]["end_time"] = duration
        if len(items) > 1:
            items[-2]["end_time"] = items[-1]["start_time"]

    items = [scene for scene in items if scene["end_time"] - scene["start_time"] > 0.01]
    if not items:
        items = [{
            "scene_id": "beat_1", "start_time": 0.0, "end_time": duration,
            "title": "Lecture overview",
        }]

    items[0]["start_time"] = 0.0
    items[-1]["end_time"] = duration
    for index, scene in enumerate(items):
        scene["duration"] = max(0.05, scene["end_time"] - scene["start_time"])
        scene["index"] = index
    return items


def _run_ffmpeg(command: Sequence[str], label: str = "ffmpeg") -> None:
    try:
        result = subprocess.run(
            list(command),
            capture_output=True,
            text=True,
            timeout=3600,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            "ffmpeg not found. Install FFmpeg and ensure it is in PATH."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{label} timed out.") from exc
    if result.returncode != 0:
        raise RuntimeError(f"{label} failed: {result.stderr[-1200:]}")


def _run_async(coroutine):
    """Run the async LTX client from Celery, even if a loop already exists."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coroutine)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coroutine).result()


def _segment_duration(duration: float) -> float:
    """Pad one frame so frame rounding never leaves the last beat short.

    The final mux trims ``-t`` back to the exact audio duration, so a tiny
    over-run per segment is safe and keeps the video track covering the audio.
    """
    return float(duration) + 1.0 / OUTPUT_FPS


def _image_to_clip(image_path: Path, duration: float, output_path: Path) -> Path:
    _run_ffmpeg([
        FFMPEG, "-y", "-loglevel", "error",
        "-loop", "1", "-i", str(image_path),
        "-t", f"{_segment_duration(duration):.3f}",
        "-vf", f"scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT},format=yuv420p",
        "-r", str(OUTPUT_FPS), "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", str(output_path),
    ], label="static slide clip")
    return output_path


def _ltx_clip_with_overlay(
    clip_path: Path,
    overlay_path: Path,
    duration: float,
    output_path: Path,
) -> Path:
    """Trim/loop the silent clip to the beat and burn in the crisp text layer."""
    filter_complex = (
        f"[0:v]scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={OUTPUT_WIDTH}:{OUTPUT_HEIGHT},fps={OUTPUT_FPS},format=yuv420p[base];"
        "[base][1:v]overlay=0:0:format=auto,format=yuv420p[v]"
    )
    _run_ffmpeg([
        FFMPEG, "-y", "-loglevel", "error",
        "-stream_loop", "-1", "-i", str(clip_path),
        "-loop", "1", "-i", str(overlay_path),
        "-filter_complex", filter_complex,
        "-map", "[v]", "-an", "-t", f"{_segment_duration(duration):.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", str(output_path),
    ], label="LTX scene composition")
    return output_path


def _concat_line(path: Path) -> str:
    resolved = str(path.resolve()).replace("\\", "/").replace("'", "'\\''")
    return f"file '{resolved}'\n"


def _concat_segments(segments: Sequence[Path], output_path: Path) -> Path:
    list_path = output_path.parent / "concat.txt"
    with open(list_path, "w", encoding="utf-8") as handle:
        for segment in segments:
            handle.write(_concat_line(segment))

    copy_command = [
        FFMPEG, "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(list_path),
        "-c", "copy", "-an", str(output_path),
    ]
    try:
        _run_ffmpeg(copy_command, label="segment concatenation")
    except RuntimeError as exc:
        logger.warning("[ltx] stream-copy concat failed, re-encoding: %s", exc)
        _run_ffmpeg([
            FFMPEG, "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(list_path),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", "-an", str(output_path),
        ], label="segment concatenation (re-encode)")
    return output_path


def _mux_original_audio(video_path: Path, audio_path: Path, output_path: Path, duration: float) -> Path:
    _run_ffmpeg([
        FFMPEG, "-y", "-loglevel", "error",
        "-i", str(video_path), "-i", str(audio_path),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-t", f"{duration:.3f}", "-movflags", "+faststart",
        str(output_path),
    ], label="audio mux")
    return output_path


def _fallback_clips(count: int, reason: str) -> List[Dict[str, Any]]:
    return [
        {"index": index, "scene_id": f"scene_{index + 1}", "path": "",
         "source": "fallback", "error": reason}
        for index in range(count)
    ]


def _prepare_scene_clips(
    timeline: Sequence[Dict[str, Any]],
    work_dir: Path,
    *,
    api_url: str,
    api_token: str,
    mock: bool,
    width: int,
    height: int,
    num_frames: int,
    steps: int,
    timeout: float,
    retries: int,
) -> List[Dict[str, Any]]:
    if mock:
        logger.info("[ltx] USE_MOCK_VIDEO=true → rendering static slides locally")
        return _fallback_clips(len(timeline), "mock video enabled")
    if not api_url:
        logger.warning("[ltx] LTX_VIDEO_API_URL is empty → rendering static slides")
        return _fallback_clips(len(timeline), "LTX_VIDEO_API_URL is not configured")

    client = LTXVideoClient(
        api_url,
        api_token=api_token,
        timeout=timeout,
        retries=retries,
        width=width,
        height=height,
        num_frames=num_frames,
        steps=steps,
    )
    try:
        _run_async(client.health())
    except Exception as exc:  # noqa: BLE001 - fallback is mandatory
        logger.warning("[ltx] worker health check failed (%s); using static slides", exc)
        return _fallback_clips(len(timeline), f"worker health check failed: {exc}")

    try:
        results = _run_async(generate_scene_clips(
            timeline,
            work_dir / "ltx",
            client,
            num_frames=num_frames,
            steps=steps,
        ))
    except Exception as exc:  # noqa: BLE001 - never crash the pipeline
        logger.warning("[ltx] clip generation failed (%s); using static slides", exc)
        return _fallback_clips(len(timeline), f"clip generation failed: {exc}")

    by_index = {int(item.get("index", -1)): item for item in results}
    return [
        by_index.get(index, {
            "index": index, "path": "", "source": "fallback",
            "error": "missing LTX result",
        })
        for index in range(len(timeline))
    ]


def compose_scene_video(
    audio_path: str,
    scenes: Iterable[Dict[str, Any]],
    output_path: str,
    *,
    duration: Optional[float] = None,
    work_dir: str = "",
    api_url: str = "",
    api_token: str = "",
    mock: bool = False,
    width: int = 704,
    height: int = 480,
    num_frames: int = 121,
    steps: int = 28,
    timeout: float = 900.0,
    retries: int = 2,
) -> str:
    """Render the final MP4 from LTX clips (or static slides) plus original audio."""
    if not str(output_path):
        raise RuntimeError("Cannot compose: output path is required.")
    audio = Path(audio_path)
    if not audio.exists():
        raise RuntimeError(f"Original audio file not found: {audio_path}")
    destination = Path(output_path)

    if duration is None or duration <= 0:
        duration = validate_audio_with_ffprobe(str(audio))["duration"]
    duration = float(duration)
    if duration <= 0:
        raise RuntimeError("Cannot compose: audio duration is zero.")

    timeline = normalise_scene_timeline(scenes, duration)
    parent = Path(work_dir) if work_dir else destination.parent
    parent.mkdir(parents=True, exist_ok=True)
    work = parent / f"_ltx_work_{uuid.uuid4().hex[:10]}"
    work.mkdir(parents=True, exist_ok=True)
    destination.parent.mkdir(parents=True, exist_ok=True)

    try:
        clips = _prepare_scene_clips(
            timeline,
            work,
            api_url=api_url,
            api_token=api_token,
            mock=mock,
            width=width,
            height=height,
            num_frames=num_frames,
            steps=steps,
            timeout=timeout,
            retries=retries,
        )

        segments: List[Path] = []
        for index, scene in enumerate(timeline):
            scene_duration = float(scene["duration"])
            clip = clips[index] if index < len(clips) else {}
            clip_path = Path(str(clip.get("path") or ""))
            segment_path = work / f"seg_{index:03d}.mp4"

            if clip.get("source") == "ltx" and clip_path.exists() and clip_path.stat().st_size > 0:
                overlay_path = work / f"overlay_{index:03d}.png"
                render_text_overlay(scene, overlay_path)
                _ltx_clip_with_overlay(
                    clip_path, overlay_path, scene_duration, segment_path,
                )
            else:
                reason = str(clip.get("error") or "LTX clip unavailable")
                logger.info("[ltx] scene %s uses static slide (%s)", index + 1, reason)
                slide_path = work / f"slide_{index:03d}.png"
                render_scene_slide(scene, slide_path)
                _image_to_clip(slide_path, scene_duration, segment_path)
            segments.append(segment_path)

        silent_video = work / "silent_concat.mp4"
        _concat_segments(segments, silent_video)
        _mux_original_audio(silent_video, audio, destination, duration)
        validate_video_output(str(destination))
        logger.info("[ltx] final video written → %s", destination)
        return str(destination)
    finally:
        shutil.rmtree(work, ignore_errors=True)
