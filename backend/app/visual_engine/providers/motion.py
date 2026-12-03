"""Motion-graphics provider: always available on CPU when FFmpeg exists."""
from __future__ import annotations

from pathlib import Path

from ..types import GeneratedAsset, MOTION_TYPES, ProviderHealth, SceneGenerationRequest
from .base import VisualProvider, ffmpeg_available
from .motion_graphics import render_motion_graphic


class MotionGraphicsProvider(VisualProvider):
    name = "motion_graphics"
    model_version = "pillow-ffmpeg-1"
    capabilities = tuple(sorted(MOTION_TYPES | {"animated_image", "cinematic_video", "existing_broll"}))

    def __init__(self, *, width: int = 1280, height: int = 720, fps: int = 24):
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self._ready = ffmpeg_available()

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            name=self.name,
            ready=self._ready,
            configured=True,
            detail=(
                "Deterministic SVG/Pillow motion graphics with FFmpeg."
                if self._ready else "FFmpeg is not available on PATH."
            ),
            capabilities=list(self.capabilities),
        )

    async def generate(self, request: SceneGenerationRequest) -> GeneratedAsset:
        output = Path(request.output_dir) / f"motion_{request.scene_id}.mp4"
        clip = render_motion_graphic(
            request.scene,
            output,
            style=request.style,
            width=request.width or self.width,
            height=request.height or self.height,
            fps=request.fps or self.fps,
            duration=request.duration,
        )
        return GeneratedAsset(
            provider=self.name,
            path=str(clip),
            media_type="video",
            generated=True,
            fallback=False,
            ai_generated=False,
            metadata={
                "engine": "pillow+ffmpeg",
                "model_version": self.model_version,
                "visual_type": request.visual_type,
            },
        )
