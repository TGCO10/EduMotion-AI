# EduMotion AI — Processing Pipeline

## Overview

When a user clicks **Start Processing**, the system dispatches a Celery background task that runs the complete pipeline. Each stage updates the project status and render job record in PostgreSQL, allowing the frontend to poll for real-time progress.

---

## Pipeline Stages

```
┌───────────────────────────────────────────────────────────────────┐
│                   run_full_pipeline (Celery task)                 │
├───────────────────────────────────────────────────────────────────┤
│                                                                   │
│  Stage 1: VALIDATE AUDIO                                         │
│  ┌─────────────────────────────────────────────┐                 │
│  │ FFprobe inspects the original audio file     │                 │
│  │ → Checks codec, duration, streams, readability│                │
│  │ → Rejects files with no audio stream          │                │
│  │ → Enforces 10-minute max duration             │                │
│  └─────────────────────────────────────────────┘                 │
│                         ↓                                         │
│  Stage 2: TRANSCRIBE                                             │
│  ┌─────────────────────────────────────────────┐                 │
│  │ Speech-to-text adapter:                       │                │
│  │   • Gemini multimodal (primary)               │                │
│  │   • Whisper (local fallback)                  │                │
│  │ → Full text transcript                        │                │
│  │ → Timestamped segments [{start, end, text}]   │                │
│  │ → Language detection                          │                │
│  │ → Stored in transcripts table                 │                │
│  └─────────────────────────────────────────────┘                 │
│                         ↓                                         │
│  Stage 3: EXTRACT DOCUMENTS (optional)                           │
│  ┌─────────────────────────────────────────────┐                 │
│  │ For each uploaded PDF/PPTX:                   │                │
│  │   • PyMuPDF for PDFs                          │                │
│  │   • python-pptx for PPTX                      │                │
│  │ → Extract headings, text, slide titles        │                │
│  │ → Store extracted_text in project_documents   │                │
│  │ → Build combined document context string      │                │
│  └─────────────────────────────────────────────┘                 │
│                         ↓                                         │
│  Stage 4: AI STORYBOARD GENERATION                               │
│  ┌─────────────────────────────────────────────┐                 │
│  │ Gemini AI analyses transcript + doc context   │                │
│  │ → Identifies main topic, subtopics            │                │
│  │ → Divides into logical scenes                 │                │
│  │ → Assigns presenter expression/gesture        │                │
│  │ → Specifies visual elements per scene         │                │
│  │ → Validates JSON via Pydantic StoryboardData  │                │
│  │ → Stored in storyboards table                 │                │
│  └─────────────────────────────────────────────┘                 │
│                         ↓                                         │
│  Stage 5: LIP-SYNC CUE GENERATION                               │
│  ┌─────────────────────────────────────────────┐                 │
│  │ Primary: Rhubarb Lip Sync binary              │                │
│  │ Fallback: FFmpeg energy-based detection       │                │
│  │ → List of {time, mouth_shape} cues            │                │
│  │ → Shapes: rest/open/mid/wide/pucker/teeth/    │                │
│  │   lips_together                               │                │
│  │ → Saved as processed/lipsync.json             │                │
│  └─────────────────────────────────────────────┘                 │
│                         ↓                                         │
│  Stage 6: PRESENTER ANIMATION                                    │
│  ┌─────────────────────────────────────────────┐                 │
│  │ For each scene:                               │                │
│  │   • Build doodle-style SVG teacher character  │                │
│  │   • Set expression, gesture, arm pose         │                │
│  │   • Embed lip-sync cues as data attributes    │                │
│  │   • Save presenter_{scene_id}.svg             │                │
│  └─────────────────────────────────────────────┘                 │
│                         ↓                                         │
│  Stage 7: BOARD ANIMATION                                        │
│  ┌─────────────────────────────────────────────┐                 │
│  │ For each scene:                               │                │
│  │   • Build explanatory board SVG               │                │
│  │   • Render titles, labels, equations,         │                │
│  │     diagrams, arrows, highlights, charts      │                │
│  │   • Educational emphasis in footer            │                │
│  │   • Save board_{scene_id}.svg                 │                │
│  └─────────────────────────────────────────────┘                 │
│                         ↓                                         │
│  Stage 8: VIDEO RENDERING (FFmpeg)                               │
│  ┌─────────────────────────────────────────────┐                 │
│  │ For each scene:                               │                │
│  │   1. Rasterise presenter SVG → PNG (cairosvg) │                │
│  │   2. Rasterise board SVG → PNG                │                │
│  │   3. Composite side-by-side (hstack)          │                │
│  │   4. Loop image at 30fps for scene duration   │                │
│  │                                               │                │
│  │ Concatenate all scene segments                │                │
│  │                                               │                │
│  │ Mux with ORIGINAL AUDIO:                      │                │
│  │   ffmpeg -i concat.mp4 -i original_audio      │                │
│  │          -map 0:v:0 -map 1:a:0                │                │
│  │          -c:a aac -shortest output.mp4        │                │
│  │                                               │                │
│  │ ⚠ The original recording is NEVER replaced   │                │
│  └─────────────────────────────────────────────┘                 │
│                         ↓                                         │
│  Stage 9: VALIDATE OUTPUT                                        │
│  ┌─────────────────────────────────────────────┐                 │
│  │ FFprobe checks the final MP4:                 │                │
│  │   • File exists                               │                │
│  │   • Has video stream                          │                │
│  │   • Has audio stream                          │                │
│  │   • Duration > 0                              │                │
│  └─────────────────────────────────────────────┘                 │
│                         ↓                                         │
│  Stage 10: MARK COMPLETE                                         │
│  ┌─────────────────────────────────────────────┐                 │
│  │ Update project.status = COMPLETED             │                │
│  │ Store output_filename, output_duration        │                │
│  │ Clear error_message                           │                │
│  │ Set completed_at timestamp                    │                │
│  └─────────────────────────────────────────────┘                 │
│                                                                   │
└───────────────────────────────────────────────────────────────────┘
```

---

## Error Handling

- Each stage wraps in try/except.
- On failure, the render job is marked `failed` with the error message.
- The project status is set to `FAILED`.
- Celery retries up to 2 times with a 30-second backoff.
- If all retries fail, the error is permanently recorded.
- Source assets (original audio, SVGs) are never deleted on failure.

---

## Status Flow

```
  pending → validating → transcribing → analysing →
  storyboarding → animating → rendering → completed
                                              │
                   ◄──────── failed ◄─────────┘
                                              │
                   ◄────── cancelled ◄────────┘
```

---

## Audio Preservation

The original audio file is:
1. Stored in `storage/projects/{id}/original/lecture_original.{ext}`
2. Never overwritten by any processing stage
3. Used directly as the FFmpeg audio input at composition time
4. The `-map 1:a:0` flag ensures only the original audio track appears in the output
5. The final MP4 is verified with FFprobe to confirm audio stream presence

**No TTS, voice cloning, or synthetic narration is ever generated.**

---

## Background Infrastructure

| Component | Technology | Purpose |
|-----------|-----------|---------|
| Task Queue | Redis | Celery broker & result backend |
| Workers | Celery | Execute pipeline stages |
| Database | PostgreSQL | Persist all state permanently |
| File Storage | Local filesystem | Store audio, SVGs, MP4 output |

Workers run as a separate process (`celery -A app.tasks.celery_app.celery_app worker`).
Job status is tracked in the `render_jobs` table, not in Redis.
