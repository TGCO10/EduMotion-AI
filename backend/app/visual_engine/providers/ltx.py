"""LTX-Video provider (experimental; needs a compatible GPU worker)."""
from __future__ import annotations

import asyncio
from pathlib import Path

from ...animation.ltx_client import LTXVideoClient, wrap_visual_prompt
from ..types import GeneratedAsset, ProviderHealth, SceneGenerationRequest, VIDEO_TYPES
from .base import ProviderError, VisualProvider, validate_video_asset

# A T4 should process one diffusion request at a time.
_GPU_LOCK = asyncio.Semaphore(1)


class LTXVideoProvider(VisualProvider):
    name = "ltx"
    model_version = "ltx-video-0.9"
    capabilities = tuple(sorted(VIDEO_TYPES))

    def __init__(
        self,
        api_url: str,
        *,
        api_token: str = "",
        timeout: float = 900.0,
        retries: int = 2,
        width: int = 704,
        height: int = 480,
        num_frames: int = 121,
        steps: int = 28,
    ):
        self.api_url = str(api_url or "").strip().rstrip("/")
        self.api_token = str(api_token or "")
        self.timeout = float(timeout)
        self.retries = int(retries)
        self.width = int(width)
        self.height = int(height)
        self.num_frames = int(num_frames)
        self.steps = int(steps)
        self.configured = bool(self.api_url)
        self._client = LTXVideoClient(
            self.api_url,
            api_token=self.api_token,
            timeout=self.timeout,
            retries=self.retries,
            width=self.width,
            height=self.height,
            num_frames=self.num_frames,
            steps=self.steps,
        ) if self.configured else None

    async def health_check(self) -> ProviderHealth:
        if not self.configured:
            return ProviderHealth(
                name=self.name, ready=False, configured=False,
                detail="LTX_VIDEO_API_URL is not configured.",
                capabilities=list(self.capabilities),
            )
        assert self._client is not None
        try:
            payload = await self._client.health()
            return ProviderHealth(
                name=self.name, ready=True, configured=True,
                detail=f"Worker ready: {str(payload)[:160]}",
                capabilities=list(self.capabilities),
            )
        except Exception as exc:  # noqa: BLE001 - health must never raise
            return ProviderHealth(
                name=self.name, ready=False, configured=True,
                detail=f"Worker unreachable: {exc}"[:240],
                capabilities=list(self.capabilities),
            )

    def _frames_for(self, duration: float) -> int:
        # LTX wants 8k+1 frames; keep clips short and cheap.
        requested = int(round(max(1.0, min(float(duration), 6.0)) * 24))
        frames = max(9, min(self.num_frames, (requested // 8) * 8 + 1))
        return int(frames)

    async def generate(self, request: SceneGenerationRequest) -> GeneratedAsset:
        if not self.configured or self._client is None:
            raise ProviderError("LTX worker is not configured.", retryable=False, code="not_configured")
        if request.visual_type not in VIDEO_TYPES:
            raise ProviderError(
                f"LTX only produces cinematic video, not {request.visual_type}.",
                retryable=False, code="unsupported_type",
            )
        prompt = wrap_visual_prompt(request.prompt)
        output = Path(request.output_dir) / f"ltx_{request.scene_id}.mp4"
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            async with _GPU_LOCK:
                await self._client.generate_clip(
                    prompt,
                    output,
                    negative_prompt=request.negative_prompt,
                    seed=request.seed,
                    num_frames=self._frames_for(request.duration),
                    steps=self.steps,
                )
            validate_video_asset(output)
        except Exception as exc:  # noqa: BLE001 - wrap for the registry
            retryable = any(
                token in str(exc).lower()
                for token in ("timeout", "timed out", "connect", "503", "502", "504", "empty clip")
            )
            raise ProviderError(f"LTX generation failed: {exc}", retryable=retryable, code="generation_failed") from exc
        return GeneratedAsset(
            provider=self.name,
            path=str(output),
            media_type="video",
            generated=True,
            fallback=False,
            ai_generated=True,
            metadata={
                "model_version": self.model_version,
                "seed": request.seed,
                "width": self.width,
                "height": self.height,
                "num_frames": self._frames_for(request.duration),
            },
        )
