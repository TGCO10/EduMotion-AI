"""Projects router: CRUD and processing control."""
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from typing import List
from datetime import datetime

from ..models import User, Project, RenderJob, ProcessingStatus
from ..schemas import (
    FlowPromptsOut, ProjectCreate, ProjectUpdate, ProjectOut, TranscriptOut,
    StoryboardOut, RenderJobOut,
)
from ..security import get_current_user, get_db
from ..animation.avatar import normalize_avatar_config
from ..knowledge import normalize_knowledge_config

router = APIRouter()


def _own_or_404(project: Project | None, user: User) -> Project:
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    if project.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    return project


@router.post("", response_model=ProjectOut, status_code=201)
async def create_project(
    payload: ProjectCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = Project(
        owner_id=current_user.id,
        title=payload.title,
        description=payload.description,
        avatar_config=normalize_avatar_config(
            payload.avatar_config.model_dump(exclude_unset=True) if payload.avatar_config else None
        ),
        knowledge_config=normalize_knowledge_config(
            payload.knowledge_config.model_dump() if payload.knowledge_config else None
        ),
        status=ProcessingStatus.PENDING,
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project


@router.get("", response_model=List[ProjectOut])
async def list_projects(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Project)
        .where(Project.owner_id == current_user.id)
        .order_by(Project.created_at.desc())
    )
    return result.scalars().all()


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)
    return project


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: str,
    payload: ProjectUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)
    if payload.title is not None:
        project.title = payload.title
    if payload.description is not None:
        project.description = payload.description
    if payload.avatar_config is not None:
        merged = normalize_avatar_config(project.avatar_config)
        merged.update(payload.avatar_config.model_dump(exclude_unset=True))
        project.avatar_config = normalize_avatar_config(merged)
    if payload.knowledge_config is not None:
        merged_knowledge = normalize_knowledge_config(project.knowledge_config)
        merged_knowledge.update(payload.knowledge_config.model_dump(exclude_unset=True))
        project.knowledge_config = normalize_knowledge_config(merged_knowledge)
    project.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)
    await db.delete(project)
    await db.commit()


@router.post("/{project_id}/process", response_model=RenderJobOut, status_code=202)
async def start_processing(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Trigger the full pipeline: audio → transcript → storyboard → animation → render."""
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)

    if not project.audio_filename:
        raise HTTPException(status_code=422, detail="Upload an audio file before starting processing.")
    if project.status in (ProcessingStatus.VALIDATING, ProcessingStatus.TRANSCRIBING,
                           ProcessingStatus.ANALYSING, ProcessingStatus.STORYBOARDING,
                           ProcessingStatus.ANIMATING, ProcessingStatus.RENDERING):
        raise HTTPException(status_code=409, detail="Processing is already in progress.")

    # Create render job record
    job = RenderJob(project_id=project_id, status="queued", stage="queued")
    db.add(job)
    project.status = ProcessingStatus.VALIDATING
    project.error_message = None
    project.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(job)

    # Dispatch Celery task
    try:
        from ..tasks.pipeline import run_full_pipeline
        task = run_full_pipeline.delay(project_id, job.id)
        job.celery_task_id = task.id
        await db.commit()
        await db.refresh(job)
    except Exception as e:
        # Celery might not be available in dev environment – do not leave the
        # project stuck in VALIDATING with no running job.
        job.status = "failed"
        job.stage = "failed"
        job.error_message = f"Could not dispatch task: {e}"
        project.status = ProcessingStatus.FAILED
        project.error_message = job.error_message
        project.updated_at = datetime.utcnow()
        await db.commit()

    return job


@router.post("/{project_id}/rerender", response_model=RenderJobOut, status_code=202)
async def rerender_video(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Re-render using the existing transcript/storyboard and saved avatar settings."""
    from ..models import Storyboard
    from ..storage import processed_dir

    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)

    if not project.audio_filename:
        raise HTTPException(status_code=422, detail="Upload an audio file before rendering.")
    if project.status in (ProcessingStatus.VALIDATING, ProcessingStatus.TRANSCRIBING,
                          ProcessingStatus.ANALYSING, ProcessingStatus.STORYBOARDING,
                          ProcessingStatus.ANIMATING, ProcessingStatus.RENDERING):
        raise HTTPException(status_code=409, detail="Processing is already in progress.")

    result2 = await db.execute(select(Storyboard).where(Storyboard.project_id == project_id))
    storyboard = result2.scalar_one_or_none()
    if not storyboard or not storyboard.scenes:
        raise HTTPException(status_code=422, detail="Run full processing once before re-rendering.")
    if not (processed_dir(project_id) / "lipsync.json").exists():
        raise HTTPException(status_code=422, detail="Lip-sync data is missing. Run full processing again.")

    job = RenderJob(project_id=project_id, status="queued", stage="queued")
    db.add(job)
    project.status = ProcessingStatus.RENDERING
    project.error_message = None
    project.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(job)

    try:
        from ..tasks.pipeline import rerender_video_task
        task = rerender_video_task.delay(project_id, job.id)
        job.celery_task_id = task.id
        await db.commit()
        await db.refresh(job)
    except Exception as e:
        job.status = "failed"
        job.stage = "failed"
        job.error_message = f"Could not dispatch re-render: {e}"
        project.status = ProcessingStatus.FAILED
        project.error_message = job.error_message
        await db.commit()

    return job


@router.get("/{project_id}/status", response_model=RenderJobOut)
async def get_render_status(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    _own_or_404(result.scalar_one_or_none(), current_user)

    result2 = await db.execute(
        select(RenderJob)
        .where(RenderJob.project_id == project_id)
        .order_by(RenderJob.created_at.desc())
    )
    # A project can have several jobs (initial render + re-renders); return the newest.
    job = result2.scalars().first()
    if not job:
        raise HTTPException(status_code=404, detail="No render job found for this project.")
    return job


@router.get("/{project_id}/transcript", response_model=TranscriptOut)
async def get_transcript(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from ..models import Transcript
    result = await db.execute(select(Project).where(Project.id == project_id))
    _own_or_404(result.scalar_one_or_none(), current_user)

    result2 = await db.execute(select(Transcript).where(Transcript.project_id == project_id))
    transcript = result2.scalar_one_or_none()
    if not transcript:
        raise HTTPException(status_code=404, detail="Transcript not yet available.")
    return transcript


@router.get("/{project_id}/storyboard", response_model=StoryboardOut)
async def get_storyboard(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from ..models import Storyboard
    result = await db.execute(select(Project).where(Project.id == project_id))
    _own_or_404(result.scalar_one_or_none(), current_user)

    result2 = await db.execute(select(Storyboard).where(Storyboard.project_id == project_id))
    sb = result2.scalar_one_or_none()
    if not sb:
        raise HTTPException(status_code=404, detail="Storyboard not yet available.")
    return sb


@router.get("/{project_id}/flow/prompts", response_model=FlowPromptsOut)
async def get_flow_prompts(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return copy-ready Google Flow character-sheet and B-roll prompts."""
    from ..models import Storyboard
    from ..flow import build_flow_prompts

    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)
    storyboard = None
    try:
        sb_result = await db.execute(
            select(Storyboard).where(Storyboard.project_id == project_id)
        )
        storyboard = sb_result.scalar_one_or_none()
    except Exception:
        storyboard = None
    return build_flow_prompts(project, storyboard, project.avatar_config)


@router.post("/{project_id}/storyboard/regenerate", status_code=202)
async def regenerate_storyboard(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)
    if project.status not in (ProcessingStatus.COMPLETED, ProcessingStatus.FAILED):
        raise HTTPException(status_code=409, detail="Can only regenerate storyboard after first processing completes or fails.")
    try:
        from ..tasks.pipeline import regenerate_storyboard_task
        regenerate_storyboard_task.delay(project_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not dispatch task: {e}")
    return {"detail": "Storyboard regeneration queued."}
