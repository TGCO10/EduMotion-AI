"""
Final video rendering.

Primary path: compose silent LTX-Video clips (or deterministic local slides when
the worker is unavailable) with crisp Pillow text over the original audio. The
legacy continuous presenter renderer remains available when no LTX worker URL is
configured.
"""
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..animation.video import AnimatedVideoRenderer, FPS
from ..audio import validate_audio_with_ffprobe
from ..config import settings


OUTPUT_WIDTH = 1280
OUTPUT_HEIGHT = 720


def render_video(
    project_id: str,
    audio_path: str,
    scenes: List[Dict[str, Any]],
    lipsync_cues: List[Dict[str, Any]],
    presenter_assets_dir: str = "",
    board_assets_dir: str = "",
    output_path: str = "",
    avatar_config: Optional[Dict[str, Any]] = None,
    character_images: Optional[List[Dict[str, Any]]] = None,
    broll_clips: Optional[List[Dict[str, Any]]] = None,
    scene_assets_dir: str = "",
):
    """
    Render the final continuous MP4.

    Primary path: per-scene LTX-Video clips from the Colab worker (or local
    static slides when ``USE_MOCK_VIDEO=true`` or the tunnel is unreachable),
    composited with crisp Pillow text and the original audio.

    Legacy path: the local continuous presenter renderer, used when no LTX URL
    is configured and mock mode is off. ``presenter_assets_dir`` and
    ``board_assets_dir`` remain in the signature for older callers.
    """
    if not Path(audio_path).exists():
        raise RuntimeError(f"Original audio file not found: {audio_path}")
    if not scenes:
        raise RuntimeError("Cannot render: storyboard has no scenes.")
    if not output_path:
        raise RuntimeError("Cannot render: output path is required.")

    duration = validate_audio_with_ffprobe(audio_path)["duration"]

    if settings.USE_MOCK_VIDEO or settings.LTX_VIDEO_API_URL:
        from ..animation.ltx_composer import compose_scene_video

        compose_scene_video(
            audio_path=audio_path,
            scenes=scenes,
            output_path=output_path,
            duration=duration,
            work_dir=scene_assets_dir,
            api_url=settings.LTX_VIDEO_API_URL,
            api_token=settings.LTX_VIDEO_API_TOKEN,
            mock=settings.USE_MOCK_VIDEO,
            width=settings.LTX_VIDEO_WIDTH,
            height=settings.LTX_VIDEO_HEIGHT,
            num_frames=settings.LTX_VIDEO_NUM_FRAMES,
            steps=settings.LTX_VIDEO_STEPS,
            timeout=settings.LTX_VIDEO_TIMEOUT,
            retries=settings.LTX_VIDEO_RETRIES,
        )
    else:
        animated = AnimatedVideoRenderer(
            scenes=scenes,
            lipsync_cues=lipsync_cues,
            avatar_config=avatar_config,
            character_images=character_images,
            broll_clips=broll_clips,
        )
        animated.render_video(audio_path=audio_path, output_path=output_path, duration=duration)

    if not Path(output_path).exists() or Path(output_path).stat().st_size == 0:
        raise RuntimeError("Rendered video is empty.")
