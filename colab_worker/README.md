# EduMotion AI — LTX-Video Colab Worker

This worker turns storyboard `visual_prompt` text into short **silent** MP4 clips
with [LTX-Video](https://huggingface.co/Lightricks/LTX-Video). EduMotion AI then
trims/loops each clip to the exact scene duration, draws crisp
`slide_overlay_text` with Pillow, concatenates the scenes, and muxes the original
lecture audio as the only final soundtrack.

The worker never draws reading text. Text, numbers, formulas and citations are
rendered locally, so they stay sharp.

---

## 1. Start a Colab GPU runtime

1. Open <https://colab.research.google.com> and create a new notebook.
2. **Runtime → Change runtime type → T4 GPU**.
3. Clone the repo (or upload this folder):

```bash
!git clone <YOUR_REPO_URL> edumotion
%cd edumotion
```

If you only uploaded `ltx_server.py`, put it in the Colab working directory and
skip the clone.

## 2. Install dependencies

```bash
!pip install -q -r colab_worker/requirements.txt
```

Colab already has PyTorch and CUDA. If the runtime asks you to restart after
installation, do so and re-run the remaining cells.

## 3. Start the server

### Option A — pyngrok (simplest)

Create a free token at <https://dashboard.ngrok.com/get-started/your-authtoken>,
then run:

```bash
import os
os.environ["NGROK_AUTHTOKEN"] = "YOUR_NGROK_TOKEN"
os.environ["LTX_API_TOKEN"] = "choose-a-shared-secret"   # optional but recommended
os.environ["USE_NGROK"] = "true"
!python colab_worker/ltx_server.py
```

The cell prints a public URL such as:

```text
LTX public URL: https://ab12-34-56-78.ngrok-free.app
```

### Option B — cloudflared

Run the server without a tunnel:

```bash
!python colab_worker/ltx_server.py
```

In a second Colab shell/cell, start cloudflared:

```bash
!wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -O cloudflared
!chmod +x cloudflared
!./cloudflared tunnel --url http://localhost:8000
```

Copy the `https://*.trycloudflare.com` URL it prints.

> Free tunnels change every time Colab restarts. Update `LTX_VIDEO_API_URL` after
> each restart. Keep the Colab tab open while a render runs.

## 4. Connect EduMotion AI

In the backend `.env`:

```dotenv
LTX_VIDEO_API_URL=https://your-tunnel-url
LTX_VIDEO_API_TOKEN=choose-a-shared-secret
USE_MOCK_VIDEO=false
```

Restart the backend and Celery worker (or rebuild Docker). The next full
processing run or **Save & Re-Render** uses LTX clips.

### Local testing without a GPU

Set this in `.env`:

```dotenv
LTX_VIDEO_API_URL=
USE_MOCK_VIDEO=true
```

The pipeline renders deterministic PPT-style slides at 1280×720 and still muxes
the original audio. This is the recommended smoke test before wiring Colab.

## 5. Verify the worker

```bash
curl https://your-tunnel-url/health
```

Expected shape:

```json
{
  "status": "ok",
  "service": "edumotion-ltx",
  "model": "Lightricks/LTX-Video",
  "model_loaded": false,
  "model_status": "not_loaded",
  "device": "cuda",
  "gpu": "Tesla T4"
}
```

The first `/generate` call downloads and loads the model, which can take several
minutes. Call the warm-up endpoint once to avoid paying that cost mid-render:

```bash
curl -X POST https://your-tunnel-url/warmup \
  -H "X-API-Key: choose-a-shared-secret"
```

Test one clip:

```bash
curl -X POST https://your-tunnel-url/generate \
  -H "Content-Type: application/json" \
  -H "X-API-Key: choose-a-shared-secret" \
  -d '{
    "prompt": "A friendly teacher points at a glowing leaf while sunlight particles flow into a simple plant, whiteboard doodle, gentle push-in",
    "num_frames": 121,
    "width": 704,
    "height": 480,
    "num_inference_steps": 28,
    "seed": 42
  }' \
  --output test.mp4
```

## 6. T4 tuning

| Setting | Default | Notes |
|---|---|---|
| `LTX_VIDEO_WIDTH` | `704` | Must be a multiple of 32. |
| `LTX_VIDEO_HEIGHT` | `480` | Must be a multiple of 32. |
| `LTX_VIDEO_NUM_FRAMES` | `121` | `8k+1`; 97–121 ≈ 4–5 s at 24 fps. |
| `LTX_VIDEO_STEPS` | `28` | 25–30 is a good quality/speed balance. |
| `LTX_VIDEO_TIMEOUT` | `900` | Per HTTP request, including model load. |
| `LTX_VIDEO_RETRIES` | `2` | Retries transient tunnel/server errors. |

If you hit CUDA OOM:

1. Lower `LTX_VIDEO_NUM_FRAMES` to `97` or `65`.
2. Lower `LTX_VIDEO_WIDTH`/`HEIGHT` to `512`/`384`.
3. Keep `LTX_VIDEO_STEPS` at 25.
4. Make sure only one generation runs at a time (the server already serialises
   requests with a lock).

## 7. What the worker does under the hood

- `LTXPipeline.from_pretrained("Lightricks/LTX-Video")`
- `torch.float16` on T4 (or `bfloat16` on newer GPUs)
- `enable_model_cpu_offload()` + VAE tiling/slicing to fit 16 GB VRAM
- `num_frames` clamped to `8k+1`, dimensions clamped to multiples of 32
- silent `.mp4` export at 24 fps
- temporary file deleted with a response background task
- health endpoint reports GPU, dtype, VRAM and model state

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `401` from `/generate` | Set the same `LTX_API_TOKEN` in `.env` and `X-API-Key` in the worker. |
| Tunnel URL is dead | Colab restarted or ngrok session expired; start a new tunnel and update `.env`. |
| First request is very slow | Run `/warmup`; the model download/load happens once per runtime. |
| OOM | Lower frames first, then resolution, then steps. |
| `diffusers` import error | `pip install -U "diffusers>=0.32" transformers accelerate`. |
| Colab disconnects during a render | Renders are per scene; the backend falls back to static slides for failed scenes, so the final MP4 still completes. |
