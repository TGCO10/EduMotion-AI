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
    art_style: Literal["ghibli", "pixel", "anime", "none"] = "ghibli"
    character_asset_id: str = Field("", max_length=100)
    remove_background: bool = True
    mirror_character: bool = False
    mouth_x: float = Field(0.50, ge=0.05, le=0.95)
    mouth_y: float = Field(0.42, ge=0.05, le=0.95)
    mouth_width: float = Field(0.22, ge=0.05, le=0.60)
    mouth_height: float = Field(0.09, ge=0.02, le=0.30)


class KnowledgeConfig(BaseModel):
    """Project-level knowledge-base and web-research preferences."""
    web_research_enabled: bool = True
    max_web_sources: int = Field(6, ge=0, le=12)


class ProjectCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    description: Optional[str] = None
    avatar_config: Optional[AvatarConfig] = None
    knowledge_config: Optional[KnowledgeConfig] = None


class ProjectUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=500)
    description: Optional[str] = None
    avatar_config: Optional[AvatarConfig] = None
    knowledge_config: Optional[KnowledgeConfig] = None


class ProjectOut(BaseModel):
    id: str
    title: str
    description: Optional[str]
    avatar_config: Optional[AvatarConfig] = None
    knowledge_config: Optional[KnowledgeConfig] = None
    render_manifest: Optional[dict] = None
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
    pose: str = "default"
    width: Optional[int] = None
    height: Optional[int] = None
    is_primary: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


class CharacterImageUpdate(BaseModel):
    label: Optional[str] = Field(None, max_length=200)
    role: Optional[Literal["presenter", "supporting", "prop"]] = None
    pose: Optional[str] = Field(None, max_length=40)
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
    type: str                       # title / flowchart / timeline / chart / equation / ...
    content: str
    position: Optional[str] = None  # top / center / bottom / left / right
    detail: str = ""                # supporting explanation shown under the element
    reveal_at: float = Field(0.0, ge=0.0, le=1.0)  # fraction of the beat when it appears
    data: dict = Field(default_factory=dict)       # structured chart/timeline/flow data
    source: str = ""                # citation label, e.g. K2 or W1


class ScenePresenter(BaseModel):
    expression: str = "neutral"     # neutral / happy / thinking / excited / concerned
    gesture: str = "resting"        # resting / pointing / explaining / raising_hand / writing
    head_movement: str = "still"    # still / nod / shake / tilt
    camera: str = "medium"          # wide / medium / close / push / pull / pan_left / pan_right
    energy: str = "normal"          # calm / normal / energetic


class SceneCamera(BaseModel):
    shot_type: str = "medium"       # wide / medium / close_up / macro / aerial / top_down
    movement: str = "static"        # slow_push_in / pull_out / pan_left / pan_right / tilt / orbit / tracking / static
    angle: str = "eye_level"        # eye_level / low_angle / high_angle / top_down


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
    visual_prompt: str = ""         # text-free prompt for LTX-Video
    slide_overlay_text: str = ""    # crisp Pillow/FFmpeg text layer (formulas allowed)
    sources: List[str] = []         # citation labels used by this beat
    # ── Hybrid visual director contract (backwards-compatible defaults) ─────
    visual_type: str = ""           # cinematic_video / animated_image / motion_graphic / ...
    camera: SceneCamera = Field(default_factory=SceneCamera)
    animation_prompt: str = ""      # how the still/video should move
    reference_image_prompt: str = ""  # consistency image prompt when an image provider is used
    render_config: dict = Field(default_factory=dict)


class SourceRef(BaseModel):
    label: str
    title: str = ""
    url: str = ""
    kind: str = "document"          # document / web
    locator: str = ""


class StoryboardOut(BaseModel):
    id: str
    project_id: str
    version: int
    main_topic: Optional[str]
    scenes: Optional[List[Scene]]
    research_sources: Optional[List[SourceRef]] = None
    visual_style: Optional[dict] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class SceneUpdate(BaseModel):
    """Safe, user-editable visual fields. Transcript timing is preserved."""
    visual_prompt: Optional[str] = Field(None, max_length=900)
    visual_type: Optional[str] = Field(None, max_length=40)
    slide_overlay_text: Optional[str] = Field(None, max_length=500)
    scene_transition: Optional[str] = Field(None, max_length=20)
    animation_prompt: Optional[str] = Field(None, max_length=500)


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


# ── Visual providers ─────────────────────────────────────────────────────────

class ProviderHealthOut(BaseModel):
    name: str
    ready: bool
    configured: bool
    detail: str = ""
    capabilities: List[str] = []


class VisualProvidersOut(BaseModel):
    pipeline_mode: str
    order: List[str]
    providers: List[ProviderHealthOut] = []


# ── Knowledge base ────────────────────────────────────────────────────────────

class KnowledgeDocumentOut(BaseModel):
    id: str
    filename: str
    file_type: str
    file_size_bytes: Optional[int] = None
    has_text: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


class KnowledgeSourceOut(BaseModel):
    id: str
    source_type: str
    source_name: str
    source_url: Optional[str] = None
    locator: Optional[str] = None
    chunk_index: int = 0
    preview: str = ""
    created_at: datetime


class KnowledgeStatusOut(BaseModel):
    project_id: str
    document_count: int
    chunk_count: int
    web_source_count: int
    web_research_enabled: bool
    max_web_sources: int
    documents: List[KnowledgeDocumentOut] = []
    sources: List[KnowledgeSourceOut] = []


class ResearchRequest(BaseModel):
    topic: Optional[str] = Field(None, max_length=500)
    max_sources: Optional[int] = Field(None, ge=1, le=12)


class ResearchOut(BaseModel):
    summary: str = ""
    sources: List[SourceRef] = []


# ── Flow import ───────────────────────────────────────────────────────────────

class BrollClipOut(BaseModel):
    id: str
    project_id: str
    filename: str
    label: str
    purpose: str = "concept"       # intro / transition / concept
    start_time: float = 0.0
    duration: float = 4.0
    width: Optional[int] = None
    height: Optional[int] = None
    created_at: datetime


class BrollClipUpdate(BaseModel):
    label: Optional[str] = Field(None, max_length=200)
    purpose: Optional[Literal["intro", "transition", "concept"]] = None
    start_time: Optional[float] = Field(None, ge=0.0, le=3600.0)
    duration: Optional[float] = Field(None, ge=0.5, le=30.0)


class FlowCharacterPrompt(BaseModel):
    pose: str
    title: str
    prompt: str
    negative_prompt: str = ""


class FlowBrollShot(BaseModel):
    shot_id: str
    start_time: float
    duration: float
    title: str
    prompt: str
    reason: str = ""


class FlowPromptsOut(BaseModel):
    project_id: str
    art_style: str
    character_prompts: List[FlowCharacterPrompt] = []
    broll_shots: List[FlowBrollShot] = []
    instructions: List[str] = []
