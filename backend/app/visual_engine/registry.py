"""Provider registry and fallback ordering."""
from __future__ import annotations

import asyncio
from typing import Dict, Iterable, List, Optional

from ..config import settings
from ..types import (
    BROLL_TYPES,
    IMAGE_TYPES,
    MOTION_TYPES,
    ProviderHealth,
    VIDEO_TYPES,
)
from .base import VisualProvider

from .comfyui import ComfyUIProvider
from .ltx import LTXVideoProvider
from .motion import MotionGraphicsProvider


class ProviderRegistry:
    """Ordered providers plus capability-aware candidate selection."""

    def __init__(self, providers: Iterable[VisualProvider], order: Optional[List[str]] = None):
        self._providers: Dict[str, VisualProvider] = {provider.name: provider for provider in providers}
        self.order = [name for name in (order or list(self._providers)) if name in self._providers]

    @property
    def providers(self) -> List[VisualProvider]:
        return [self._providers[name] for name in self.order]

    def get(self, name: str) -> Optional[VisualProvider]:
        return self._providers.get(str(name or ""))

    def motion_provider(self) -> Optional[VisualProvider]:
        return self.get("motion_graphics")

    def candidates(self, visual_type: str) -> List[VisualProvider]:
        visual_type = str(visual_type or "")
        ordered = self.providers
        preferred: List[VisualProvider] = []
        if visual_type in VIDEO_TYPES:
            preferred = [p for p in ordered if visual_type in p.capabilities]
            preferred += [p for p in ordered if set(p.capabilities) & IMAGE_TYPES]
        elif visual_type in IMAGE_TYPES:
            preferred = [p for p in ordered if set(p.capabilities) & IMAGE_TYPES]
        elif visual_type in MOTION_TYPES or visual_type in BROLL_TYPES:
            preferred = [p for p in ordered if set(p.capabilities) & MOTION_TYPES]
        else:
            preferred = list(ordered)
        motion = self.motion_provider()
        if motion is not None and motion not in preferred:
            preferred.append(motion)
        # De-duplicate while preserving preference.
        seen = set()
        result = []
        for provider in preferred:
            if provider.name in seen:
                continue
            seen.add(provider.name)
            result.append(provider)
        return result

    async def health(self) -> List[ProviderHealth]:
        results = await asyncio.gather(
            *(provider.health_check() for provider in self.providers),
            return_exceptions=True,
        )
        reports: List[ProviderHealth] = []
        for provider, result in zip(self.providers, results):
            if isinstance(result, ProviderHealth):
                reports.append(result)
            else:
                reports.append(ProviderHealth(
                    name=provider.name, ready=False, configured=False,
                    detail=f"Health check failed: {result}"[:240],
                    capabilities=list(provider.capabilities),
                ))
        return reports

    def health_sync(self) -> List[ProviderHealth]:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.health())
        return [provider.health_sync() for provider in self.providers]


def build_registry(
    *,
    order: Optional[str] = None,
    comfy_transport=None,
    comfy_workflow: Optional[dict] = None,
) -> ProviderRegistry:
    """Create the configured registry; every provider is optional except motion."""
    providers: List[VisualProvider] = []
    providers.append(MotionGraphicsProvider(
        width=settings.VIDEO_WIDTH, height=settings.VIDEO_HEIGHT, fps=settings.VIDEO_FPS,
    ))
    providers.append(LTXVideoProvider(
        settings.LTX_VIDEO_API_URL,
        api_token=settings.LTX_VIDEO_API_TOKEN,
        timeout=settings.LTX_VIDEO_TIMEOUT,
        retries=settings.LTX_VIDEO_RETRIES,
        width=settings.LTX_VIDEO_WIDTH,
        height=settings.LTX_VIDEO_HEIGHT,
        num_frames=settings.LTX_VIDEO_NUM_FRAMES,
        steps=settings.LTX_VIDEO_STEPS,
    ))
    providers.append(ComfyUIProvider(
        settings.COMFYUI_API_URL,
        api_token=settings.COMFYUI_API_TOKEN,
        workflow_path=settings.COMFYUI_WORKFLOW_PATH,
        timeout=settings.COMFYUI_TIMEOUT,
        transport=comfy_transport,
        workflow=comfy_workflow,
    ))
    configured_order = order if order is not None else settings.VISUAL_PROVIDER_ORDER
    order_list = [item.strip() for item in str(configured_order).split(",") if item.strip()]
    if "motion_graphics" not in order_list:
        order_list.append("motion_graphics")
    return ProviderRegistry(providers, order=order_list)
