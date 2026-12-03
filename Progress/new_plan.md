# EduMotion AI — Visual Generation Upgrade Plan

> **Purpose:** Give OpenCode an implementation plan for upgrading the existing EduMotion AI G333 repository from slide/presenter-like lecture videos to polished, cinematic, educational videos with generative visuals and purposeful animation.
>
> **Implementation mode:** Treat this document as an execution plan. Inspect the repository first, make sound engineering decisions autonomously, implement the complete upgrade, run the available tests/builds, and document anything that genuinely cannot be completed because of external compute, credentials, or service availability. Do not stop for routine approval questions.

---

## 1. Product outcome

EduMotion AI must convert a teacher's recorded lecture into a visually engaging educational video that feels like a professionally edited explainer/documentary—not a slideshow with subtitles and not a talking-avatar video.

The output should combine:

- Cinematic AI-generated video shots for concepts that benefit from realistic or stylised moving footage.
- AI-generated still images with deliberate camera movement, parallax, depth, pans, zooms, and transitions.
- Purpose-built animated diagrams, timelines, maps, charts, process flows, scientific/technical illustrations, and other explanatory motion graphics.
- Carefully typeset titles, labels, formulas, captions, and citations rendered deterministically by code.
- The lecturer's **original uploaded audio** as the sole narration track.

### Fixed product decisions

| Decision | Required choice |
|---|---|
| Visual direction | **Hybrid**: generative cinematic shots + animated images + programmatic motion graphics |
| Budget | **Free-first**; no mandatory paid generation API |
| Presenter/avatar | **Absent by default and in the primary output** |
| Audio | Preserve the uploaded original audio; do not generate replacement speech or TTS |
| Initial output | 16:9, 1280×720, 24 or 30 fps; use a consistent project-wide frame rate |
| Lecture duration | Preserve the existing maximum of 10 minutes |
| Rendering | Background jobs via the existing Celery/Redis architecture |
| Reliability | A failed/unavailable generative engine must not corrupt the job or silently produce a fake “AI video” |
| Text | Never rely on diffusion models to render readable text; overlay text using deterministic rendering |

The visual style should be configurable internally and designed for a coherent premium educational film aesthetic: cinematic lighting, meaningful composition, controlled colour palette, intentional camera language, smooth transitions, and no random visual changes between adjacent scenes.

---

## 2. Understand and preserve the existing system

The current project is already a full-stack application. **Extend it; do not rewrite it.**

The existing architecture described in `Project_Summary(1).md` includes:

- FastAPI, JWT authentication, async SQLAlchemy and PostgreSQL.
- Redis + Celery for asynchronous processing.
- React + TypeScript + Vite frontend.
- Docker Compose.
- Audio validation and transcription using Gemini with Whisper fallback.
- Document extraction for PDF, PPTX, DOCX, TXT and MD.
- BM25 knowledge retrieval and `K#` / `W#` citations.
- Gemini storyboard generation and timeline normalisation.
- A Colab-hosted FastAPI LTX-Video worker.
- FFmpeg-based scene composition, original-audio muxing and FFprobe validation.
- Existing deterministic Pillow slides and a legacy procedural presenter renderer.
- Existing Flow prompt/import functionality and B-roll asset support.

### Existing important files to inspect before editing

At minimum, inspect the real current versions of:

- `backend/app/ai_analysis.py`
- `backend/app/models.py`
- `backend/app/schemas.py`
- `backend/app/config.py`
- `backend/app/storage.py`
- `backend/app/animation/ltx_client.py`
- `backend/app/animation/ltx_composer.py`
- `backend/app/animation/static_slides.py`
- `backend/app/animation/broll.py`
- `backend/app/rendering/renderer.py`
- `backend/app/tasks/pipeline.py`
- Relevant routers and Alembic migrations
- `colab_worker/ltx_server.py`, notebook, requirements and README
- Frontend project creation, project detail, storyboard, render status and output components
- Existing backend tests and frontend build scripts
- `.env.example`, `docker-compose.yml`, and `README.md`

Do not assume that paths or class names in this plan exactly match the current repository. Map this design onto the actual code.

### Preserve these existing behaviours

1. Authentication, user/project ownership and upload security.
2. Existing audio validation, transcription and timestamped transcript.
3. Document ingestion, BM25 retrieval and citations.
4. Storyboard timing normalisation and transcript alignment.
5. Render status/progress and asynchronous API behaviour.
6. Original audio remains the final soundtrack.
7. Output validation with FFprobe.
8. Graceful failure handling and usable local development without a GPU.
9. Existing project records and uploaded assets remain compatible.
10. Existing tests should continue to pass unless a test is intentionally updated for a documented behaviour change.

Do not delete the legacy renderer or existing features just because the primary output no longer uses a presenter. Keep legacy code available only where it remains useful for compatibility, optional fallback, or existing projects. The new primary visual mode must not unexpectedly show an avatar or presenter.

---

## 3. Target architecture

Introduce a visual-generation layer between storyboard creation and final rendering.

```text
Audio + optional reference documents
                |
                v
       Existing processing pipeline
                |
                v
 Transcript + grounded storyboard
                |
                v
       VISUAL DIRECTOR (new)
  - classify the teaching beat
  - choose visual treatment
  - write visual/camera/style prompts
  - enforce continuity and timing
                |
                v
       SCENE PLANNER (new)
  - split scenes into visual shots
  - allocate shot duration
  - decide generation engine
  - define overlays and transitions
                |
                v
       VISUAL PROVIDERS (new abstraction)
  +----------------+------------------+------------------+
  | Video provider | Image provider   | Motion provider  |
  | LTX if usable  | ComfyUI/workflow | Manim/SVG/Pillow |
  +----------------+------------------+------------------+
                |
                v
      Generated scene assets
                |
                v
     Scene validation + fallback
                |
                v
      FFmpeg timeline compositor
  - exact timing
  - image/video motion
  - overlays/captions/citations
  - transitions/colour consistency
                |
                v
      Mux original audio + validate
                |
                v
             Final MP4
```

### Core design principle

The storyboard decides **what the viewer should see and learn**. A separate visual director decides **how to depict it**. Providers implement **how to generate/render it**. The compositor handles **timing, typography, transitions and final audio**.

Do not mix all these responsibilities into one large rendering function.

---

## 4. Visual Director and scene planning

Create a dedicated visual-director module (adapt the exact location to the repository, for example `backend/app/visual_engine/`).

Responsibilities:

1. Read the existing transcript-synced storyboard and retrieved knowledge context.
2. Understand the educational concept and intended learning outcome for each beat.
3. Choose the most useful visual treatment—not every scene should be a video-generation request.
4. Create a coherent visual language across the full lecture.
5. Generate detailed prompts that describe visual content, composition, lighting, camera movement, motion and mood.
6. Keep visual prompts free of words, labels, captions, equations and watermarks.
7. Keep factual text, formulas, citations and labels in deterministic overlay fields.
8. Respect the original scene timing and transcript references.
9. Avoid repetitive shots and generic stock-footage-like imagery.
10. Avoid inventing facts or visual details that contradict the lecture or its source documents.

### Proposed scene visual types

Use a validated enum or equivalent:

- `cinematic_video` — generated moving shot; use selectively for high-value visual moments.
- `animated_image` — generated still image with controlled motion, depth/parallax or camera movement.
- `motion_graphic` — programmatic animation for concepts, processes, data and relationships.
- `diagram` — structured explanatory diagram with animated reveals.
- `chart` — chart or data visualisation with animated construction.
- `timeline` — historical, chronological or step-by-step sequence.
- `map` — geographic/spatial explanation when relevant.
- `existing_broll` — use an uploaded/imported clip when suitable and licensed/owned.
- `minimal_title` — restrained title/section card; use sparingly.

Do not make every scene a cinematic video. Select the treatment based on educational value, visual variety, render time and available compute.

### Proposed storyboard fields

Extend the existing scene schema without removing current fields. Fields may be renamed/adapted to fit the codebase, but preserve backwards compatibility for old storyboard JSON.

```json
{
  "scene_id": "stable-scene-id",
  "start_time": 0.0,
  "end_time": 6.0,
  "transcript_ref": "The exact spoken beat this scene supports",
  "title": "Scene heading",
  "explanation": "What this scene teaches",
  "visual_type": "cinematic_video",
  "visual_prompt": "Detailed description of the image/video content; no text",
  "reference_image_prompt": "Prompt for a consistent source image when needed",
  "animation_prompt": "How the image or elements should move",
  "camera": {
    "shot_type": "wide|medium|close_up|macro|aerial|top_down",
    "movement": "slow_push_in|pull_out|pan_left|pan_right|tilt|orbit|tracking|static",
    "angle": "eye_level|low_angle|high_angle|top_down"
  },
  "style": {
    "visual_treatment": "cinematic_documentary",
    "lighting": "soft_directional",
    "palette": ["#..."],
    "mood": "focused"
  },
  "overlay_elements": [],
  "slide_overlay_text": [],
  "sources": [],
  "transition": "cut|dissolve|match_cut|wipe|fade",
  "render_config": {
    "provider": "auto",
    "seed": 12345,
    "priority": "normal"
  }
}
```

This is an illustrative contract, not a reason to blindly replace the existing schema. Reuse existing fields such as `scene_id`, `start_time`, `end_time`, `transcript_ref`, `visual_prompt`, `slide_overlay_text`, `visual_elements`, `sources` and transition metadata. Add only fields needed by the implementation.

### Visual planning rules

- Scene duration must remain aligned to the existing transcript timeline.
- Split long spoken beats into multiple shots only when it improves the story; retain a link to the parent scene.
- Prefer a new shot when the concept changes, not merely because a fixed number of seconds elapsed.
- Use cinematic video selectively; avoid spending scarce GPU time on simple diagrams.
- Maintain consistent palette, lighting, lens/camera language and recurring visual motifs across a lecture.
- Use shot variety: wide establishing shot, medium explanatory shot, close-up detail, overhead/tabletop shot, macro detail, tracking shot, aerial shot—only when relevant.
- Never add a presenter/avatar unless a future explicit user setting requests it. Default is no presenter.
- Ensure visual prompts describe one coherent shot and avoid asking video models to render text.
- Do not fabricate historical/scientific evidence, labels, charts or numerical values.

---

## 5. Provider abstraction

Create a provider interface so the rest of the system does not depend directly on LTX, ComfyUI or any one rendering tool.

Example conceptual interface:

```python
class VisualProvider:
    async def health_check(self) -> ProviderHealth:
        ...

    async def generate(self, request: SceneGenerationRequest) -> GeneratedAsset:
        ...
```

Use the project's existing conventions and type system. A provider should report:

- Provider name and capability.
- Health/readiness.
- Supported visual types and output formats.
- Configured resolution/duration limits.
- Generation result path/metadata.
- Structured errors and retryability.
- Whether output is genuinely generated or a deterministic fallback.

### Provider implementations

#### A. LTX video provider

- Keep and improve the current LTX client/Colab worker integration.
- Treat the current LTX-Video v0.9-based worker as an experimental/legacy provider until a real GPU smoke test succeeds.
- Preserve health check, warmup, API-key protection, retries, stable seeds, output validation and cleanup.
- Keep GPU requests serial by default to avoid T4 out-of-memory failures.
- Add clear capability/health reporting.
- Support the existing text-to-video request initially.
- Add image-to-video conditioning only if the actual model/pipeline version supports it and it can be tested.
- Do not upgrade to a model that cannot run on the available GPU just because it is newer.
- Do not claim real generative video was produced if the worker was unavailable and a fallback was used.

**Important compute constraint:** the current development setup has no local NVIDIA GPU and the intended free GPU path is a Colab T4 (~16 GB VRAM). Newer LTX-2.5 requirements are beyond a T4, so do not make LTX-2.5 a mandatory dependency. Keep model selection configurable and capability-aware.

#### B. Image-generation provider

Add an optional ComfyUI-compatible provider/workflow integration for image generation.

- Use ComfyUI's workflow/API model where practical.
- Keep workflows as versioned files in the repository, with documented model requirements and licenses.
- Configure endpoint and credentials via environment variables.
- Support image prompt, negative prompt, aspect ratio/resolution, seed and output retrieval.
- Verify returned image files and dimensions.
- If ComfyUI is not configured or unavailable, use an honest deterministic visual fallback—not a fabricated generated image.
- Do not bundle large model weights in Git.
- Document where the user must obtain model weights and check their licenses.

The system must still run locally without ComfyUI.

#### C. Programmatic motion graphics provider

Implement a reliable, GPU-free visual engine for educational animations.

Preferred tools:

- **Manim Community** for mathematical, scientific and technical explanations.
- **SVG/Pillow + FFmpeg** for diagrams, flowcharts, timelines, labels, charts and lightweight kinetic graphics.
- Use existing Pillow and FFmpeg infrastructure wherever possible.

Requirements:

- Text, equations and labels must be crisp and correct.
- Animate elements in a meaningful sequence: draw/reveal, highlight, connect, transform, compare, zoom and focus.
- Use reusable templates and a consistent design system.
- Avoid generic static slides. A motion graphic should have visible purposeful movement.
- If Manim is unavailable, the SVG/Pillow engine must still cover core diagrams and charts.
- Keep Manim optional if its installation would make the standard Docker stack too heavy; expose a clear capability flag and documented installation.

#### D. Animated-image renderer

For generated still images or imported still assets:

- Use FFmpeg filters or an equivalent deterministic implementation for slow push-ins, pull-outs, pans, crops and fades.
- Where feasible, support foreground/background separation and parallax, but do not make depth estimation a hard requirement.
- Avoid a simple identical Ken Burns zoom on every scene; vary movement according to the scene plan.
- Maintain correct aspect ratio and avoid stretching.
- Make the movement smooth and deterministic.

---

## 6. Cinematic visual quality

The visual director and compositor must work together to create a coherent film-like output.

### Visual direction

Use a premium educational documentary/explainer style:

- Cinematic composition and intentional framing.
- Controlled contrast and lighting.
- Consistent colour palette and colour treatment.
- Natural-looking motion; no jittery or random transitions.
- Depth and scale where useful.
- A deliberate mix of wide, medium and close-up shots.
- Visual metaphors only when they clarify the actual concept.
- No gratuitous visual effects, excessive particles, random camera movement or unrelated stock visuals.

### Scene continuity

- Maintain a lecture-level style profile that is shared across scenes.
- Pass the same style profile to every provider.
- Reuse a scene's reference image/seed or visual references where supported.
- Keep recurring objects/characters visually consistent if they are part of the lesson.
- Ensure adjacent scenes do not abruptly change visual style without an editorial reason.
- Use match cuts, dissolves and other transitions only when they make sense.

### Typography and captions

- Keep diffusion prompts free of text.
- Render titles, captions, formulas, labels, citations and diagrams using code.
- Captions must be transcript-synchronised if enabled.
- Use a restrained typographic hierarchy and safe margins.
- Avoid covering important generated visual content.
- Do not burn a full slide of bullets over every cinematic shot.
- Show only short, useful labels or key phrases; the original audio carries the detailed explanation.

---

## 7. Scene compositor and final rendering

Refactor/extend the current `ltx_composer.py` and renderer architecture into a provider-independent compositor.

Responsibilities:

1. Receive a normalised scene timeline and generated assets.
2. Validate each asset before composition.
3. Trim/loop/crop to exact scene duration without introducing audio.
4. Animate still images with planned camera movement.
5. Render programmatic animations to video.
6. Add deterministic titles, captions, labels, citations and equations.
7. Apply planned transitions.
8. Normalise frame rate, resolution, pixel format, aspect ratio and codecs.
9. Concatenate scenes in timeline order.
10. Mux the original uploaded audio as the sole audio track.
11. Validate duration, streams, dimensions, frame rate and audio presence with FFprobe.
12. Clean temporary files safely.

### Audio is a hard invariant

- Do not use TTS.
- Do not generate replacement narration.
- Do not add background music in this upgrade.
- Do not change the spoken content.
- The final audio must come from the uploaded source file.
- Preserve the existing audio handling and duration guarantees.
- If the final video has no audio or has a timing gap, fail validation rather than marking the project completed.

### Fallback policy

A fallback must be visually intentional and must be identified in render metadata.

| Failure | Required behaviour |
|---|---|
| Video provider unavailable | Use a generated still + animated camera movement if available |
| Image provider unavailable | Use programmatic diagrams/motion graphics when the scene can be represented accurately |
| Manim unavailable | Use SVG/Pillow motion graphics |
| All generation providers unavailable | Use a polished deterministic motion-graphic treatment; do not revert to presenter mode |
| Invalid generated file | Reject it, retry within limits, then use the appropriate fallback |
| Colab tunnel unreachable | Stop repeated futile calls for that render and continue with non-GPU providers |
| FFmpeg composition/mux failure | Mark the render failed with a clear error; do not publish a broken output |

Do not disguise fallback output as AI-generated video. Persist which provider actually produced each scene and whether fallback was used.

---

## 8. Render orchestration, queues and caching

Keep long-running work in Celery.

Suggested stages (adapt to existing task chain):

1. Validate audio.
2. Transcribe.
3. Extract/index documents.
4. Retrieve grounded context.
5. Generate/normalise educational storyboard.
6. Generate lecture-level visual style profile.
7. Plan scene visuals and shot list.
8. Generate assets by provider.
9. Validate assets and apply per-scene fallbacks.
10. Render motion graphics and animated stills.
11. Compose the scene timeline.
12. Mux original audio.
13. Validate final output.
14. Mark project complete and publish output metadata.

### Queue strategy

- Keep normal lecture processing separate from GPU-heavy work if the existing Celery setup supports it cleanly.
- GPU queue concurrency must default to **1** for the Colab T4.
- CPU rendering may use a separate queue/concurrency setting.
- Do not parallelise GPU requests on a T4.
- Ensure task retries are bounded and idempotent.
- Do not block FastAPI request handlers with rendering.

### Caching

Add scene-level caching so a changed caption, transition or overlay does not regenerate an unchanged AI asset.

A stable cache key should include all generation-affecting inputs:

- Normalised visual prompt.
- Visual type and provider/model identity.
- Provider/model version.
- Seed.
- Resolution, frame count/duration and relevant generation settings.
- Style profile/version.
- Reference image hash, if applicable.

Do **not** include overlay text or transition settings in the AI-asset cache key unless they affect the generated asset itself.

Cache metadata should record:

- Cache key.
- Provider/model.
- Prompt and generation settings.
- Asset path and checksum.
- Creation timestamp.
- Whether the asset was generated or a fallback.
- Failure/retry information where useful.

Reuse the existing storage conventions and database design where practical. Add an Alembic migration only if persistent metadata genuinely requires it. Do not store generated binary files in PostgreSQL.

---

## 9. API, database and compatibility

- Extend existing project/storyboard/render APIs instead of creating duplicate APIs.
- Keep existing API response fields compatible where possible.
- Add provider health/capability information to an appropriate health/status endpoint.
- Expose scene-level generation status and fallback metadata to the frontend.
- Add a way to regenerate a single scene without rerunning transcription, retrieval or the full storyboard.
- Re-rendering should reuse transcript, knowledge index and storyboard unless the user explicitly regenerates them.
- Validate user-supplied scene edits and provider settings.
- Keep ownership checks on every new endpoint.
- Do not expose internal filesystem paths or secrets in API responses.
- Use Alembic for schema changes; do not manually mutate the database schema.
- Add backwards-compatible defaults when reading old scene JSON that does not contain the new fields.

---

## 10. Frontend changes

Keep the current React/TypeScript design and component conventions. Implement a clear user experience for the new visual pipeline.

### Project creation/settings

- Default visual mode: **Hybrid cinematic + motion graphics**.
- Presenter/avatar: disabled/absent by default.
- Do not require the user to configure a GPU provider to create a project.
- Clearly show which generation services are connected/available.
- Keep advanced provider settings out of the normal user path.

### Storyboard/scene editor

Show, for each scene:

- Time range.
- Transcript reference.
- Scene title and explanation.
- Visual type.
- Visual prompt / shot description.
- Planned camera movement.
- Generated preview.
- Provider and generation/fallback status.
- Citations.
- Regenerate scene action.

Allow editing of safe fields such as visual prompt, visual type, overlay text and transition. Validate edits and preserve transcript timing unless the user intentionally changes it.

### Render progress

Show meaningful pipeline stages, for example:

- Understanding lecture.
- Planning visuals.
- Generating cinematic shots.
- Creating motion graphics.
- Composing scenes.
- Synchronising original audio.
- Validating final video.

Do not show a generic “AI generating” status for a stage that is actually a fallback.

### Output preview

- Provide a video player for the final MP4.
- Show the scene list/timeline and scene-level preview assets where supported.
- Display a clear warning/indicator when one or more scenes used fallback visuals.
- Do not label a deterministic fallback as a generated cinematic shot.
- Preserve existing download/output behaviour.

The interface should remain usable on the current desktop-oriented layout and not introduce a large UI framework unnecessarily.

---

## 11. Dependencies, licensing and free-tier constraints

Use a free-first approach and keep optional services optional.

| Tool | Intended role | Integration rule |
|---|---|---|
| FFmpeg / FFprobe | Composition, encoding, validation, image motion | Required; preserve existing integration |
| Manim Community | Technical/scientific animations | Optional capability; MIT-licensed project |
| SVG / Pillow | Deterministic diagrams and overlays | Use existing stack where possible |
| ComfyUI | Optional image generation | Self-hosted/optional; document model setup and licenses |
| Existing LTX worker | Optional cinematic video generation | Experimental until real T4 smoke-tested |
| Google Flow | Optional manually imported assets | Keep manual import; do not scrape or automate its UI |

Rules:

- No mandatory paid APIs or paid model endpoints.
- Do not assume free GPU compute is always available.
- Do not silently fall back to a paid service.
- Do not download model weights automatically during normal Docker build.
- Do not commit large checkpoints, generated videos or secrets.
- Pin compatible dependencies and document model/provider licensing separately from code licensing.
- Add environment variables to `.env.example` with safe defaults and descriptions.
- The application must start and run its deterministic rendering path without GPU credentials.
- The app must communicate when a provider is not configured rather than pretending it is ready.

---

## 12. Configuration

Follow existing naming conventions. Add only settings that are actually used.

Potential settings (adapt names as appropriate):

```dotenv
# Visual pipeline
VISUAL_PIPELINE_MODE=hybrid
DEFAULT_PRESENTER_ENABLED=false
VISUAL_PROVIDER_ORDER=ltx,comfyui,motion_graphics
VISUAL_ASSET_CACHE_ENABLED=true

# LTX / Colab
LTX_VIDEO_API_URL=
LTX_VIDEO_API_TOKEN=
LTX_VIDEO_TIMEOUT=900
LTX_VIDEO_RETRIES=2
LTX_GPU_CONCURRENCY=1

# ComfyUI (optional)
COMFYUI_API_URL=
COMFYUI_API_TOKEN=
COMFYUI_WORKFLOW_PATH=

# Motion graphics
MANIM_ENABLED=false
MANIM_QUALITY=medium

# Output
VIDEO_WIDTH=1280
VIDEO_HEIGHT=720
VIDEO_FPS=30
```

Do not add duplicate variables if equivalent settings already exist. Ensure `.env.example`, config validation, Docker Compose and documentation agree.

---

## 13. Testing and quality assurance

The existing project summary reports 71 backend tests and a successful frontend build. First run the current test suite to establish the baseline. Preserve and extend it.

### Backend tests

Add tests for:

- Visual storyboard schema validation and backwards compatibility.
- Visual type classification and normalisation.
- Visual director output parsing and invalid model output recovery.
- Provider interface contract.
- Provider health checks and unavailable-provider handling.
- LTX request/response validation and bounded retries.
- ComfyUI workflow request/response handling using mocks.
- Motion-graphics output validity.
- Animated-image filter generation and aspect-ratio preservation.
- Scene cache hit/miss and cache-key correctness.
- Single-scene regeneration.
- GPU queue serialisation.
- Fallback metadata accuracy.
- Original audio remains the only audio track.
- FFprobe final output validation.
- Project ownership/security on new endpoints.

Do not make automated tests call real Gemini, ComfyUI or Colab. Mock external services.

### Integration tests

Create a small deterministic test lecture/audio fixture or reuse existing fixtures. Verify:

- A complete local render succeeds without GPU access.
- Every scene has a valid video segment.
- The final video has one video stream and one audio stream.
- The audio comes from the original upload.
- Output duration matches the audio within the project's defined tolerance.
- No scene is missing from the final timeline.
- Invalid provider output triggers the correct fallback.
- Re-rendering an unchanged scene uses its cached asset.
- Regenerating one scene does not re-run transcription/storyboard unnecessarily.

### Frontend checks

- TypeScript checks pass.
- `npm run build` passes.
- Scene status and fallback states render correctly.
- Empty/unconfigured provider states are clear.
- Old projects/storyboards still load.

### Real GPU smoke test

A real LTX test cannot be proven by mocked tests. Document and provide a reproducible Colab smoke-test procedure:

1. Start the worker on a compatible T4 runtime.
2. Call `/health`.
3. Call `/warmup`.
4. Generate one short, low-resolution clip.
5. Validate the returned MP4 using FFprobe.
6. Run one complete short lecture through the application.
7. Record the actual model, runtime, resolution, duration, generation time and any OOM/quality issues.

If no GPU session or credentials are available during implementation, finish all code and deterministic tests, then clearly mark the real GPU smoke test as **not executed**. Never claim it passed.

---

## 14. First visual benchmark

Build a benchmark mode or test fixture that renders a 30–60 second educational explanation of **three tiers of management**. Use this to judge whether the new visual direction is materially better than the current output.

Suggested sequence:

1. **Opening / establishing shot:** cinematic view of a modern corporate office or city skyline.
2. **Top management:** boardroom, executives reviewing strategy, close-up details of planning.
3. **Middle management:** department manager coordinating a team, operational dashboards or team discussion.
4. **Lower management:** supervisor guiding frontline operations in a factory/warehouse or relevant workplace.
5. **Concept summary:** animated organisational hierarchy diagram with clearly typeset labels and connecting lines.

Requirements:

- 16:9, 720p.
- Original narration audio synchronised throughout.
- No presenter/avatar.
- At least two genuinely generated video shots if a working provider and available compute permit.
- Remaining scenes may use generated stills with cinematic movement or programmatic motion graphics.
- If the GPU provider is unavailable, render the best honest deterministic version and report that generated video was not available.
- Avoid a sequence of five static slides.
- The hierarchy diagram must animate its structure/reveals; text must be code-rendered.
- Keep the visual style consistent across all scenes.

This benchmark is an acceptance test, not a hard-coded special case in production logic.

---

## 15. Suggested implementation order

Implement in this order to reduce integration risk.

### Phase 0 — Repository audit and baseline

- Inspect the actual repository and current branch.
- Run existing backend tests and frontend build.
- Identify existing schema, renderer, task and UI extension points.
- Record baseline results in the final implementation summary (do not create an implementation-status tracking file unless the repository already requires one).
- Do not rewrite working modules without a clear reason.

### Phase 1 — Visual contracts and provider abstraction

- Add visual types and backward-compatible scene schema extensions.
- Add provider request/result/health contracts.
- Add provider registry/factory and capability reporting.
- Keep existing LTX provider working through the abstraction.
- Add tests before integrating new engines.

### Phase 2 — Visual director and scene planner

- Add lecture-level style profile generation.
- Extend Gemini storyboard/visual planning with schema-constrained structured output.
- Add shot planning, camera language, visual type selection and continuity rules.
- Validate and normalise all model output.
- Preserve transcript timings, citations and current storyboard fields.

### Phase 3 — Deterministic motion graphics

- Implement reusable SVG/Pillow motion-graphic templates.
- Add Manim integration for suitable technical/scientific scenes if practical.
- Add animated-image movement with FFmpeg.
- Ensure the new deterministic renderer produces purposeful animation rather than static PPT-like slides.
- Make this path work on CPU-only local development.

### Phase 4 — Generative providers

- Harden the existing LTX provider and Colab worker.
- Add optional ComfyUI image-generation workflow support.
- Add provider health, timeout, retries, validation and fallback behaviour.
- Add real generation only when the configured provider is available.
- Keep model weights and provider setup outside Docker image builds.

### Phase 5 — Compositor, cache and orchestration

- Make scene composition provider-independent.
- Implement per-scene asset validation, caching and fallback metadata.
- Add single-scene regeneration.
- Add queue separation/serial GPU scheduling where appropriate.
- Preserve exact timeline and original audio.

### Phase 6 — Frontend

- Add hybrid/no-presenter defaults.
- Add storyboard visual details and per-scene regeneration.
- Add provider availability and accurate render progress.
- Add fallback visibility and final output preview.

### Phase 7 — End-to-end QA and documentation

- Run backend tests, integration tests, frontend checks and Docker validation.
- Run deterministic benchmark render.
- Perform real Colab smoke test if a suitable session is available.
- Update README, Colab worker README, `.env.example`, setup instructions and troubleshooting.
- Provide exact commands to run the system and configure optional providers.

---

## 16. Definition of done

The implementation is complete only when all applicable items below are satisfied:

- [ ] Existing full-stack application still starts and existing core functionality works.
- [ ] New hybrid visual pipeline is the default.
- [ ] Presenter/avatar is absent from the primary output.
- [ ] Storyboard scenes carry validated visual type, visual prompt, camera/motion and overlay metadata.
- [ ] Visual planning is grounded in the transcript and source material.
- [ ] CPU-only deterministic motion-graphics rendering works without external AI services.
- [ ] Still images can be rendered with planned camera movement.
- [ ] Generative video provider is integrated behind a provider interface.
- [ ] Optional image-generation provider is integrated or its exact implementation boundary and setup are documented if blocked by external model availability.
- [ ] All provider outputs are validated before composition.
- [ ] Fallbacks are visually intentional and accurately reported.
- [ ] Scene-level caching avoids unnecessary regeneration.
- [ ] A single scene can be regenerated without reprocessing the whole lecture.
- [ ] Final composition preserves transcript timing and original audio.
- [ ] FFprobe validates the final MP4.
- [ ] Frontend shows scene visual type, previews/status and fallback information.
- [ ] Backend tests pass.
- [ ] Frontend build/type checks pass.
- [ ] Docker/local CPU-only path is validated.
- [ ] Real GPU test status is reported honestly.
- [ ] Documentation and environment examples are updated.
- [ ] No secrets, model weights or generated media are committed.

---

## 17. Instructions to OpenCode

Act as the senior engineer responsible for delivering this upgrade.

1. **Start by inspecting the complete repository.** This plan describes the intended architecture, but the codebase is the source of truth for actual paths, dependencies and conventions.
2. Make a short internal implementation sequence, then execute it. Do not stop after producing another plan.
3. Make reasonable technical decisions autonomously. Ask a question only if a genuinely blocking decision cannot be inferred from the repository or this document.
4. Do not ask the user to approve every phase or routine file change.
5. Do not create `IMPLEMENTATION_STATUS.md` or other progress-tracking documents just to narrate your work.
6. Do not replace working application functionality with mock screens, hard-coded demo data, fake provider responses or placeholder buttons.
7. Do not claim a provider works unless its integration is implemented and its behaviour has been tested. Mock providers are permitted in automated tests only.
8. Do not make a paid API, paid model endpoint or paid GPU service mandatory.
9. Do not make a newer but hardware-incompatible model a required dependency.
10. Keep the standard local Docker path usable without GPU hardware or optional provider credentials.
11. Prefer small, coherent modules and typed contracts over a monolithic renderer.
12. Add or update tests as each subsystem is implemented; do not postpone all testing until the end.
13. Use migrations for database changes and preserve old project/storyboard compatibility.
14. Keep the original audio as the only narration/audio track.
15. Run the relevant tests and builds after changes. Fix failures caused by your changes.
16. If an external limitation prevents a real generation test, complete the remaining implementation and state exactly what was not tested, why, and how to test it.
17. Update user-facing documentation and `.env.example`.
18. At completion, provide a concise report containing:
    - Major files/modules changed.
    - Features actually implemented.
    - Commands executed and test/build results.
    - How to run locally.
    - How to configure and start optional providers.
    - Real GPU smoke-test result (passed, failed, or not executed).
    - Known limitations that remain.

**Final priority:** deliver a working, maintainable hybrid lecture-video system whose visual storytelling is substantially more cinematic and engaging than the current slide/presenter output, while preserving the educational accuracy, original narration, citations, and reliability of the existing application.
