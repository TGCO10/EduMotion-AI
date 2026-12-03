# EduMotion AI

**Your Voice. Our Intelligence. Animated Learning.**

GLA University — Group G333

---

## Overview

EduMotion AI converts a teacher's lecture recording into a naturally edited explainer video. A presenter can be drawn procedurally or animated from an uploaded character image; the camera, parallax and on-screen explanations evolve across one continuous timeline instead of resetting every scene. The teacher's original audio is **always** the final soundtrack — never replaced by TTS or voice synthesis.

**Pipeline:** Upload audio → Transcribe + cite knowledge → AI editorial timeline with text-free visual prompts → LTX-Video clips on a Colab T4 (or local mock slides) → Crisp Pillow text overlays + exact-duration concat → MP4 with the original voice.

Two visual paths are supported:
- **LTX-Video (primary):** a self-hosted FastAPI worker in `colab_worker/` generates silent 4–5 s clips per storyboard beat. EduMotion AI trims/loops them to the beat, burns in the crisp `slide_overlay_text`, concatenates, and muxes the original lecture audio.
- **Legacy local renderer:** the continuous 2.5D presenter + animated board is still available when no LTX URL is configured and mock mode is off.

---

## Team

| Member | Role |
|---|---|
| Kartikey Varshney | Frontend Development |
| Krishna Sharma | Backend Development |
| Manas Gupta | AI Services |
| Tarang Gupta | Audio Processing, Database & Task Management |
| Vedansh Kumar | Animations & Rendering |

---

## Quick Start (Development)

### Prerequisites

- Python 3.10+
- Node.js 18+
- PostgreSQL 15+
- Redis 7+
- FFmpeg (in PATH)
- DejaVu fonts (installed in the Docker image) for video text rendering
- Optional: Rhubarb Lip Sync binary (for phoneme-accurate lip sync)

### 1. Clone & configure

```bash
git clone <repo>
cd "EduMotion AI G333"
cp .env.example .env
# Edit .env with your free GEMINI_API_KEY and DB credentials
```

### 2. Backend

```bash
cd backend
pip install -r requirements.txt
# Start PostgreSQL and Redis (or use Docker Compose for infra only)
docker compose up -d db redis
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### 3. Celery worker (separate terminal)

```bash
cd backend
celery -A app.tasks.celery_app.celery_app worker --loglevel=info
```

### 4. Frontend

```bash
cd frontend
npm install
npm run dev      # → http://localhost:5173
```

API documentation: http://localhost:8000/api/docs

### Gemini free tier (recommended, no card required)

1. Open https://aistudio.google.com/apikey and sign in with a Google account.
2. Click **Create API key** (choose the project if prompted). Copy the key.
3. Paste it into `.env` as `GEMINI_API_KEY=...` (keep `TRANSCRIPTION_PROVIDER=gemini`).
4. Keep `GEMINI_MODEL=gemini-3.5-flash-lite` — it is free-tier and accepts audio and text.
5. Rebuild/restart: `docker compose up --build -d` (or restart the backend and worker).
6. Run a project. The transcript should show `provider: gemini` and the timeline topic should not start with `[OFFLINE DEMO]`.

Free-tier keys have per-minute/daily quotas. If you hit a quota you will see a clear error in the job; re-run later. Set `ALLOW_OFFLINE_FALLBACK=false` if you want quota/auth failures to stop the pipeline instead of producing labelled demo output.

**Running the backend outside Docker:** set `POSTGRES_HOST=localhost`, `REDIS_HOST=localhost` and `STORAGE_DIR=storage` in your local `.env` (the committed `.env` uses Docker hostnames and `/app/storage`). FFmpeg/FFprobe must be installed and on `PATH`.

---

## Visual Generation: LTX-Video on Colab (primary path)

The diffusion model only draws the moving illustration. Every title, bullet,
number, formula and citation is rendered deterministically by Pillow/FFmpeg, so
the final video never contains garbled AI text.

### 1. Start the Colab worker

1. Open <https://colab.research.google.com>, create a notebook, and choose **Runtime → Change runtime type → T4 GPU**.
2. Clone the repo (or upload `colab_worker/`), then install the worker dependencies:

```bash
!pip install -q -r colab_worker/requirements.txt
```

3. Start the FastAPI worker with a tunnel. The fastest option is pyngrok:

```bash
import os
os.environ["NGROK_AUTHTOKEN"] = "YOUR_NGROK_TOKEN"
os.environ["LTX_API_TOKEN"] = "choose-a-shared-secret"  # optional but recommended
os.environ["USE_NGROK"] = "true"
!python colab_worker/ltx_server.py
```

The cell prints a public URL such as `https://ab12-34-56-78.ngrok-free.app`.
The ready-made notebook is at `colab_worker/EduMotion_LTX_Colab.ipynb`; full
cloudflared instructions, tuning and troubleshooting are in
`colab_worker/README.md`.

### 2. Connect EduMotion AI

Set these in `.env` and restart the backend and Celery worker (or rebuild Docker):

```dotenv
LTX_VIDEO_API_URL=https://your-tunnel-url
LTX_VIDEO_API_TOKEN=choose-a-shared-secret
USE_MOCK_VIDEO=false
LTX_VIDEO_WIDTH=704
LTX_VIDEO_HEIGHT=480
LTX_VIDEO_NUM_FRAMES=121
LTX_VIDEO_STEPS=28
```

Free tunnels change on every Colab restart — update `LTX_VIDEO_API_URL` then.
Call `POST /warmup` once (or set `LTX_PRELOAD=true`) so the first real scene does
not pay the model-download cost.

### 3. What happens per render

1. Gemini writes each storyboard beat with transcript-synced `start_time`/`end_time`, a text-free `visual_prompt`, and a crisp `slide_overlay_text`.
2. The backend wraps every `visual_prompt` in the shared 2D doodle/whiteboard style keywords and sends it to `POST /generate` with the strong negative prompt (`photorealistic, 3d render, blurry, garbled text, watermark, distorted`).
3. Silent clips are trimmed or looped to the exact beat duration. If `USE_MOCK_VIDEO=true`, the URL is empty, the tunnel is unreachable, or a scene fails, that scene becomes a deterministic PPT-style slide instead.
4. Pillow draws the `slide_overlay_text` lower-third over LTX clips; mock slides are rendered whole.
5. Segments are concatenated, the original lecture audio is muxed as the sole audio track, and the final MP4 is validated with FFprobe.

### 4. Local testing without a GPU

```dotenv
LTX_VIDEO_API_URL=
USE_MOCK_VIDEO=true
```

This exercises the full pipeline with local static slides and the original
audio. It is the recommended smoke test before wiring Colab.

---

## Offline Demo Mode (no API key needed)

If `GEMINI_API_KEY` is empty, or a Gemini/Whisper call fails, transcription and storyboard generation fall back to clearly-labelled deterministic demo output (`provider: offline-demo`, main topic prefixed `[OFFLINE DEMO]`). This exercises the **entire** pipeline — upload → transcript → storyboard → animation assets → MP4 with the original audio — but it does **not** recognise speech or interpret lecture content. Set `GEMINI_API_KEY` (recommended) or `TRANSCRIPTION_PROVIDER=whisper` for real results. Set `ALLOW_OFFLINE_FALLBACK=false` to make missing AI configuration or API errors a hard error.

---

## Production (Docker Compose)

```bash
cp .env.example .env
# Set strong SECRET_KEY, real POSTGRES credentials, GEMINI_API_KEY
docker compose up --build -d
```

Services:
- Frontend: http://localhost:80
- Backend API: http://localhost:8000
- API Docs: http://localhost:8000/api/docs

---

## Architecture Summary

```
frontend/          React + TypeScript + Vite + Tailwind (RawBlock design)
backend/
  app/
    main.py        FastAPI app, CORS, routers
    config.py      Environment settings
    database.py    Async SQLAlchemy engine + session
    models.py      ORM models (User, Project, Transcript, Storyboard, RenderJob, ...)
    schemas.py     Pydantic request/response models
    security.py    JWT, password hashing, auth dependency
    storage.py     File path helpers (path traversal safe)
    audio.py       FFprobe audio validation
    transcription.py  Gemini / Whisper speech-to-text adapter
    document_extraction.py  PDF + PPTX extraction
    ai_analysis.py  Gemini editorial timeline + visual_prompt/slide_overlay_text
    knowledge.py   Chunking, BM25 retrieval, K#/W# citations, web research
    flow.py        Optional Google Flow character/B-roll prompt workflow
    lipsync.py     Rhubarb / transcript-aligned visemes + audio gating
    animation/
      avatar.py     Presenter source, appearance and mouth calibration
      character_image.py  Uploaded-image 2.5D presenter: parallax, blink, mouth warp
      video.py      Legacy continuous cinematic presenter renderer
      ltx_client.py Async LTX HTTP client, style/negative wrapping, retries/timeouts
      ltx_composer.py  Per-scene trim/concat, Pillow overlays, original-audio mux
      static_slides.py Deterministic PPT-style slides + transparent text overlays
      presenter.py  Legacy scene SVGs (kept for inspection)
      board.py      Legacy scene SVGs (kept for inspection)
    rendering/
      renderer.py   Final MP4 entry point: LTX/mock composer or legacy renderer
    tasks/
      celery_app.py  Celery configuration
      pipeline.py    Full async processing pipeline
    routers/
      auth.py        /api/v1/auth/*
      projects.py    /api/v1/projects/*
      files.py       /api/v1/files/*
      knowledge.py   /api/v1/projects/{id}/knowledge/*
  alembic/           Database migrations
colab_worker/        FastAPI LTX-Video worker + Colab notebook + tuning docs
storage/             Persistent file storage (never in DB)
```

---

## Environment Variables

See `.env.example` for the full reference. Key variables:

| Variable | Description | Default |
|---|---|---|
| `SECRET_KEY` | JWT signing key | CHANGE_ME |
| `GEMINI_API_KEY` | Free Google AI Studio key (https://aistudio.google.com/apikey) | (empty → demo mode) |
| `GEMINI_MODEL` | Gemini model used for transcription and storyboards | `gemini-3.5-flash-lite` |
| `TRANSCRIPTION_PROVIDER` | `gemini` or `whisper` | `gemini` |
| `POSTGRES_*` | Database connection | see .env.example |
| `REDIS_HOST` | Redis host | redis |
| `STORAGE_DIR` | File storage root | storage/ |
| `RHUBARB_PATH` | Path to rhubarb binary | rhubarb |
| `VIDEO_FPS` | Animated frames per second (lower = faster render) | 24 |
| `LTX_VIDEO_API_URL` | Public Colab worker URL; empty = legacy renderer | (empty) |
| `LTX_VIDEO_API_TOKEN` | Optional shared `X-API-Key` for the worker | (empty) |
| `LTX_VIDEO_WIDTH` / `LTX_VIDEO_HEIGHT` | LTX generation size (multiples of 32) | 704 / 480 |
| `LTX_VIDEO_NUM_FRAMES` | LTX frames per clip (`8k+1`) | 121 |
| `LTX_VIDEO_STEPS` | LTX inference steps | 28 |
| `LTX_VIDEO_TIMEOUT` / `LTX_VIDEO_RETRIES` | Per-request timeout and retries | 900 / 2 |
| `USE_MOCK_VIDEO` | Render local static slides instead of calling LTX | false |
| `ALLOW_OFFLINE_FALLBACK` | Allow demo output when no AI provider is configured | true |
| `CORS_ORIGINS` | Comma-separated browser origins allowed to call the API | * |

> Before production: replace the placeholder `SECRET_KEY` and default database password, and restrict `CORS_ORIGINS` to your real frontend origin.

---

## Audio Preservation Guarantee

The original uploaded audio file is stored in `storage/projects/{id}/original/` and is **never overwritten or replaced**. It is used as:
1. The source for FFprobe duration/codec validation
2. The source for speech transcription
3. The source for lip-sync cue generation
4. The final audio track in the rendered MP4 (muxed with `-map 1:a:0`)

The rendered video is verified with FFprobe to confirm both a video stream and an audio stream exist with non-zero duration. The video track is padded and trimmed to cover the exact audio duration, so the teacher's recording is never truncated. In the LTX/mock path, `ltx_composer.py` maps the original audio with `-map 1:a:0` as the only audio track and re-encodes it to AAC 192 kbps; every generated clip is explicitly silent before the final mux.

---

## Characters, presenter and motion

Every project stores its own `avatar_config` (saved via the API or the Project page):

| Field | Options |
|---|---|
| `presenter_mode` | `auto` (image if uploaded, else drawn), `image`, `drawn` |
| `character_asset_id` | Uploaded image to use as the main presenter |
| `remove_background`, `mirror_character` | Image preparation toggles |
| `mouth_x`, `mouth_y`, `mouth_width`, `mouth_height` | Fractions (0–1) of the visible character used to place the animated mouth |
| `style` | `teacher`, `scientist`, `mentor`, `student` (drawn presenter only) |
| `background_theme` | `classroom`, `ocean`, `sunset`, `neutral` |
| `motion` | `calm`, `normal`, `energetic` |
| `skin_tone`, `hair_color`, `shirt_color`, `accent_color` | Any `#RRGGBB` colour |

Upload PNG, JPG or WEBP character images (max 25 MB / 20 megapixels each) on the project page. The first upload becomes the presenter; additional images appear as supporting cameos. Simple flat backgrounds are removed conservatively, while complex photos are left intact. The renderer animates the uploaded image in 2.5D with continuous breathing, drift, rotation, parallax, blinking and transcript-aligned lip-sync. Motion uses **absolute video time**, so it never loops or resets at timeline beats.

Gemini emits a variable number of timing beats on one continuous editorial timeline. Each beat has a short title, real teaching content, progressive element reveals and camera language; the renderer interpolates camera changes and crossfades boards instead of hard-cutting between slides. The renderer draws **24 frames per second** (override with `VIDEO_FPS`). Rendering runs in roughly real time, so a 5-minute lecture takes about 5 minutes to encode. A free Gemini key is still only used for transcription and timeline analysis; image animation is generated locally at no extra cost.

After changing characters or presenter settings, use **Save & Re-Render** on the project page. That endpoint (`POST /api/v1/projects/{id}/rerender`) reuses the existing transcript, timeline and lip-sync data, so it does **not** spend another Gemini request.

---

## Known Limitations (need attention)

- **Timeline regeneration does not automatically re-render the MP4** — it only updates storyboard data. Use **Save & Re-Render** or re-run processing to get a new video.
- **LTX-Video needs a live Colab tunnel.** Free ngrok/cloudflared URLs expire when the runtime restarts. When the worker is unavailable, scenes fall back to local static slides so the pipeline still finishes, but the output is less animated.
- **T4 generation is slow and serialised.** A 4–5 s clip can take a few minutes. Keep `LTX_VIDEO_WIDTH`/`HEIGHT` at 704×480 and 97–121 frames unless you have more VRAM. Lower frames first if you hit CUDA OOM.
- **LTX draws pictures, not text.** Every title, bullet, number, formula and citation is rendered by Pillow/FFmpeg from `slide_overlay_text`; the diffusion prompt is explicitly text-free.
- Uploaded characters are animated in 2.5D in the legacy renderer, not by a paid video-generation model. Complex photo backgrounds are not cut out; use transparent PNGs or simple backgrounds for best results.
- Lip-sync uses Rhubarb when installed, otherwise transcript word timings with audio-energy gating. It is believable, but not phoneme-perfect without Rhubarb. Lip-sync applies to the legacy presenter renderer; LTX/mock clips use `slide_overlay_text` for teaching content.
- **Logout is client-side only** — the JWT remains valid until it expires.
- Uploads overwrite the original file for a project if repeated; avoid re-uploading while a job is running.
