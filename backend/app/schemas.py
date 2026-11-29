"""
Pydantic schemas (request / response) for EduMotion AI.
"""
from pydantic import BaseModel, EmailStr, Field
from typing import Literal, Optional, List, Any
from datetime import datetime


# ── Auth ──────────────────────────────────────────────────────────────────────

class UserRegister(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=100)
    password: str = Field(..., min_length=8)
    full_name: Optional[str] = None


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: str
    email: str
    username: str
    full_name: Optional[str]
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# ── Project ───────────────────────────────────────────────────────────────────

class AvatarConfig(BaseModel):
    """Presenter appearance, source image and motion, persisted per project."""

    style: Literal["teacher", "scientist", "mentor", "student"] = "teacher"
    skin_tone: str = Field("#F2C9A0", pattern=r"^#[0-9A-Fa-f]{6}$")
    hair_color: str = Field("#33251C", pattern=r"^#[0-9A-Fa-f]{6}$")
    shirt_color: str = Field("#2F6FED", pattern=r"^#[0-9A-Fa-f]{6}$")
    accent_color: str = Field("#FF6B35", pattern=r"^#[0-9A-Fa-f]{6}$")
    background_theme: Literal["classroom", "ocean", "sunset", "neutral"] = "classroom"
    motion: Literal["calm", "normal", "energetic"] = "normal"
    presenter_mode: Literal["auto", "image", "drawn"] = "auto"
    character_asset_id: str = Field("", max_length=100)
    remove_background: bool = True
    mirror_character: bool = False
    mouth_x: float = Field(0.50, ge=0.05, le=0.95)
    mouth_y: float = Field(0.42, ge=0.05, le=0.95)
    mouth_width: float = Field(0.22, ge=0.05, le=0.60)
    mouth_height: float = Field(0.09, ge=0.02, le=0.30)


class ProjectCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    description: Optional[str] = None
    avatar_config: Optional[AvatarConfig] = None


class ProjectUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=500)
    description: Optional[str] = None
    avatar_config: Optional[AvatarConfig] = None


class ProjectOut(BaseModel):
    id: str
    title: str
    description: Optional[str]
    avatar_config: Optional[AvatarConfig] = None
    status: str
    audio_filename: Optional[str]
    audio_duration_seconds: Optional[float]
    audio_codec: Optional[str]
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime]
    error_message: Optional[str]
    output_filename: Optional[str]
    output_duration_seconds: Optional[float]

    class Config:
        from_attributes = True


# ── Character image assets ────────────────────────────────────────────────────

class CharacterImageOut(BaseModel):
    id: str
    project_id: str
    filename: str
    label: str
    role: str
    width: Optional[int] = None
    height: Optional[int] = None
    is_primary: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


class CharacterImageUpdate(BaseModel):
    label: Optional[str] = Field(None, max_length=200)
    role: Optional[Literal["presenter", "supporting", "prop"]] = None
    is_primary: Optional[bool] = None


# ── Transcript ─────────────────────────────────────────────────────────────────

class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str
    confidence: Optional[float] = None


class TranscriptOut(BaseModel):
    id: str
    project_id: str
    full_text: Optional[str]
    language: Optional[str]
    segments: Optional[List[TranscriptSegment]]
    provider: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


# ── Storyboard ─────────────────────────────────────────────────────────────────

class VisualElement(BaseModel):
    type: str                       # title / label / diagram / equation / list / chart / character
    content: str
    position: Optional[str] = None  # top / center / bottom / left / right
    detail: str = ""                # supporting explanation shown under the element
    reveal_at: float = Field(0.0, ge=0.0, le=1.0)  # fraction of the beat when it appears


class ScenePresenter(BaseModel):
    expression: str = "neutral"     # neutral / happy / thinking / excited / concerned
    gesture: str = "resting"        # resting / pointing / explaining / raising_hand / writing
    head_movement: str = "still"    # still / nod / shake / tilt
    camera: str = "medium"          # wide / medium / close / push / pull / pan_left / pan_right
    energy: str = "normal"          # calm / normal / energetic


class Scene(BaseModel):
    """A timing beat on one continuous editorial timeline (legacy field name kept)."""
    scene_id: str
    start_time: float               # seconds
    end_time: float
    transcript_ref: str             # excerpt from transcript
    presenter: ScenePresenter
    visual_elements: List[VisualElement] = []
    animation_instructions: str = ""
    scene_transition: str = "dissolve"  # dissolve / continuous / cut / fade / wipe
    educational_emphasis: str = ""
    title: str = ""                 # chapter title shown on the board
    explanation: str = ""           # one or two sentences that explain the beat
    motion_intent: str = ""         # e.g. "lean in while the equation builds"


class StoryboardOut(BaseModel):
    id: str
    project_id: str
    version: int
    main_topic: Optional[str]
    scenes: Optional[List[Scene]]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ── Render ─────────────────────────────────────────────────────────────────────

class RenderJobOut(BaseModel):
    id: str
    project_id: str
    celery_task_id: Optional[str]
    status: str
    stage: Optional[str]
    attempt: int
    error_message: Optional[str]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True
