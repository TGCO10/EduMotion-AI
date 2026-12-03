# EduMotion AI — Project Summary

> A self-hosted "lecture-to-video" studio: upload a recording, a presenter, and your
> source documents, and get a narrated, animated teaching video that keeps your
> original audio and cites its sources.

---

## 1. What this project is

EduMotion AI turns an ordinary recorded lecture (or a voice note) into a polished
educational video. You provide:

- an **audio recording** of a teacher/lecturer,
- optionally a **presenter image / character sheet**,
- optionally **source documents** (PDF, PPTX, DOCX, TXT, MD).

The system transcribes the audio, builds a **transcript-synced storyboard**, retrieves
and cites relevant knowledge, generates **silent visual clips** for each beat, burns in
crisp slide text, and finally composites everything with the **original audio unchanged**
into a single `.mp4`.

It is a full-stack application, not a notebook demo:

- **FastAPI** backend with JWT auth and async SQLAlchemy,
- **PostgreSQL** for metadata, **Redis + Celery** for background rendering,
- **React + TypeScript + Vite** frontend,
- **Docker Compose** for the whole stack,
- a separate **Google Colab GPU worker** that hosts LTX-Video for animation.

---

## 2. The problem it solves

Producing an explainer video normally requires:

1. writing a script,
2. recording/animating a presenter,
3. generating or sourcing visuals,
4. laying out text and formulas,
5. editing and syncing audio.

EduMotion AI automates the middle of that pipeline while deliberately keeping the two
things AI is bad at **deterministic**:

| Job | Who does it | Why |
| --- | --- | --- |
| Understanding the lecture | Gemini (transcript + docs) | Needs language reasoning |
| Deciding what to show and when | Gemini + timeline normalizer | Needs editorial judgement |
| Drawing the *visual* | LTX-Video (diffusion) or local slides | Stylised motion is hard to hand-author |
| Drawing **text, formulas, bullets, citations** | Pillow/FFmpeg | Diffusion models garble text |
| Final audio | The original file | No TTS loss, teacher's voice preserved |

The core thesis: **diffusion models generate pictures, not typography.** Text is
rendered by code so it is always sharp, correct, and editable.

---

## 3. End-to-end user flow

1. **Register / log in** → JWT stored in the browser.
2. **Create a project** with a title and optional description.
3. **Upload audio** — validated with FFprobe (codec, sample rate, duration ≤ 10 min).
4. **Upload documents** (optional) — text is extracted, chunked, and indexed for
   retrieval and citations.
5. **Upload character images** (optional) — pose-tagged PNG/JPG/WEBP for the legacy
   presenter renderer.
6. **Click Process** → a Celery task starts. The UI polls `/status` and shows the
   current stage.
7. **Review the storyboard** — scenes, timings, `visual_prompt`, `slide_overlay_text`,
   citations. You can inspect and re-generate.
8. **Render** — the pipeline produces the final MP4 and exposes it via
   `/projects/{id}/output`.
9. **Re-render** after changing avatar/character/B-roll settings (reuses the transcript
   and storyboard, so no extra Gemini call).

---

## 4. System architecture

```
┌────────────────────────────┐
│  React + Vite frontend     │  (nginx, port 80)
│  Dashboard / Project page  │
└─────────────┬──────────────┘
              │ REST + JWT
┌─────────────▼──────────────┐        ┌──────────────────────┐
│  FastAPI backend           │◄──────►│  PostgreSQL 16       │
│  auth, projects, files,    │        │  users, projects,    │
│  knowledge, status         │        │  transcripts,        │
│  (port 8000)               │        │  storyboards, assets,│
└──────┬─────────────┬───────┘        │  knowledge_chunks    │
       │             │                └──────────────────────┘
       │ enqueue     │ read/write
┌──────▼───────┐  ┌──▼──────────────────────────┐
│ Redis broker │  │  Celery worker               │
│ (task queue) │  │  1. validate audio           │
└──────────────┘  │  2. transcribe               │
                  │  3. extract documents        │
                  │  4. storyboard (Gemini)      │
                  │  5. knowledge retrieval      │
                  │  6. render (LTX or legacy)   │
                  │  7. FFprobe validate         │
                  └──────┬───────────────────────┘
                         │ HTTP (tunnel)
              ┌──────────▼───────────────┐
              │ Google Colab T4 worker   │
              │ FastAPI + LTX-Video      │
              │ POST /generate, /health  │
              └──────────────────────────┘
```

Rendering is CPU/GPU-heavy and long-running, so it always happens in Celery, never in
the request/response cycle. The API returns `202 Accepted` with a `RenderJob` and the
frontend polls.

---

## 5. Repository layout

```
EduMotion AI G333/
├── backend/
│   ├── app/
│   │   ├── main.py               FastAPI app, routers, startup, /api/health
│   │   ├── config.py             env-backed settings (DB, Redis, LTX, mock)
│   │   ├── models.py             SQLAlchemy ORM
│   │   ├── schemas.py            Pydantic request/response models
│   │   ├── security.py           JWT, password hashing, DB dependency
│   │   ├── database.py           async engine/session, base
│   │   ├── audio.py              FFprobe validation, waveform/energy helpers
│   │   ├── transcription.py      Gemini multimodal + Whisper fallback
│   │   ├── document_extraction.py PDF/PPTX/DOCX/TXT/MD → text
│   │   ├── knowledge.py          chunking, BM25 retrieval, web research
│   │   ├── ai_analysis.py        Gemini storyboard + schema + normaliser
│   │   ├── flow.py               Google Flow copy-paste prompts
│   │   ├── lipsync.py            word-level cue extraction
│   │   ├── storage.py            per-project directory layout
│   │   ├── animation/
│   │   │   ├── video.py          legacy continuous presenter renderer
│   │   │   ├── avatar.py         presenter palettes/styles/poses
│   │   │   ├── presenter.py      procedural presenter drawing
│   │   │   ├── character_image.py uploaded sprite handling
│   │   │   ├── board.py          board/whiteboard drawing
│   │   │   ├── broll.py          lazy FFmpeg B-roll decoding
│   │   │   ├── ltx_client.py     async LTX worker client
│   │   │   ├── static_slides.py  deterministic Pillow slides/overlays
│   │   │   └── ltx_composer.py   clip trim/loop/concat/audio mux
│   │   ├── rendering/renderer.py chooses LTX/mock vs legacy
│   │   ├── routers/              auth, projects, files, knowledge
│   │   └── tasks/                Celery app + pipeline
│   ├── alembic/versions/         001…004 migrations
│   └── tests/                    pytest suite
├── frontend/src/                 React app (pages, components, types, store)
├── colab_worker/                 LTX-Video FastAPI worker + notebook + docs
├── storage/                      uploaded/generated files (gitignored)
├── docker-compose.yml            db, redis, backend, worker, frontend
├── .env.example                  documented configuration template
└── README.md                     setup + operational guide
```

---

## 6. Backend components

### 6.1 Authentication and security

- Email/username registration and login (`routers/auth.py`).
- Passwords hashed with **bcrypt**.
- **JWT** access tokens (HS256), configurable expiry.
- Every project/file/knowledge route checks ownership (`_own_or_404`), returning
  `403` for other users' resources and `404` for missing ones.
- File uploads are validated by extension **and** by content/FFprobe checks, with size
  caps (audio 500 MB, documents 100 MB, images 25 MB, video 300 MB).
- Uploaded filenames are sanitised; storage is per-project and never committed.

### 6.2 Data model (PostgreSQL)

| Table | Purpose |
| --- | --- |
| `users` | Accounts, hashed passwords, ownership root |
| `projects` | Title, status, audio metadata, `avatar_config`, `knowledge_config`, output info |
| `project_documents` | Original document + extracted text/metadata |
| `transcripts` | Full text, language, provider, timestamped segments |
| `storyboards` | `main_topic`, `scenes` JSON, `research_sources`, raw AI response |
| `render_jobs` | Queue status, stage, attempt, timings, error |
| `project_assets` | Audio, character images, B-roll clips, previews (path + metadata) |
| `knowledge_chunks` | Citation-ready chunks with source/locator/page/slide |

Migrations are managed with **Alembic**:

- `001_initial` — core tables
- `002_avatar_config` — presenter settings
- `003_character_images` — character assets/poses
- `004_knowledge_base` — knowledge chunks, research sources, visual fields

`docker-compose` runs `alembic upgrade head` before starting uvicorn.

### 6.3 API surface (high level)

```
POST   /api/auth/register
POST   /api/auth/login
GET    /api/auth/me

GET    /api/projects
POST   /api/projects
GET    /api/projects/{id}
PATCH  /api/projects/{id}
DELETE /api/projects/{id}
POST   /api/projects/{id}/process         → 202 + RenderJob
POST   /api/projects/{id}/rerender        → 202 + RenderJob
GET    /api/projects/{id}/status
GET    /api/projects/{id}/transcript
GET    /api/projects/{id}/storyboard
POST   /api/projects/{id}/storyboard/regenerate
GET    /api/projects/{id}/flow/prompts

POST   /api/files/projects/{id}/audio
POST   /api/files/projects/{id}/document
GET/POST/PATCH/DELETE  /api/files/projects/{id}/characters[/{asset}]
GET/POST/PATCH/DELETE  /api/files/projects/{id}/broll[/{asset}]
GET    /api/files/projects/{id}/output

GET    /api/knowledge/{id}/knowledge
GET    /api/knowledge/{id}/documents
DELETE /api/knowledge/{id}/documents/{doc}
POST   /api/knowledge/{id}/knowledge/reindex
POST   /api/knowledge/{id}/knowledge/research

GET    /api/health
```

---

## 7. The processing pipeline (Celery)

`backend/app/tasks/pipeline.py` implements one chained task with explicit stages. The
project's status enum mirrors these so the UI can show progress.

1. **Validate audio** — FFprobe confirms a real audio stream, captures duration,
   codec, and sample rate.
2. **Transcribe** — Gemini multimodal is primary; local Whisper is the fallback
   (`TRANSCRIPTION_PROVIDER=gemini|whisper`). Produces `full_text` and timestamped
   segments.
3. **Extract documents** — PDF (PyMuPDF), PPTX (python-pptx), DOCX, TXT, MD → plain
   text plus structural metadata (pages/slides/headings).
4. **Knowledge index** — split into overlapping chunks, persist `knowledge_chunks`
   with source, page/slide locator, and token count.
5. **Retrieve** — BM25 ranks chunks against the transcript; top-K become the grounded
   context. Optional Gemini Google-Search research adds web sources when enabled.
6. **Storyboard** — Gemini returns a JSON timeline of scenes; the result is
   schema-validated and normalised (see §9).
7. **Lip-sync cues** — word timings drive the legacy presenter's mouth; audio-energy
   gating avoids flapping during silence.
8. **Previews** — legacy SVG presenter/board previews are written as assets.
9. **Render** — LTX/mock composer or legacy renderer, chosen by configuration.
10. **Validate output** — FFprobe confirms a non-zero video stream, an audio stream,
    and correct duration; then the project is marked `completed`.

Failures set `failed` + `error_message`; a re-render reuses transcript/storyboard.

---

## 8. Storyboarding methodology

The storyboard is the contract between "understanding" and "rendering". Each scene
contains:

| Field | Meaning |
| --- | --- |
| `scene_id` | Stable beat identifier |
| `start_time`, `end_time` | Transcript-synced absolute seconds |
| `transcript_ref` | The spoken phrase this beat covers |
| `title`, `explanation` | Human-readable summary |
| `motion_intent` | Editorial camera/motion note |
| `visual_prompt` | **What to draw — no text, no formulas** |
| `slide_overlay_text` | **What to write — bullets/formulas/labels** |
| `presenter` | Expression/gesture (legacy renderer) |
| `visual_elements` | Board elements with reveal timing |
| `sources` | Citation labels (`K#`, `W#`) |
| `scene_transition`, `educational_emphasis` | Editorial hints |

**Normalisation rules** applied after the LLM response:

- Clamp scene count and field lengths.
- Force `start_time = 0` for the first beat.
- Close gaps by extending the *earlier* scene, so later transcript sync is preserved.
- Prevent overlaps and zero/negative durations.
- Convert literal `\n` escapes in `slide_overlay_text` into real newlines.
- Fall back to generated `visual_prompt` / `slide_overlay_text` when missing.
- Keep only valid citation labels.

Gemini is constrained with a JSON schema and the prompt explicitly forbids rendering
words in the image prompt, because the renderer supplies the text separately.

---

## 9. Knowledge base, retrieval, and citations

`backend/app/knowledge.py` implements a deliberately dependency-free RAG pipeline:

1. **Extraction** — `document_extraction.py` pulls text with structure from
   PDF/PPTX/DOCX/TXT/MD.
2. **Chunking** — fixed character windows with overlap
   (`KNOWLEDGE_CHUNK_CHARS=1200`, `KNOWLEDGE_OVERLAP_CHARS=180`), retaining page/slide
   locators.
3. **Indexing** — chunks stored in `knowledge_chunks` with source type, name, URL, and
   locator.
4. **Retrieval** — **BM25** scoring (term frequency, inverse document frequency, length
   normalisation), no vector DB or embeddings required. Top-K default 10.
5. **Grounding** — retrieved chunks are inserted into the storyboard prompt with
   `K#` labels; any Gemini Google-Search results get `W#` labels.
6. **Citations** — the model can only reference supplied labels; the UI shows badges,
   and `research_sources` stores the full source list.

This keeps the free/local setup fully functional: no paid embedding API, no external
vector database, and citations remain deterministic and auditable.

---

## 10. Rendering paths

There are **two** renderers. Configuration decides which one runs.

```
if USE_MOCK_VIDEO or LTX_VIDEO_API_URL:
    LTX / mock composer          (primary, per-scene clips)
else:
    legacy AnimatedVideoRenderer (continuous procedural presenter)
```

### 10.1 Primary path — LTX-Video composer

`animation/ltx_composer.py`:

1. Normalises the scene list into a **contiguous timeline** covering the audio.
2. For each scene, sequentially:
   - calls the Colab worker `/generate` via `ltx_client.py` (or renders a static slide
     when mock mode is on / the worker fails),
   - receives a **silent** MP4,
   - trims or loops it to the exact scene duration,
   - burns in `slide_overlay_text` (or composites a slide image) with Pillow,
   - writes a per-scene segment to `storage/…/assets/scenes/`.
3. Concatenates segments in order.
4. Muxes the **original audio as the only audio track** (`-map 1:a:0`), AAC 192 kbps.
5. Adds one frame of padding so the video never ends before the audio.
6. Cleans up temporary files and validates the result with FFprobe.

Generation is **sequential, never parallel**, because a T4 has ~16 GB VRAM and two
concurrent diffusion jobs would OOM. The worker also serialises requests with a lock.

### 10.2 LTX client

`animation/ltx_client.py`:

- async `httpx` calls with configurable timeout (default 900 s) and retries (default 2),
- per-scene deterministic seeds,
- shared **style wrapper** applied to every prompt, e.g. 2D doodle / whiteboard
  explainer language,
- strong **negative prompt**:
  `photorealistic, 3d render, blurry, garbled text, watermark, distorted`,
- optional `X-API-Key` auth,
- skips the ngrok browser-warning header,
- validates the returned MP4 (magic bytes/size) before accepting it,
- short-circuits for the rest of the run if the tunnel is fatally unreachable.

### 10.3 Fallback matrix

| Condition | Behaviour |
| --- | --- |
| `USE_MOCK_VIDEO=true` | Deterministic Pillow slides for every scene |
| No `LTX_VIDEO_API_URL` | Legacy presenter renderer |
| Worker unreachable / health fails | Static slides for all scenes, run continues |
| One scene returns 4xx/5xx/timeout | Retries, then static slide for that scene |
| Worker returns invalid MP4 | Treated as failure → static slide |
| FFmpeg concat/mux fails | Pipeline raises a clear error; project marked failed |

The renderer **never crashes because Colab is down**; it degrades to a usable slide
video. This is a hard requirement for local development and demos.

### 10.4 Deterministic slides (`static_slides.py`)

- 1280×720 PPT-style layouts with curated palettes.
- Title, bullets, formulas, citation badges, and a timing footer.
- DejaVu/Arial font fallbacks so Docker and Windows agree.
- Transparent text overlays for burning onto LTX clips.
- No network, no GPU, no randomness.

### 10.5 Legacy continuous renderer

`animation/video.py` draws **every frame in Python at 1280×720 / 30 fps**:

- procedural line-art presenter with idle drift, breathing, blinking, gestures,
- pose-tagged uploaded character sprites (default, pointing, explaining, thinking,
  celebrating, worried…),
- lip-sync from word timings with audio-energy gating,
- animated board/whiteboard content (charts, lists, formulas, arrows, reveals),
- optional B-roll clips decoded lazily by FFmpeg and composited full-frame,
- original audio always the soundtrack.

It is heavier and less "AI-looking" than LTX, but fully offline and deterministic. It
is retained as the no-LTX fallback and for Flow/B-roll workflows.

---

## 11. Google Colab LTX worker

`colab_worker/` contains:

- `ltx_server.py` — FastAPI service around `diffusers` `LTXPipeline`
  (`Lightricks/LTX-Video`).
- `requirements.txt` — pinned GPU dependencies.
- `EduMotion_LTX_Colab.ipynb` — ready-to-run notebook.
- `README.md` — startup, tunnels, tuning, troubleshooting.

Endpoints:

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Model/GPU readiness |
| `POST /warmup` | Load pipeline, compile/warm caches |
| `POST /generate` | Generate one silent MP4 |

`/generate` accepts `prompt`, `negative_prompt`, `num_frames`, `width`, `height`,
`num_inference_steps`, `seed`.

T4 optimisations:

- `float16` / `bfloat16` where supported,
- model CPU offload,
- VAE tiling and slicing,
- attention/scheduler settings safe for 16 GB,
- serialised generation lock,
- temp directory cleanup after every response,
- defaults ≈ `704×480`, 28 steps, 121 frames (≈5 s),
- `FileResponse` MP4 delivery.

Exposure: `pyngrok` (needs a free `NGROK_AUTHTOKEN`) or `cloudflared` (no account).
The tunnel URL changes on every Colab restart, so it must be copied into the backend
`.env`.

---

## 12. Frontend

React + TypeScript + Vite, styled with Tailwind/CSS, built to static assets and served
by nginx.

| Page / component | Role |
| --- | --- |
| `LoginPage`, `RegisterPage` | Auth |
| `DashboardPage` | Project list, create/delete, status |
| `NewProjectPage` | Title, description, uploads, style hints |
| `ProjectPage` | Pipeline status, transcript, storyboard inspector, render controls, output player |
| `KnowledgeManager` | Upload/list/reindex documents, run web research, view sources |
| `CharacterManager` | Upload pose-tagged presenter images, set presenter, change pose |
| `FlowImport` | Copy Google Flow prompts, import B-roll clips, edit timing/purpose |
| `AvatarEditor` | Presenter palette, motion, style settings |
| `StatusChip` | Colour-coded processing state |

The storyboard inspector exposes `visual_prompt` and `slide_overlay_text` so an editor
can see exactly what will be drawn versus written.

---

## 13. Configuration

All settings live in `.env` (gitignored); `.env.example` documents them.

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY`, `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT signing/expiry |
| `POSTGRES_*` | Database connection |
| `REDIS_HOST`, `REDIS_PORT` | Celery broker/result backend |
| `STORAGE_DIR` | Upload/output root |
| `CORS_ORIGINS` | Allowed browser origins |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Transcription, storyboard, research |
| `TRANSCRIPTION_PROVIDER` | `gemini` or `whisper` |
| `WEB_RESEARCH_ENABLED`, `WEB_RESEARCH_MAX_SOURCES` | Google-Search grounding |
| `KNOWLEDGE_CHUNK_CHARS`, `KNOWLEDGE_OVERLAP_CHARS`, `KNOWLEDGE_TOP_K` | Retrieval tuning |
| `LTX_VIDEO_API_URL` | Colab tunnel base URL |
| `LTX_VIDEO_API_TOKEN` | Optional shared secret (`X-API-Key`) |
| `USE_MOCK_VIDEO` | Force local static slides |
| `LTX_VIDEO_WIDTH/HEIGHT/NUM_FRAMES/STEPS/TIMEOUT/RETRIES` | Generation tuning |
| `ALLOW_OFFLINE_FALLBACK` | Degrade to demo output without Gemini |

Only **Gemini** is a real external API key. LTX is self-hosted; its "key" is a shared
secret you invent. A hosted LTX key (fal/Replicate/LTX Studio) is **not** used by this
codebase.

---

## 14. Running it

### Full stack (Docker)

```bash
cp .env.example .env        # fill in GEMINI_API_KEY and LTX settings
docker compose up -d --build
# frontend  http://localhost
# API docs  http://localhost:8000/docs
# health    http://localhost:8000/api/health
```

### Local mock mode (no GPU)

```dotenv
LTX_VIDEO_API_URL=
USE_MOCK_VIDEO=true
ALLOW_OFFLINE_FALLBACK=true
```

Renders deterministic slides with your real audio — ideal for development and tests.

### With Colab LTX

1. Open `colab_worker/EduMotion_LTX_Colab.ipynb` on a T4 runtime.
2. Run the install + server cells; set `NGROK_AUTHTOKEN` (or use cloudflared).
3. Copy the printed public URL.
4. In `.env`:

```dotenv
LTX_VIDEO_API_URL=https://your-tunnel.ngrok-free.app
LTX_VIDEO_API_TOKEN=shared-secret
USE_MOCK_VIDEO=false
```

5. Restart `backend` and `worker`, then render.

---

## 15. Testing and validation

- **71 backend tests** pass locally and inside Docker.
- Coverage includes: auth/project APIs, audio validation, document extraction,
  knowledge chunking/BM25/citations, storyboard schema/normalisation, prompt wrapping,
  timeline normalisation, slide/overlay rendering, and end-to-end mock composition.
- **Fake LTX worker tests** verify styled prompts, negative prompts, stable seeds,
  retries, overlay burn-in, concatenation, and audio muxing.
- **Failure injection** verifies HTTP 500 → retry → static-slide fallback, and a dead
  tunnel → all-static render with no crash.
- **FFprobe assertions** confirm one video stream, one audio stream, correct duration,
  and no end gap.
- Frontend `npm run build` passes.
- Docker validation confirms FFmpeg 7.1.5, ffprobe, DejaVu fonts, and a valid 12 s
  3-scene mock render inside the container.

---

## 16. Methodologies in one page

| Methodology | Where | Why |
| --- | --- | --- |
| **Multimodal LLM transcription** | `transcription.py` | Better punctuation/context than plain ASR; free tier |
| **Schema-constrained generation** | `ai_analysis.py` | Reliable JSON storyboards |
| **Transcript-synced beat segmentation** | `ai_analysis.py` | Visuals follow what is being said |
| **Retrieval-augmented generation (BM25)** | `knowledge.py` | Grounded, citable content with zero external services |
| **Citation labelling (`K#`/`W#`)** | `knowledge.py`, storyboard prompt | Auditable sources, no hallucinated links |
| **Separation of concerns: visuals vs text** | LTX + Pillow | Diffusion cannot render reliable typography |
| **Latent diffusion video (LTX-Video)** | Colab worker | Cheap, self-hosted stylistic motion |
| **Deterministic slide synthesis** | `static_slides.py` | Predictable, sharp, offline fallback |
| **Graceful degradation** | client/composer | A down GPU never breaks a render |
| **Sequential GPU scheduling** | client + worker lock | Avoids T4 OOM |
| **Exact-duration editing** | composer | Visuals match the teacher's speech |
| **Audio-first compositing** | composer | Preserve the original recording bit-for-bit in intent |
| **Procedural animation** | legacy renderer | Fully offline presenter motion and lip-sync |
| **Lazy media decoding** | `broll.py` | B-roll without loading whole videos into RAM |
| **Asynchronous job queue** | Celery + Redis | Long renders never block HTTP |
| **Ownership-scoped storage** | routers/storage | Multi-user isolation |
| **Containerised deployment** | Docker Compose | Reproducible stack |

---

## 17. Design decisions and trade-offs

1. **No paid video API.** Veo/Gemini video credits are not available to the API key;
   self-hosted LTX on a free T4 replaces that dependency.
2. **Text is code-rendered.** This is the single biggest quality decision: no garbled
   formulas, no misspelled titles, and text is editable without re-running diffusion.
3. **Two renderers instead of one.** LTX looks better; the legacy renderer always
   works. Keeping both costs maintenance but guarantees a working demo.
4. **BM25 over embeddings.** Avoids another paid API and keeps the knowledge base
   inspectable; quality is adequate for lecture-sized corpora.
5. **Sequential LTX calls.** Slower, but stable on 16 GB. Parallelism can be revisited
   on A100/L4.
6. **Original audio only.** No TTS, no re-encoding artefacts beyond AAC, and the
   teacher's delivery is preserved.
7. **Flow is semi-automatic by design.** Google Flow is a consumer product; its UI
   output is imported manually rather than scraped.

---

## 18. Known limitations

- **Real LTX inference has not been executed on this development machine** (no NVIDIA
  GPU). The worker is implemented and smoke-tested structurally; the first Colab run
  should call `/warmup` and one `/generate`, and lower `LTX_VIDEO_NUM_FRAMES` to
  97/65 if it OOMs.
- The LTX composer does **not** currently use uploaded character images, B-roll, or the
  Flow assets; those belong to the legacy renderer.
- The Colab tunnel URL changes on every restart and must be updated in `.env`.
- Colab sessions are ephemeral; long jobs can be interrupted by disconnects.
- Free-tier Gemini quotas can throttle transcription/storyboard generation.
- Knowledge retrieval is lexical (BM25), not semantic; paraphrased queries may rank
  lower than embedding search would.
- Rhubarb lip-sync is absent by default; the legacy renderer falls back to word
  timings with energy gating.
- Output is 720p; 1080p would require more VRAM/time for LTX and more CPU for the
  legacy renderer.
- Rendering is single-project per worker concurrency slot; heavy parallel use needs
  more workers/GPUs.

---

## 19. Roadmap (natural next steps)

1. Validate the Colab worker on a real T4 (`/warmup` + one clip) and tune frames/steps.
2. Add `image-to-video` conditioning so the uploaded presenter/style image influences
   LTX output.
3. Composite Flow B-roll and character poses into the LTX path, not just the legacy
   path.
4. Add a storyboard editor (drag timings, edit overlay text) in the UI.
5. Optional semantic retrieval (local embeddings) behind the existing BM25 interface.
6. Export presets (720p/1080p, vertical shorts, per-scene clips).
7. Background music bed with ducking, mixed under the original audio.
8. Persist a render cache keyed by scene hash to avoid regenerating unchanged beats.
9. Multi-language transcripts/subtitles and burned-in captions.
10. Horizontal scaling: dedicated GPU worker pool + per-scene job fan-out.

---

## 20. One-paragraph summary

EduMotion AI is a full-stack, self-hosted system that converts a recorded lecture into
an animated, cited teaching video. It transcribes with Gemini (or Whisper), grounds the
storyboard in an uploaded document knowledge base using BM25 with `K#`/`W#` citations,
and asks Gemini for a transcript-synced scene timeline that separates **what to draw**
(`visual_prompt`) from **what to write** (`slide_overlay_text`). Silent visual clips are
generated by a self-hosted LTX-Video service on a Colab T4, then trimmed, overlaid with
crisp deterministic Pillow text, concatenated, and muxed with the original audio as the
sole soundtrack. When the GPU worker or Gemini is unavailable, the system degrades
gracefully to deterministic slides and, when no LTX URL is configured, to a fully
offline procedural presenter renderer. Everything runs behind JWT auth, PostgreSQL,
Redis, and Celery in Docker, with a React frontend and a 71-test backend suite.

---

*Document generated for the EduMotion AI G333 repository. See `README.md`,
`colab_worker/README.md`, and `backend/tests/` for operational detail and verification.*
