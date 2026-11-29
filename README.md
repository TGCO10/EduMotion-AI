# EduMotion AI

**Your Voice. Our Intelligence. Animated Learning.**

GLA University — Group G333

---

## Overview

EduMotion AI converts a teacher's lecture recording into a naturally edited explainer video. A presenter can be drawn procedurally or animated from an uploaded character image; the camera, parallax and on-screen explanations evolve across one continuous timeline instead of resetting every scene. The teacher's original audio is **always** the final soundtrack — never replaced by TTS or voice synthesis.

**Pipeline:** Upload audio → Transcribe → AI editorial timeline → Transcript-aligned lip-sync cues → Per-frame cinematic presenter + animated board → MP4 with the original voice.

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
    ai_analysis.py  Gemini continuous editorial timeline generation
    lipsync.py     Rhubarb / transcript-aligned visemes + audio gating
    animation/
      avatar.py     Presenter source, appearance and mouth calibration
      character_image.py  Uploaded-image 2.5D presenter: parallax, blink, mouth warp
      video.py      Continuous cinematic frames + FFmpeg raw-frame streaming
      presenter.py  Legacy scene SVGs (kept for inspection)
      board.py      Legacy scene SVGs (kept for inspection)
    rendering/
      renderer.py   Final MP4 render entry point (original audio preserved)
    tasks/
      celery_app.py  Celery configuration
      pipeline.py    Full async processing pipeline
    routers/
      auth.py        /api/v1/auth/*
      projects.py    /api/v1/projects/*
      files.py       /api/v1/files/*
  alembic/           Database migrations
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

The rendered video is verified with FFprobe to confirm both a video stream and an audio stream exist with non-zero duration. The video is clamped to the exact audio duration, so the teacher's recording is never truncated.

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
- Uploaded characters are animated in 2.5D, not rendered by a paid video-generation model. Complex photo backgrounds are not cut out; use transparent PNGs or simple backgrounds for best results. Adjust the mouth calibration sliders after a test render if needed.
- Lip-sync uses Rhubarb when installed, otherwise transcript word timings with audio-energy gating. It is believable, but not phoneme-perfect without Rhubarb.
- **Logout is client-side only** — the JWT remains valid until it expires.
- Uploads overwrite the original file for a project if repeated; avoid re-uploading while a job is running.
