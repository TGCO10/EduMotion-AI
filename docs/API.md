# EduMotion AI — API Reference

**Base URL:** `/api/v1`

All endpoints return JSON. Protected endpoints require `Authorization: Bearer <token>` header.

---

## Health Check

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/api/health` | No | Service health check |

**Response:** `{"status": "ok", "service": "EduMotion AI"}`

---

## Authentication

### POST `/api/v1/auth/register`

Create a new user account.

**Request Body:**
```json
{
  "email": "teacher@example.com",
  "username": "drsmith",
  "password": "securepassword123",
  "full_name": "Dr. Jane Smith"
}
```

**Validation:**
- `email`: valid email format, unique
- `username`: 3–100 chars, unique
- `password`: min 8 chars
- `full_name`: optional

**Response (201):**
```json
{
  "id": "uuid",
  "email": "teacher@example.com",
  "username": "drsmith",
  "full_name": "Dr. Jane Smith",
  "is_active": true,
  "created_at": "2026-01-01T00:00:00"
}
```

**Errors:** `400` email/username taken

---

### POST `/api/v1/auth/login`

Authenticate and receive a JWT token.

**Request Body:**
```json
{
  "email": "teacher@example.com",
  "password": "securepassword123"
}
```

**Response (200):**
```json
{
  "access_token": "eyJ...",
  "token_type": "bearer"
}
```

**Errors:** `401` invalid credentials, `403` account disabled

---

### GET `/api/v1/auth/me`

Get the currently authenticated user's profile.

**Response (200):** Same as register response.

**Errors:** `401` invalid/expired token

---

## Projects

### POST `/api/v1/projects`

Create a new lecture project.

**Request Body:**
```json
{
  "title": "Introduction to Quantum Mechanics",
  "description": "Optional description"
}
```

**Response (201):** Full `ProjectOut` object with `status: "pending"`.

---

### GET `/api/v1/projects`

List all projects owned by the current user, ordered by creation date (newest first).

**Response (200):** Array of `ProjectOut` objects.

---

### GET `/api/v1/projects/{project_id}`

Get full details of a single project.

**Response (200):** `ProjectOut` object.

**Errors:** `404` not found, `403` not owner

---

### PATCH `/api/v1/projects/{project_id}`

Update project title and/or description.

**Request Body:**
```json
{
  "title": "Updated Title",
  "description": "Updated description"
}
```

**Response (200):** Updated `ProjectOut`.

---

### DELETE `/api/v1/projects/{project_id}`

Delete a project and all associated data.

**Response:** `204 No Content`

---

### POST `/api/v1/projects/{project_id}/process`

Start the full processing pipeline. Requires audio to be uploaded first.

**Response (202):**
```json
{
  "id": "uuid",
  "project_id": "uuid",
  "celery_task_id": "celery-task-id",
  "status": "queued",
  "stage": "queued",
  "attempt": 1,
  "created_at": "..."
}
```

**Errors:** `422` no audio uploaded, `409` already processing

---

### GET `/api/v1/projects/{project_id}/status`

Get the latest render job status.

**Response (200):** `RenderJobOut` object.

---

### GET `/api/v1/projects/{project_id}/transcript`

Get the transcript for a project (after transcription completes).

**Response (200):**
```json
{
  "id": "uuid",
  "project_id": "uuid",
  "full_text": "Hello everyone, today we...",
  "language": "en",
  "segments": [
    {"start": 0.0, "end": 3.5, "text": "Hello everyone", "confidence": 0.95}
  ],
  "provider": "gemini",
  "created_at": "..."
}
```

---

### GET `/api/v1/projects/{project_id}/storyboard`

Get the AI-generated editorial timeline. The stored field is still named `scenes`, but each item is a timing beat on one continuous shot rather than a hard-cut scene. The number of beats varies with the lecture.

**Response (200):**
```json
{
  "id": "uuid",
  "project_id": "uuid",
  "version": 1,
  "main_topic": "Quantum Mechanics",
  "scenes": [
    {
      "scene_id": "beat_1",
      "start_time": 0.0,
      "end_time": 30.0,
      "transcript_ref": "...",
      "title": "Wave and particle behaviour",
      "explanation": "Light behaves as both a wave and a stream of photons.",
      "motion_intent": "Presenter leans toward the board as the diagram builds.",
      "presenter": {
        "expression": "neutral", "gesture": "explaining",
        "head_movement": "tilt", "camera": "push", "energy": "normal"
      },
      "visual_elements": [
        {"type": "diagram", "content": "Light -> Photon -> Detector", "detail": "...", "reveal_at": 0.3}
      ],
      "animation_instructions": "Camera pushes in as the diagram builds.",
      "scene_transition": "dissolve",
      "educational_emphasis": "..."
    }
  ],
  "created_at": "...",
  "updated_at": "..."
}
```

---

### POST `/api/v1/projects/{project_id}/storyboard/regenerate`

Re-run AI timeline generation (requires a completed or failed project with existing transcript).

**Response (202):** `{"detail": "Storyboard regeneration queued."}`

---

## File Uploads

### POST `/api/v1/files/projects/{project_id}/audio`

Upload the lecture audio recording.

**Content-Type:** `multipart/form-data`

**Field:** `file` — audio file (WAV, MP3, M4A, AAC, OGG, FLAC)

**Constraints:**
- Max file size: 500 MB
- Max duration: 10 minutes (600 seconds)
- Must contain at least one audio stream

**Response (200):** Updated `ProjectOut` with audio metadata.

**Errors:** `422` unsupported format / validation failure, `413` file too large

---

### POST `/api/v1/files/projects/{project_id}/document`

Upload a supporting educational document.

**Content-Type:** `multipart/form-data`

**Field:** `file` — PDF or PPTX file

**Constraints:** Max 100 MB

**Response (201):**
```json
{
  "id": "uuid",
  "filename": "slides.pptx",
  "file_type": "pptx",
  "size_bytes": 1234567
}
```

---

### Character images

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/files/projects/{project_id}/characters` | List uploaded characters |
| POST | `/api/v1/files/projects/{project_id}/characters` | Upload PNG/JPG/WEBP character (multipart: `file`, optional `label`, `role`, `is_primary`) |
| PATCH | `/api/v1/files/projects/{project_id}/characters/{asset_id}` | Update `label`, `role` or `is_primary` |
| DELETE | `/api/v1/files/projects/{project_id}/characters/{asset_id}` | Remove a character |
| GET | `/api/v1/files/projects/{project_id}/characters/{asset_id}/image` | Fetch the image bytes for a thumbnail |

**CharacterImageOut:**
```json
{
  "id": "uuid",
  "project_id": "uuid",
  "filename": "professor.png",
  "label": "Professor Ada",
  "role": "presenter",
  "width": 260,
  "height": 360,
  "is_primary": true,
  "created_at": "..."
}
```

Constraints: max 25 MB and 20 megapixels per image. The first uploaded image becomes the presenter; additional characters can appear as supporting cameos. Save the project's `avatar_config` (`presenter_mode: image`, optional `character_asset_id`, mouth calibration fields) and use `POST /api/v1/projects/{project_id}/rerender` to apply changes without another Gemini request.

---

### GET `/api/v1/files/projects/{project_id}/output`

Download the final rendered MP4 video.

**Response:** Binary file download (`Content-Type: video/mp4`).

**Errors:** `404` output not yet available

---

## Object Schemas

### ProjectOut
| Field | Type | Description |
|-------|------|-------------|
| id | string (UUID) | Project ID |
| title | string | Lecture title |
| description | string? | Optional description |
| status | string | Processing status enum |
| audio_filename | string? | Uploaded audio filename |
| audio_duration_seconds | float? | Audio duration |
| audio_codec | string? | Audio codec name |
| created_at | datetime | Creation timestamp |
| updated_at | datetime | Last update |
| completed_at | datetime? | Completion timestamp |
| error_message | string? | Error details if failed |
| output_filename | string? | Output MP4 filename |
| output_duration_seconds | float? | Output video duration |

### Processing Status Values
`pending` → `validating` → `transcribing` → `analysing` → `storyboarding` → `animating` → `rendering` → `completed` | `failed` | `cancelled`
