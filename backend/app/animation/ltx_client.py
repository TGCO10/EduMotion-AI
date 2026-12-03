"""Async client for the self-hosted LTX-Video Colab worker.

The diffusion model only draws the moving illustration. All readable teaching
text lives in ``slide_overlay_text`` and is rendered deterministically by
Pillow/FFmpeg in :mod:`app.animation.ltx_composer`.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import httpx

logger = logging.getLogger(__name__)

# Consistent visual language for every generated clip.
LTX_STYLE_PROMPT = (
    "2D hand-drawn doodle animation on a clean whiteboard, friendly educational "
    "explainer, bold ink outlines, flat pastel colours, simple shapes, playful "
    "arrows and icons, smooth subtle camera motion, no text, no letters, no "
    "numbers, no formulas, no labels, no captions"
)

# The worker also applies this; sending it explicitly keeps local/remote runs
# consistent and satisfies the project-wide negative-prompt requirement.
LTX_NEGATIVE_PROMPT = (
    "photorealistic, 3d render, blurry, garbled text, watermark, distorted, "
    "letters, words, numbers, captions, subtitles, equations, logos, UI, "
    "low quality, jpeg artifacts, extra limbs, deformed hands, duplicate subject"
)


def wrap_visual_prompt(prompt: str, extra_style: str = "") -> str:
    """Wrap a scene visual description in the shared doodle/whiteboard style."""
    core = " ".join(str(prompt or "").split()).strip()
    style = LTX_STYLE_PROMPT
    if extra_style.strip():
        style = f"{extra_style.strip()}, {style}"
    if core:
        return f"{core}. Style: {style}"
    return f"Animated educational doodle of the current idea. Style: {style}"


_FORMULA_HINT = re.compile(r"[=^\\]|\b\d+\s*[+\-*/]\s*\d+")


def _text_free(value: Any) -> str:
    """Drop equation-like sentences so old storyboards cannot leak formulas."""
    text = " ".join(str(value or "").split())
    if not text:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(sentence for sentence in sentences if not _FORMULA_HINT.search(sentence))


def scene_visual_prompt(scene: Dict[str, Any]) -> str:
    """Return the text-free visual prompt for a storyboard scene."""
    prompt = str(scene.get("visual_prompt") or "").strip()
    if prompt:
        return prompt
    parts = [
        _text_free(scene.get("title")),
        _text_free(scene.get("motion_intent")),
        _text_free(scene.get("explanation")),
    ]
    fallback = ". ".join(part for part in parts if part)
    return fallback or "A friendly teacher gestures beside a simple doodle diagram."


def scene_slide_text(scene: Dict[str, Any]) -> str:
    """Return the crisp text that should be drawn over the generated visual."""
    text = str(scene.get("slide_overlay_text") or "").strip()
    if text:
        return text
    lines = [
        str(scene.get("title") or "").strip(),
        str(scene.get("explanation") or scene.get("educational_emphasis") or "").strip(),
    ]
    return "\n".join(line for line in lines if line)[:500]


def scene_seed(scene: Dict[str, Any], index: int, base_seed: Optional[int] = None) -> int:
    """Stable per-scene seed so a re-render is reproducible."""
    if base_seed is not None:
        return int(base_seed + index) % (2**31 - 1)
    key = f"{scene.get('scene_id', index)}:{index}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    return int(digest, 16) % (2**31 - 1)


def _safe_name(value: Any, fallback: str) -> str:
    name = re.sub(r"[^a-zA-Z0-9_-]", "_", str(value or "")).strip("_")
    return name[:60] or fallback


_FATAL_TOKENS = (
    "connect", "timeout", "timed out", "refused", "getaddrinfo", "nodename",
    "network", "unreachable", "502", "503", "504",
)


def _is_worker_failure(exc: Exception) -> bool:
    """Treat a dead tunnel/timeout as fatal so remaining scenes skip quickly."""
    text = str(exc).lower()
    return any(token in text for token in _FATAL_TOKENS)


class LTXVideoClient:
    """Small retrying HTTP client for ``POST /generate`` on the Colab worker."""

    def __init__(
        self,
        base_url: str,
        *,
        api_token: str = "",
        timeout: float = 900.0,
        retries: int = 2,
        width: int = 704,
        height: int = 480,
        num_frames: int = 121,
        steps: int = 28,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_token = api_token.strip()
        self.timeout = max(30.0, float(timeout))
        self.retries = max(0, int(retries))
        self.width = int(width)
        self.height = int(height)
        self.num_frames = int(num_frames)
        self.steps = int(steps)

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "video/mp4, application/octet-stream",
            # Avoid ngrok's free-tier browser interstitial on programmatic calls.
            "ngrok-skip-browser-warning": "true",
        }
        if self.api_token:
            headers["X-API-Key"] = self.api_token
        return headers

    async def health(self) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(f"{self.base_url}/health", headers=self._headers())
            response.raise_for_status()
            return response.json()

    async def generate_clip(
        self,
        prompt: str,
        output_path: str | Path,
        *,
        negative_prompt: str = LTX_NEGATIVE_PROMPT,
        seed: Optional[int] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        num_frames: Optional[int] = None,
        steps: Optional[int] = None,
    ) -> Path:
        """Generate one silent MP4, retrying transient tunnel/GPU failures."""
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "width": int(width or self.width),
            "height": int(height or self.height),
            "num_frames": int(num_frames or self.num_frames),
            "num_inference_steps": int(steps or self.steps),
        }
        if seed is not None:
            payload["seed"] = int(seed)

        last_error: Optional[Exception] = None
        timeout = httpx.Timeout(self.timeout, connect=min(30.0, self.timeout))
        async with httpx.AsyncClient(timeout=timeout) as client:
            for attempt in range(self.retries + 1):
                try:
                    response = await client.post(
                        f"{self.base_url}/generate",
                        json=payload,
                        headers=self._headers(),
                    )
                    response.raise_for_status()
                    content = response.content
                    if len(content) < 1024:
                        raise RuntimeError(
                            f"LTX worker returned an empty clip ({len(content)} bytes)."
                        )
                    if b"ftyp" not in content[:64]:
                        raise RuntimeError(
                            "LTX worker response is not an MP4 file "
                            f"(content-type={response.headers.get('content-type', 'unknown')})."
                        )
                    destination.write_bytes(content)
                    return destination
                except Exception as exc:  # noqa: BLE001 - retry every transport/server error
                    last_error = exc
                    if attempt >= self.retries:
                        break
                    delay = min(2 ** attempt, 10)
                    logger.warning(
                        "[ltx] generation attempt %s/%s failed: %s; retrying in %ss",
                        attempt + 1, self.retries + 1, exc, delay,
                    )
                    await asyncio.sleep(delay)

        raise RuntimeError(
            f"LTX generation failed after {self.retries + 1} attempt(s): {last_error}"
        )


async def generate_scene_clips(
    scenes: Iterable[Dict[str, Any]],
    output_dir: str | Path,
    client: LTXVideoClient,
    *,
    extra_style: str = "",
    base_seed: Optional[int] = None,
    num_frames: Optional[int] = None,
    steps: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Generate one silent clip per scene, keeping failures as fallback records."""
    scene_list = [scene for scene in scenes if isinstance(scene, dict)]
    destination_dir = Path(output_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    results: List[Dict[str, Any]] = []
    fatal_error = ""

    for index, scene in enumerate(scene_list):
        scene_id = str(scene.get("scene_id") or f"scene_{index + 1}")
        if fatal_error:
            results.append({
                "scene_id": scene_id,
                "index": index,
                "path": "",
                "source": "fallback",
                "error": f"skipped after worker failure: {fatal_error}",
            })
            continue
        destination = destination_dir / f"ltx_{index:02d}_{_safe_name(scene_id, 'scene')}.mp4"
        prompt = wrap_visual_prompt(scene_visual_prompt(scene), extra_style)
        try:
            await client.generate_clip(
                prompt,
                destination,
                negative_prompt=LTX_NEGATIVE_PROMPT,
                seed=scene_seed(scene, index, base_seed),
                num_frames=num_frames,
                steps=steps,
            )
            logger.info("[ltx] scene %s generated → %s", scene_id, destination)
            results.append({
                "scene_id": scene_id,
                "index": index,
                "path": str(destination),
                "source": "ltx",
                "error": "",
            })
        except Exception as exc:  # noqa: BLE001 - fallback is mandatory
            logger.warning("[ltx] scene %s failed, using static slide: %s", scene_id, exc)
            if _is_worker_failure(exc):
                fatal_error = str(exc)
            results.append({
                "scene_id": scene_id,
                "index": index,
                "path": "",
                "source": "fallback",
                "error": str(exc),
            })

    return results


def generate_scene_clips_sync(
    scenes: Iterable[Dict[str, Any]],
    output_dir: str | Path,
    client: LTXVideoClient,
    **kwargs: Any,
) -> List[Dict[str, Any]]:
    """Run the async client from Celery's synchronous worker process."""
    return asyncio.run(generate_scene_clips(scenes, output_dir, client, **kwargs))
