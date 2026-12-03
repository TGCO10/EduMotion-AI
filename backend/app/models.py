"""
SQLAlchemy ORM models for EduMotion AI.
"""
import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Integer, Float, Boolean, DateTime, Text, JSON,
    ForeignKey, Enum as SAEnum
)
from sqlalchemy.orm import relationship
from .database import Base
import enum


def new_uuid():
    return str(uuid.uuid4())


class ProcessingStatus(str, enum.Enum):
    PENDING = "pending"
    VALIDATING = "validating"
    TRANSCRIBING = "transcribing"
    ANALYSING = "analysing"
    STORYBOARDING = "storyboarding"
    ANIMATING = "animating"
    RENDERING = "rendering"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=new_uuid)
    email = Column(String(255), unique=True, nullable=False, index=True)
    username = Column(String(100), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    projects = relationship("Project", back_populates="owner", cascade="all, delete-orphan")


class Project(Base):
    __tablename__ = "projects"

    id = Column(String(36), primary_key=True, default=new_uuid)
    owner_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    # Saved presenter appearance/motion settings (see app.animation.avatar).
    avatar_config = Column(JSON, nullable=True)
    # Knowledge-base behaviour (web research toggle, source limits).
    knowledge_config = Column(JSON, nullable=True)
    # Latest per-scene visual manifest (provider, fallback, cache) for the UI.
    render_manifest = Column(JSON, nullable=True)
    status = Column(
        SAEnum(ProcessingStatus, name="processingstatus", native_enum=False),
        default=ProcessingStatus.PENDING,
        nullable=False,
        index=True
    )
    # Audio metadata stored after validation
    audio_filename = Column(String(500), nullable=True)
    audio_duration_seconds = Column(Float, nullable=True)
    audio_codec = Column(String(100), nullable=True)
    audio_sample_rate = Column(Integer, nullable=True)
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    # Error info
    error_message = Column(Text, nullable=True)
    # Output
    output_filename = Column(String(500), nullable=True)
    output_duration_seconds = Column(Float, nullable=True)

    owner = relationship("User", back_populates="projects")
    documents = relationship("ProjectDocument", back_populates="project", cascade="all, delete-orphan")
    transcript = relationship("Transcript", back_populates="project", uselist=False, cascade="all, delete-orphan")
    storyboard = relationship("Storyboard", back_populates="project", uselist=False, cascade="all, delete-orphan")
    render_jobs = relationship("RenderJob", back_populates="project", cascade="all, delete-orphan")
    assets = relationship("ProjectAsset", back_populates="project", cascade="all, delete-orphan")
    knowledge_chunks = relationship("KnowledgeChunk", back_populates="project", cascade="all, delete-orphan")


class ProjectDocument(Base):
    __tablename__ = "project_documents"

    id = Column(String(36), primary_key=True, default=new_uuid)
    project_id = Column(String(36), ForeignKey("projects.id"), nullable=False, index=True)
    filename = Column(String(500), nullable=False)
    file_type = Column(String(50), nullable=False)  # pdf / pptx
    file_size_bytes = Column(Integer, nullable=True)
    extracted_text = Column(Text, nullable=True)
    extracted_metadata = Column(JSON, nullable=True)  # slide titles, headings, etc.
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    project = relationship("Project", back_populates="documents")


class Transcript(Base):
    __tablename__ = "transcripts"

    id = Column(String(36), primary_key=True, default=new_uuid)
    project_id = Column(String(36), ForeignKey("projects.id"), unique=True, nullable=False, index=True)
    full_text = Column(Text, nullable=True)
    language = Column(String(50), nullable=True)
    segments = Column(JSON, nullable=True)   # [{start, end, text, confidence}]
    provider = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    project = relationship("Project", back_populates="transcript")


class Storyboard(Base):
    __tablename__ = "storyboards"

    id = Column(String(36), primary_key=True, default=new_uuid)
    project_id = Column(String(36), ForeignKey("projects.id"), unique=True, nullable=False, index=True)
    version = Column(Integer, default=1, nullable=False)
    main_topic = Column(String(500), nullable=True)
    scenes = Column(JSON, nullable=True)  # validated scene array
    research_sources = Column(JSON, nullable=True)  # cited document/web sources
    visual_style = Column(JSON, nullable=True)  # lecture-level visual style profile
    raw_ai_response = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    project = relationship("Project", back_populates="storyboard")


class RenderJob(Base):
    __tablename__ = "render_jobs"

    id = Column(String(36), primary_key=True, default=new_uuid)
    project_id = Column(String(36), ForeignKey("projects.id"), nullable=False, index=True)
    celery_task_id = Column(String(255), nullable=True, index=True)
    status = Column(String(50), default="queued", nullable=False)  # queued/running/done/failed
    stage = Column(String(100), nullable=True)  # current processing stage label
    attempt = Column(Integer, default=1, nullable=False)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    project = relationship("Project", back_populates="render_jobs")


class ProjectAsset(Base):
    __tablename__ = "project_assets"

    id = Column(String(36), primary_key=True, default=new_uuid)
    project_id = Column(String(36), ForeignKey("projects.id"), nullable=False, index=True)
    asset_type = Column(String(100), nullable=False)  # original_audio / lip_sync / character_image / etc.
    relative_path = Column(String(1000), nullable=False)
    display_name = Column(String(500), nullable=True)  # friendly name for character images
    metadata_ = Column("metadata", JSON, nullable=True)  # role, dimensions, primary flag, etc.
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    project = relationship("Project", back_populates="assets")


class KnowledgeChunk(Base):
    """A citation-ready retrieval unit from a project document or web source."""
    __tablename__ = "knowledge_chunks"

    id = Column(String(36), primary_key=True, default=new_uuid)
    project_id = Column(String(36), ForeignKey("projects.id"), nullable=False, index=True)
    document_id = Column(
        String(36), ForeignKey("project_documents.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )
    source_type = Column(String(50), default="document", nullable=False, index=True)
    source_name = Column(String(500), nullable=False)
    source_url = Column(String(1000), nullable=True)
    locator = Column(String(120), nullable=True)  # Page 3 / Slide 4 / web result
    chunk_index = Column(Integer, default=0, nullable=False)
    content = Column(Text, nullable=False)
    token_count = Column(Integer, default=0, nullable=False)
    metadata_ = Column("metadata", JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    project = relationship("Project", back_populates="knowledge_chunks")
    document = relationship("ProjectDocument")
