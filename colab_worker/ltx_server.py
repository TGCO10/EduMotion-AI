"""Self-hosted LTX-Video worker for Google Colab (T4-friendly).

Run on a Colab GPU runtime:
    pip install -r requirements.txt
    python ltx_server.py

Then expose port 8000 with pyngrok (``USE_NGROK=true``) or cloudflared and set
``LTX_VIDEO_API_URL`` in the EduMotion AI ``.env`` to the public URL.

The service accepts a prompt, returns a silent MP4, and deletes the temporary
file after the response. It deliberately does not draw text: EduMotion AI burns
crisp ``slide_overlay_text`` over the clip locally with Pillow/FFmpeg.
"""
from __future__ import annotations

import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

MODEL_ID = os.getenv("LTX_MODEL_ID", "Lightricks/LTX-Video")
DEFAULT_FPS = int(os.getenv("LTX_OUTPUT_FPS", "24"))
DEFAULT_NEGATIVE_PROMPT = (
    "photorealistic, 3d render, blurry, garbled text, watermark, distorted, "
    "letters, words, numbers, captions, subtitles, equations, logos, UI, "
    "low quality, jpeg artifacts, extra limbs, deformed hands, duplicate subject"
)

app = FastAPI(
    title="EduMotion LTX-Video Worker",
    version="1.0.0",
    description="Silent LTX-Video clip generation for EduMotion AI.",
)

_pipeline = None
_pipeline_lock = threading.Lock()
_generation_lock = threading.Lock()
_model_state: Dict[str, Any] = {
    "status": "not_loaded",
    "device": "unknown",
    "dtype": "unknown",
    "gpu": "",
    "error": "",
}


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=4000)
    negative_prompt: str = Field(DEFAULT_NEGATIVE_PROMPT, max_length=4000)
    num_frames: int = Field(121, ge=17, le=257)
    width: int = Field(704, ge=256, le=1024)
    height: int = Field(480, ge=256, le=1024)
    num_inference_steps: int = Field(28, ge=10, le=50)
    seed: Optional[int] = Field(None, ge=0, le=2**31 - 1)


def _verify_token(x_api_key: str = Header(default="")) -> None:
    required = os.getenv("LTX_API_TOKEN", "").strip()
    if required and x_api_key != required:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key.")


def _clamp_dimension(value: int, default: int) -> int:
    value = int(value or default)
    value = max(256, min(1024, value))
    return max(256, (value // 32) * 32)


def _clamp_frames(value: int) -> int:
    # LTX temporal compression works best with 8k+1 frames.
    value = max(33, min(257, int(value or 121)))
    return max(33, min(257, ((value - 1) // 8) * 8 + 1))


def _clamp_steps(value: int) -> int:
    return max(10, min(50, int(value or 28)))


def _load_pipeline():
    """Load LTXPipeline once, using the safest settings for a free T4."""
    global _pipeline
    if _pipeline is not None:
        return _pipeline

    with _pipeline_lock:
        if _pipeline is not None:
            return _pipeline

        import torch
        from diffusers import LTXPipeline

        device = "cuda" if torch.cuda.is_available() else "cpu"
        if device == "cuda" and torch.cuda.is_bf16_supported():
            dtype = torch.bfloat16
        elif device == "cuda":
            dtype = torch.float16
        else:
            dtype = torch.float32

        print(f"[ltx] loading {MODEL_ID} on {device} with {dtype}…")
        pipe = LTXPipeline.from_pretrained(MODEL_ID, torch_dtype=dtype)

        if device == "cuda":
            try:
                # Keeps the UNet/VAE on CPU between calls; essential on a 16 GB T4.
                pipe.enable_model_cpu_offload()
            except Exception as exc:  # pragma: no cover - depends on accelerate
                print(f"[ltx] CPU offload unavailable ({exc}); moving whole pipeline to CUDA")
                pipe.to("cuda")
        else:
            pipe.to("cpu")

        vae = getattr(pipe, "vae", None)
        if vae is not None:
            for method_name in ("enable_tiling", "enable_slicing"):
                method = getattr(vae, method_name, None)
                if callable(method):
                    try:
                        method()
                    except Exception as exc:  # pragma: no cover - defensive
                        print(f"[ltx] VAE {method_name} unavailable: {exc}")

        try:
            pipe.set_progress_bar_config(disable=True)
        except Exception:
            pass

        _pipeline = pipe
        _model_state.update({
            "status": "ready",
            "device": device,
            "dtype": str(dtype).replace("torch.", ""),
            "gpu": torch.cuda.get_device_name(0) if device == "cuda" else "",
            "error": "",
        })
        print(f"[ltx] model ready on {_model_state['gpu'] or device}")
        return pipe


def _safe_unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:  # pragma: no cover - cleanup best effort
        print(f"[ltx] could not delete temporary file {path}: {exc}")


def _export_video(frames, destination: Path) -> None:
    try:
        from diffusers.utils import export_to_video

        export_to_video(frames, str(destination), fps=DEFAULT_FPS)
        return
    except Exception as exc:  # pragma: no cover - imageio fallback
        print(f"[ltx] diffusers export unavailable ({exc}); trying imageio")

    import imageio.v2 as imageio
    import numpy as np

    imageio.mimsave(
        str(destination),
        [np.asarray(frame) for frame in frames],
        fps=DEFAULT_FPS,
        codec="libx264",
        quality=8,
    )


def _generate_clip(request: GenerateRequest) -> Path:
    import torch

    pipe = _load_pipeline()
    width = _clamp_dimension(request.width, 704)
    height = _clamp_dimension(request.height, 480)
    frames_count = _clamp_frames(request.num_frames)
    steps = _clamp_steps(request.num_inference_steps)
    seed = int(request.seed) if request.seed is not None else int(time.time() * 1000) % (2**31 - 1)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    generator = torch.Generator(device=device).manual_seed(seed)

    print(
        f"[ltx] generating {width}x{height} × {frames_count} frames, "
        f"{steps} steps, seed={seed}"
    )
    with _generation_lock:
        result = pipe(
            prompt=request.prompt,
            negative_prompt=request.negative_prompt,
            width=width,
            height=height,
            num_frames=frames_count,
            num_inference_steps=steps,
            generator=generator,
            output_type="pil",
        )

    frames = getattr(result, "frames", result)
    if isinstance(frames, (list, tuple)) and frames and isinstance(frames[0], (list, tuple)):
        frames = frames[0]
    if not frames:
        raise RuntimeError("LTX pipeline returned no frames.")

    handle = tempfile.NamedTemporaryFile(
        prefix="edumotion_ltx_", suffix=".mp4", delete=False
    )
    handle.close()
    destination = Path(handle.name)
    try:
        _export_video(frames, destination)
        if not destination.exists() or destination.stat().st_size < 1024:
            raise RuntimeError("Exported LTX video is empty.")
        return destination
    except Exception:
        _safe_unlink(destination)
        raise
    finally:
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


@app.get("/health")
def health() -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "status": "ok",
        "service": "edumotion-ltx",
        "model": MODEL_ID,
        "model_loaded": _pipeline is not None,
        "model_status": _model_state.get("status", "not_loaded"),
        "device": _model_state.get("device", "unknown"),
        "dtype": _model_state.get("dtype", "unknown"),
        "gpu": _model_state.get("gpu", ""),
        "error": _model_state.get("error", ""),
        "fps": DEFAULT_FPS,
    }
    try:
        import torch

        if torch.cuda.is_available():
            info["vram_total_gb"] = round(
                torch.cuda.get_device_properties(0).total_memory / (1024**3), 2
            )
            info["vram_free_gb"] = round(
                torch.cuda.mem_get_info()[0] / (1024**3), 2
            )
    except Exception:
        pass
    return info


@app.post("/generate")
def generate(
    request: GenerateRequest,
    _: None = Depends(_verify_token),
) -> FileResponse:
    """Generate one silent MP4 and delete it after the response is sent."""
    try:
        clip = _generate_clip(request)
    except Exception as exc:  # noqa: BLE001 - surface a useful HTTP error
        print(f"[ltx] generation failed: {exc}")
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return FileResponse(
        str(clip),
        media_type="video/mp4",
        filename="ltx_scene.mp4",
        background=BackgroundTask(_safe_unlink, clip),
    )


@app.post("/warmup")
def warmup(_: None = Depends(_verify_token)) -> Dict[str, Any]:
    """Load the model ahead of the first real request."""
    try:
        _load_pipeline()
        return {"status": "ready", **_model_state}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.on_event("startup")
def maybe_preload() -> None:
    if os.getenv("LTX_PRELOAD", "false").lower() == "true":
        try:
            _load_pipeline()
        except Exception as exc:  # pragma: no cover - startup diagnostics
            _model_state.update({"status": "error", "error": str(exc)})
            print(f"[ltx] preload failed: {exc}")


def _start_ngrok(port: int) -> None:
    from pyngrok import ngrok

    token = os.getenv("NGROK_AUTHTOKEN", "").strip()
    if token:
        ngrok.set_auth_token(token)
    public_url = ngrok.connect(port, "http")
    print("\n" + "=" * 72)
    print(f"LTX public URL: {public_url}")
    print("Set this in .env:")
    print(f"LTX_VIDEO_API_URL={public_url}")
    print("=" * 72 + "\n")


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    if os.getenv("USE_NGROK", "false").lower() == "true":
        _start_ngrok(port)
    else:
        print(
            "No tunnel started. Use cloudflared:\n"
            f"  cloudflared tunnel --url http://localhost:{port}\n"
            "or set USE_NGROK=true and NGROK_AUTHTOKEN to start pyngrok."
        )
    uvicorn.run(app, host="0.0.0.0", port=port)
