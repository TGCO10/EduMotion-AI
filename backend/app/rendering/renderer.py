"""
Final video rendering.

The project now renders a real animated video: every frame is drawn at
``app.animation.video.FPS`` with a moving, lip-synced presenter and animated
board content. The original uploaded audio is always the soundtrack.
"""
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..animation.video import AnimatedVideoRenderer, FPS
from ..audio import validate_audio_with_ffprobe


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
):
    """
    Render the final continuous MP4.

    ``presenter_assets_dir`` and ``board_assets_dir`` remain in the signature so
    older callers keep working. Uploaded ``character_images`` are animated with
    cinematic 2.5D motion; without them the drawn presenter is used.
    """
    if not Path(audio_path).exists():
        raise RuntimeError(f"Original audio file not found: {audio_path}")
    if not scenes:
        raise RuntimeError("Cannot render: storyboard has no scenes.")
    if not output_path:
        raise RuntimeError("Cannot render: output path is required.")

    duration = validate_audio_with_ffprobe(audio_path)["duration"]
    animated = AnimatedVideoRenderer(
        scenes=scenes,
        lipsync_cues=lipsync_cues,
        avatar_config=avatar_config,
        character_images=character_images,
    )
    animated.render_video(audio_path=audio_path, output_path=output_path, duration=duration)

    if not Path(output_path).exists() or Path(output_path).stat().st_size == 0:
        raise RuntimeError("Rendered video is empty.")
