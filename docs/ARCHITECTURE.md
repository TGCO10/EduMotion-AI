# EduMotion AI — Architecture

## System Overview

EduMotion AI follows a **modular monolithic backend** pattern with asynchronous background processing via Celery/Redis.

```
┌──────────────────────────────────────────────────┐
│                    Browser                        │
│           React + TypeScript + Vite               │
│           RawBlock Design System                  │
└──────────────────┬───────────────────────────────┘
                   │ HTTP / REST
┌──────────────────▼───────────────────────────────┐
│                FastAPI (port 8000)                │
│  /api/v1/auth    /api/v1/projects   /api/v1/files │
│  Pydantic schemas  │  JWT auth  │  CORS           │
└──────────────────┬───────────────────────────────┘
                   │ SQLAlchemy async
┌──────────────────▼───────────────────────────────┐
│              PostgreSQL (port 5432)               │
│  users / projects / transcripts / storyboards     │
│  render_jobs / project_documents / project_assets │
└──────────────────────────────────────────────────┘
                   │ Celery task dispatch
┌──────────────────▼───────────────────────────────┐
│                 Redis (port 6379)                 │
│       Celery broker + result backend              │
└──────────────────┬───────────────────────────────┘
                   │
┌──────────────────▼───────────────────────────────┐
│              Celery Worker Process                │
│  pipeline.py — full processing pipeline:         │
│  1. FFprobe audio validation                     │
│  2. Speech transcription (Gemini / Whisper)      │
│  3. Document extraction (PDF / PPTX)             │
│  4. AI storyboard generation (Gemini)            │
│  5. Lip-sync cue generation (Rhubarb / energy)   │
│  6. Presenter SVG animation                      │
│  7. Board SVG animation                          │
│  8. FFmpeg render + audio mux                    │
│  9. FFprobe output validation                    │
└──────────────────┬───────────────────────────────┘
                   │
┌──────────────────▼───────────────────────────────┐
│          Local Filesystem Storage                 │
│  storage/projects/{id}/                          │
│    original/     ← original audio (immutable)    │
│    processed/    ← lipsync.json, converted audio │
│    assets/presenter/  ← presenter SVGs           │
│    assets/board/      ← board SVGs               │
│    assets/scenes/     ← scene metadata           │
│    output/            ← final MP4                │
└──────────────────────────────────────────────────┘
```

## Key Design Decisions

### Audio Preservation
The original audio is stored once in `original/` and never overwritten. FFmpeg mux uses `-map 1:a:0` to explicitly select the original audio stream as the soundtrack.

### Frame-based Animation
The delivered MP4 is drawn frame-by-frame at `VIDEO_FPS` (24 by default) with Pillow: the presenter breathes, blinks, tilts and gestures while lip-sync cues drive the mouth shape, and board content reveals with fade/slide motion. Frames are streamed as raw RGB into FFmpeg, which encodes H.264 video and muxes the untouched original audio. Appearance and motion are persisted per project in `projects.avatar_config`. Legacy scene SVGs are still generated for inspection, but they are not the final video.

### Real Data, With Explicit Demo Fallback
Every API response is backed by real database queries. Empty states return genuinely empty arrays. Errors return the actual failure message. The only synthetic content is the clearly-labelled `[OFFLINE DEMO]` transcript/storyboard produced when no AI provider is configured (or a provider call fails and `ALLOW_OFFLINE_FALLBACK=true`).

### Configurable AI
The AI provider is configured with `GEMINI_API_KEY`, `GEMINI_MODEL` (default `gemini-3.5-flash-lite`, free tier) and `TRANSCRIPTION_PROVIDER`. Both transcription and storyboard generation use the current `google-genai` SDK; audio is uploaded through the Gemini Files API. Whisper can be selected for local transcription instead. Set `ALLOW_OFFLINE_FALLBACK=false` to require a working provider.
