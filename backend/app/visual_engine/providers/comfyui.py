"""Optional ComfyUI-compatible image-generation provider.

The provider speaks ComfyUI's HTTP API: submit a versioned workflow, poll the
history endpoint, then download and validate the rendered image.  No model
weights are bundled; the workflow file and model licences are the operator's
responsibility.  When unconfigured the rest of the pipeline simply uses motion
graphics.
"""
from __future__ import annotations

import asyncio
import copy
import json
import uuid
from pathlib import Path

import httpx

from ..types import GeneratedAsset, IMAGE_TYPES, ProviderHealth, SceneGenerationRequest
from .base import ProviderError, VisualProvider, validate_image_asset


def _replace(value, prompt: str, negative: str, width: int, height: int, seed: int):
    if isinstance(value, dict):
        return {key: _replace(item, prompt, negative, width, height, seed) for key, item in value.items()}
    if isinstance(value, list):
        return [_replace(item, prompt, negative, width, height, seed) for item in value]
    if isinstance(value, str):
        return (
            value.replace("__PROMPT__", prompt)
            .replace("__NEGATIVE__", negative)
            .replace("__WIDTH__", str(int(width)))
            .replace("__HEIGHT__", str(int(height)))
            .replace("__SEED__", str(int(seed)))
        )
    return value


class ComfyUIProvider(VisualProvider):
    name = "comfyui"
    model_version = "comfyui-workflow-1"
    capabilities = tuple(sorted(IMAGE_TYPES))

    def __init__(
        self,
        api_url: str,
        *,
        api_token: str = "",
        workflow_path: str = "",
        timeout: float = 240.0,
        transport: httpx.AsyncBaseTransport | None = None,
        workflow: dict | None = None,
        poll_interval: float = 1.0,
    ):
        self.api_url = str(api_url or "").strip().rstrip("/")
        self.api_token = str(api_token or "").strip()
        self.workflow_path = str(workflow_path or "").strip()
        self.timeout = max(5.0, float(timeout))
        self.transport = transport
        self._workflow = workflow
        self.poll_interval = max(0.0, float(poll_interval))
        self.configured = bool(self.api_url) and (
            self._workflow is not None or bool(self.workflow_path)
        )

    def _headers(self) -> dict:
        headers = {"Accept": "application/json"}
        if self.api_token:
            headers["Authorization"] = f"Bearer {self.api_token}"
        return headers

    def _client(self) -> httpx.AsyncClient:
        kwargs = {}
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.AsyncClient(
            base_url=self.api_url,
            timeout=self.timeout,
            headers=self._headers(),
            **kwargs,
        )

    def _load_workflow(self) -> dict:
        if isinstance(self._workflow, dict):
            return self._workflow
        path = Path(self.workflow_path)
        if not path.exists():
            raise ProviderError(
                f"ComfyUI workflow file not found: {self.workflow_path}",
                code="workflow_missing",
            )
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ProviderError(f"Invalid ComfyUI workflow: {exc}", code="workflow_invalid") from exc
        # Accept either a bare API workflow or {"prompt": {...}}.
        return data.get("prompt", data) if isinstance(data, dict) else data

    async def health_check(self) -> ProviderHealth:
        if not self.api_url:
            return ProviderHealth(
                name=self.name, ready=False, configured=False,
                detail="COMFYUI_API_URL is not configured.",
                capabilities=list(self.capabilities),
            )
        if not self.configured:
            return ProviderHealth(
                name=self.name, ready=False, configured=True,
                detail="Set COMFYUI_WORKFLOW_PATH (and review the model licences).",
                capabilities=list(self.capabilities),
            )
        try:
            async with self._client() as client:
                response = await client.get("/system_stats")
                response.raise_for_status()
            return ProviderHealth(
                name=self.name, ready=True, configured=True,
                detail="ComfyUI API reachable.",
                capabilities=list(self.capabilities),
            )
        except Exception as exc:  # noqa: BLE001 - health must never raise
            return ProviderHealth(
                name=self.name, ready=False, configured=True,
                detail=f"ComfyUI unreachable: {exc}"[:240],
                capabilities=list(self.capabilities),
            )

    @staticmethod
    def _first_image(history: dict) -> dict | None:
        outputs = history.get("outputs") if isinstance(history, dict) else None
        if not isinstance(outputs, dict):
            return None
        for node in outputs.values():
            if not isinstance(node, dict):
                continue
            images = node.get("images")
            if isinstance(images, list) and images:
                image = images[0]
                if isinstance(image, dict) and image.get("filename"):
                    return image
        return None

    async def generate(self, request: SceneGenerationRequest) -> GeneratedAsset:
        if not self.configured:
            raise ProviderError("ComfyUI is not configured.", retryable=False, code="not_configured")
        if request.visual_type not in IMAGE_TYPES:
            raise ProviderError(
                f"ComfyUI only produces still images, not {request.visual_type}.",
                retryable=False, code="unsupported_type",
            )
        workflow = _replace(
            copy.deepcopy(self._load_workflow()),
            request.prompt,
            request.negative_prompt,
            request.width,
            request.height,
            request.seed,
        )
        try:
            async with self._client() as client:
                response = await client.post(
                    "/prompt",
                    json={"prompt": workflow, "client_id": uuid.uuid4().hex},
                )
                response.raise_for_status()
                prompt_id = str(response.json().get("prompt_id") or "")
                if not prompt_id:
                    raise ProviderError("ComfyUI did not return a prompt_id.", code="invalid_response")
                history: dict = {}
                attempts = max(1, int(self.timeout / max(self.poll_interval, 0.25)))
                for _ in range(attempts):
                    hist = await client.get(f"/history/{prompt_id}")
                    if hist.status_code == 200:
                        payload = hist.json() or {}
                        candidate = payload.get(prompt_id) if isinstance(payload, dict) else None
                        if isinstance(candidate, dict) and candidate.get("outputs"):
                            history = candidate
                            break
                    if self.poll_interval:
                        await asyncio.sleep(self.poll_interval)
                if not history:
                    raise ProviderError("ComfyUI generation timed out.", retryable=True, code="timeout")
                image = self._first_image(history)
                if not image:
                    raise ProviderError("ComfyUI history contained no image output.", code="invalid_response")
                view = await client.get(
                    "/view",
                    params={
                        "filename": image.get("filename"),
                        "subfolder": image.get("subfolder", ""),
                        "type": image.get("type", "output"),
                    },
                )
                view.raise_for_status()
                suffix = Path(str(image.get("filename"))).suffix or ".png"
                output = Path(request.output_dir) / f"comfyui_{request.scene_id}{suffix}"
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(view.content)
                validate_image_asset(output)
        except ProviderError:
            raise
        except Exception as exc:  # noqa: BLE001 - wrap transport/format errors
            raise ProviderError(f"ComfyUI generation failed: {exc}", retryable=True, code="generation_failed") from exc
        return GeneratedAsset(
            provider=self.name,
            path=str(output),
            media_type="image",
            generated=True,
            fallback=False,
            ai_generated=True,
            metadata={
                "model_version": self.model_version,
                "seed": request.seed,
                "workflow": Path(self.workflow_path).name if self.workflow_path else "inline",
            },
        )
