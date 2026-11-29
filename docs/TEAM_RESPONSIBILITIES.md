# EduMotion AI — Team Responsibilities

**GLA University — Group G333**

---

## Kartikey Varshney — Frontend Development

- React + TypeScript + Vite application
- RawBlock design system implementation (Tailwind CSS)
- All UI pages: Login, Register, Dashboard, New Project, Project Workspace
- API integration layer (`src/lib/api.ts`)
- Auth state management (Zustand + localStorage)
- File upload components with drag-and-drop and progress tracking
- Real-time processing status polling (5-second intervals)
- Storyboard scene explorer
- Video download integration

**Key files:**
- `frontend/src/pages/`
- `frontend/src/components/`
- `frontend/src/store/authStore.ts`
- `frontend/src/lib/api.ts`
- `frontend/tailwind.config.js`
- `frontend/src/index.css`

---

## Krishna Sharma — Backend Development

- FastAPI application setup and routing
- Authentication system (JWT, bcrypt password hashing)
- Database layer (SQLAlchemy async, PostgreSQL)
- Alembic migrations
- API endpoint implementation
- Security: ownership verification, path traversal protection, CORS
- Docker configuration
- Health endpoints

**Key files:**
- `backend/app/main.py`
- `backend/app/config.py`
- `backend/app/database.py`
- `backend/app/models.py`
- `backend/app/schemas.py`
- `backend/app/security.py`
- `backend/app/routers/`
- `backend/alembic/`
- `docker-compose.yml`

---

## Manas Gupta — AI Services

- Gemini API integration for storyboard generation
- Structured JSON output with Pydantic validation
- Prompt engineering for educational storyboard creation
- Scene segmentation and visual element generation
- Document context injection (PDF/PPTX → AI analysis)
- Error handling for malformed AI responses
- Storyboard regeneration feature

**Key files:**
- `backend/app/ai_analysis.py`
- `backend/app/transcription.py` (Gemini multimodal transcription)
- `backend/app/schemas.py` (storyboard schemas)

---

## Tarang Gupta — Audio Processing, Database and Task Management

- FFprobe audio validation (codec, duration, streams)
- FFmpeg audio conversion pipeline
- File upload handling and storage abstraction
- Celery task queue setup and configuration
- Full background processing pipeline
- Document extraction (PDF via PyMuPDF, PPTX via python-pptx)
- Database schema design and migrations
- Redis configuration
- Task retry policies and error handling

**Key files:**
- `backend/app/audio.py`
- `backend/app/document_extraction.py`
- `backend/app/storage.py`
- `backend/app/tasks/celery_app.py`
- `backend/app/tasks/pipeline.py`
- `backend/alembic/versions/`

---

## Vedansh Kumar — Animations and Rendering

- Doodle-style SVG teacher character design
- All presenter expressions, gestures, mouth shapes
- Explanatory board SVG visual engine
- Lip-sync integration (Rhubarb / energy-based fallback)
- FFmpeg video composition (presenter + board side-by-side)
- Original audio muxing and preservation
- Output validation with FFprobe
- cairosvg / Inkscape SVG→PNG rasterisation

**Key files:**
- `backend/app/animation/presenter.py`
- `backend/app/animation/board.py`
- `backend/app/lipsync.py`
- `backend/app/rendering/renderer.py`
