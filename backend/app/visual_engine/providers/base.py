"""Provider contract and asset validation helpers."""
from __future__ import annotations

import asyncio
import shutil
from abc import ABC, abstractmethod
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from ...audio import probe_video
from ..types import GeneratedAsset, ProviderHealth, SceneGenerationRequest


class ProviderError(RuntimeError):
    """Structured provider failure with an explicit retry policy."""

    def __init__(self, message: str, *, retryable: bool = False, code: str = "provider_error"):
        super().__init__(message)
        self.retryable = bool(retryable)
        self.code = code


def validate_image_asset(path: str | Path, *, min_width: int = 64, min_height: int = 64) -> Path:
    target = Path(path)
    if not target.exists() or target.stat().st_size == 0:
        raise ProviderError("Image provider returned an empty file.", code="invalid_image")
    try:
        with Image.open(target) as image:
            image.verify()
        with Image.open(target) as image:
            width, height = image.size
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ProviderError(f"Image provider returned an invalid image: {exc}", code="invalid_image") from exc
    if width < min_width or height < min_height:
        raise ProviderError(
            f"Image is too small ({width}x{height}); expected at least {min_width}x{min_height}.",
            code="invalid_image",
        )
    return target


def validate_video_asset(path: str | Path, *, min_duration: float = 0.1) -> Path:
    target = Path(path)
    if not target.exists() or target.stat().st_size < 1024:
        raise ProviderError("Video provider returned an empty or truncated clip.", code="invalid_video")
    try:
        meta = probe_video(str(target))
    except Exception as exc:  # noqa: BLE001 - provider boundary
        raise ProviderError(f"Video validation failed: {exc}", code="invalid_video") from exc
    if float(meta.get("duration") or 0) < min_duration:
        raise ProviderError("Video clip is shorter than the minimum duration.", code="invalid_video")
    return target


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


class VisualProvider(ABC):
    """Everything the compositor needs to know about one engine."""

    name: str = "provider"
    model_version: str = "1"
    capabilities: tuple[str, ...] = ()

    def supports(self, visual_type: str) -> bool:
        return str(visual_type or "") in self.capabilities

    @abstractmethod
    async def health_check(self) -> ProviderHealth:
        raise NotImplementedError

    @abstractmethod
    async def generate(self, request: SceneGenerationRequest) -> GeneratedAsset:
        raise NotImplementedError

    def health_sync(self) -> ProviderHealth:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.health_check())
        # Called from an async context: run in a fresh loop is not possible, so
        # report configured state without performing network I/O.
        return ProviderHealth(
            name=self.name,
            ready=False,
            configured=bool(getattr(self, "configured", False)),
            detail="health check deferred (already inside an event loop)",
            capabilities=list(self.capabilities),
        )
