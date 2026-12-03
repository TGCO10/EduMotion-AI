"""
Full processing pipeline as a single Celery task chain.
Stages:
  1. Validate audio (ffprobe)
  2. Transcribe audio
  3. Extract documents (if any)
  4. AI lecture analysis → continuous editorial timeline
  5. Transcript-aligned lip-sync cues
  6. Generate legacy SVG presenter previews
  7. Generate legacy SVG board previews
  8. Continuous cinematic per-frame render → MP4 with original audio
  9. FFprobe validate final MP4
 10. Mark project COMPLETED
"""
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

from .celery_app import celery_app


_sync_engine = None


def _get_db_session():
    """Return a synchronous DB session for use in Celery workers."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from ..config import settings

    global _sync_engine
    if _sync_engine is None:
        sync_url = settings.DATABASE_URL
        for async_driver, sync_driver in (("+asyncpg", "+psycopg2"), ("+aiosqlite", "")):
            sync_url = sync_url.replace(async_driver, sync_driver)
        _sync_engine = create_engine(sync_url, pool_pre_ping=True)
    return sessionmaker(bind=_sync_engine)()


def _update_job(session, job_id: str, status: str, stage: str, error: str = None):
    from ..models import RenderJob
    job = session.query(RenderJob).filter_by(id=job_id).first()
    if job:
        job.status = status
        job.stage = stage
        if error:
            job.error_message = error
        if status == "running" and not job.started_at:
            job.started_at = datetime.utcnow()
        if status in ("done", "failed"):
            job.completed_at = datetime.utcnow()
        session.commit()


def _update_project_status(session, project_id: str, status, error: str = None):
    from ..models import Project
    project = session.query(Project).filter_by(id=project_id).first()
    if project:
        project.status = status
        project.updated_at = datetime.utcnow()
        if error:
            project.error_message = error
        session.commit()


def _load_character_images(session, project_id: str):
    """Resolve uploaded character assets into renderer-ready dictionaries."""
    from ..models import ProjectAsset
    from ..storage import project_root

    rows = (
        session.query(ProjectAsset)
        .filter_by(project_id=project_id, asset_type="character_image")
        .order_by(ProjectAsset.created_at.asc())
        .all()
    )
    images = []
    for row in rows:
        path = project_root(project_id) / row.relative_path
        if not path.exists():
            continue
        meta = row.metadata_ or {}
        images.append({
            "id": row.id,
            "path": str(path),
            "label": str(meta.get("label") or row.display_name or "Character"),
            "role": str(meta.get("role") or "presenter"),
            "pose": str(meta.get("pose") or "default"),
            "is_primary": bool(meta.get("is_primary", False)),
        })
    return images


def _load_broll_clips(session, project_id: str):
    """Resolve imported Flow B-roll clips into renderer-ready dictionaries."""
    from ..models import ProjectAsset
    from ..storage import project_root

    rows = (
        session.query(ProjectAsset)
        .filter_by(project_id=project_id, asset_type="broll_clip")
        .order_by(ProjectAsset.created_at.asc())
        .all()
    )
    clips = []
    for row in rows:
        path = project_root(project_id) / row.relative_path
        if not path.exists():
            continue
        meta = row.metadata_ or {}
        clips.append({
            "id": row.id,
            "path": str(path),
            "label": str(meta.get("label") or row.display_name or "B-roll"),
            "purpose": str(meta.get("purpose") or "concept"),
            "start_time": float(meta.get("start_time") or 0.0),
            "duration": float(meta.get("duration") or 4.0),
        })
    return clips


@celery_app.task(bind=True, max_retries=2, name="pipeline.run_full_pipeline")
def run_full_pipeline(self, project_id: str, job_id: str):
    """
    Main pipeline task. Runs all stages sequentially with status tracking.
    """
    from ..models import Project, Transcript, Storyboard, ProjectAsset, ProcessingStatus
    from ..storage import original_dir, processed_dir, assets_dir, output_dir
    from ..audio import validate_audio_with_ffprobe, validate_video_output
    from ..transcription import transcribe_audio
    from ..document_extraction import extract_document
    from ..ai_analysis import analyse_lecture
    from ..knowledge import (
        build_context, index_project_documents, research_project_topic, retrieve_chunks,
    )
    from ..lipsync import generate_lipsync_cues
    from ..animation.presenter import generate_presenter_frames
    from ..animation.board import generate_board_frames
    from ..rendering.renderer import render_video

    session = _get_db_session()
    project = session.query(Project).filter_by(id=project_id).first()

    if not project:
        return {"error": "Project not found"}

    try:
        # ── Stage 1: validate audio ───────────────────────────────────────────
        _update_job(session, job_id, "running", "validating_audio")
        _update_project_status(session, project_id, ProcessingStatus.VALIDATING)

        audio_path = str(original_dir(project_id) / project.audio_filename)
        if not Path(audio_path).exists():
            raise RuntimeError(f"Original audio not found: {audio_path}")

        meta = validate_audio_with_ffprobe(audio_path)
        duration = meta["duration"]

        # ── Stage 2: transcribe ───────────────────────────────────────────────
        _update_job(session, job_id, "running", "transcribing")
        _update_project_status(session, project_id, ProcessingStatus.TRANSCRIBING)

        transcript_data = transcribe_audio(audio_path)

        # Store transcript in DB
        existing_transcript = session.query(Transcript).filter_by(project_id=project_id).first()
        if existing_transcript:
            existing_transcript.full_text = transcript_data["full_text"]
            existing_transcript.language = transcript_data.get("language")
            existing_transcript.segments = transcript_data.get("segments")
            existing_transcript.provider = transcript_data.get("provider")
            existing_transcript.updated_at = datetime.utcnow()
        else:
            t = Transcript(
                project_id=project_id,
                full_text=transcript_data["full_text"],
                language=transcript_data.get("language"),
                segments=transcript_data.get("segments"),
                provider=transcript_data.get("provider"),
            )
            session.add(t)
        session.commit()

        # ── Stage 3: knowledge base (documents + optional web research) ───────
        _update_job(session, job_id, "running", "building_knowledge")
        _update_project_status(session, project_id, ProcessingStatus.ANALYSING)

        index_project_documents(session, project_id)
        project = session.query(Project).filter_by(id=project_id).first()
        research_summary, _ = research_project_topic(
            session,
            project,
            topic=project.title,
            context=transcript_data["full_text"][:2500],
        )

        query = f"{project.title}\n{transcript_data['full_text'][:4000]}"
        ranked_chunks = retrieve_chunks(session, project_id, query, top_k=12)
        knowledge_context, knowledge_sources = build_context(ranked_chunks)
        research_context = f"[Web research synthesis]\n{research_summary}" if research_summary else ""

        # ── Stage 4: AI analysis → storyboard ────────────────────────────────
        _update_job(session, job_id, "running", "generating_storyboard")
        _update_project_status(session, project_id, ProcessingStatus.STORYBOARDING)

        storyboard_data = analyse_lecture(
            transcript_text=transcript_data["full_text"],
            document_context=None,
            duration_seconds=duration,
            transcript_segments=transcript_data.get("segments"),
            knowledge_context=knowledge_context or None,
            research_context=research_context or None,
            research_sources=knowledge_sources,
        )
        _update_job(session, job_id, "running", "generating_storyboard")
        _update_project_status(session, project_id, ProcessingStatus.STORYBOARDING)

        existing_sb = session.query(Storyboard).filter_by(project_id=project_id).first()
        scenes_json = [s.model_dump() for s in storyboard_data.scenes]
        sources_json = [s.model_dump() for s in storyboard_data.sources]
        if existing_sb:
            existing_sb.version += 1
            existing_sb.main_topic = storyboard_data.main_topic
            existing_sb.scenes = scenes_json
            existing_sb.research_sources = sources_json
            existing_sb.updated_at = datetime.utcnow()
        else:
            sb = Storyboard(
                project_id=project_id,
                main_topic=storyboard_data.main_topic,
                scenes=scenes_json,
                research_sources=sources_json,
            )
            session.add(sb)
        session.commit()

        # ── Stage 5: lip-sync ─────────────────────────────────────────────────
        _update_job(session, job_id, "running", "lipsync")

        lipsync_cues = generate_lipsync_cues(
            audio_path=audio_path,
            transcript_text=transcript_data["full_text"],
            duration=duration,
            transcript_segments=transcript_data.get("segments"),
        )
        lipsync_path = processed_dir(project_id) / "lipsync.json"
        with open(lipsync_path, "w") as f:
            json.dump(lipsync_cues, f)

        # ── Stage 6: legacy SVG presenter previews (for inspection) ──────────
        _update_job(session, job_id, "running", "animating_presenter")
        _update_project_status(session, project_id, ProcessingStatus.ANIMATING)

        generate_presenter_frames(
            scenes=scenes_json,
            lipsync_cues=lipsync_cues,
            output_dir=str(assets_dir(project_id, "presenter")),
        )

        # ── Stage 7: legacy SVG board previews (for inspection) ───────────────
        _update_job(session, job_id, "running", "animating_board")

        generate_board_frames(
            scenes=scenes_json,
            output_dir=str(assets_dir(project_id, "board")),
        )

        # ── Stage 8: render final video ───────────────────────────────────────
        _update_job(session, job_id, "running", "rendering")
        _update_project_status(session, project_id, ProcessingStatus.RENDERING)

        output_filename = "lecture_output.mp4"
        out_path = str(output_dir(project_id) / output_filename)

        render_video(
            project_id=project_id,
            audio_path=audio_path,
            scenes=scenes_json,
            lipsync_cues=lipsync_cues,
            presenter_assets_dir=str(assets_dir(project_id, "presenter")),
            board_assets_dir=str(assets_dir(project_id, "board")),
            output_path=out_path,
            avatar_config=project.avatar_config,
            character_images=_load_character_images(session, project_id),
            broll_clips=_load_broll_clips(session, project_id),
            scene_assets_dir=str(assets_dir(project_id, "scenes")),
        )

        # ── Stage 9: validate output ──────────────────────────────────────────
        _update_job(session, job_id, "running", "validating_output")
        final_meta = validate_video_output(out_path)

        # ── Stage 10: mark complete ───────────────────────────────────────────
        project = session.query(Project).filter_by(id=project_id).first()
        project.status = ProcessingStatus.COMPLETED
        project.completed_at = datetime.utcnow()
        project.output_filename = output_filename
        project.output_duration_seconds = final_meta["duration"]
        project.error_message = None
        project.updated_at = datetime.utcnow()
        session.commit()

        _update_job(session, job_id, "done", "completed")
        return {"status": "completed", "output": out_path}

    except Exception as exc:
        from ..models import ProcessingStatus as PS, RenderJob
        err_msg = str(exc)
        _update_job(session, job_id, "failed", "failed", error=err_msg)
        _update_project_status(session, project_id, PS.FAILED, error=err_msg)
        if self.request.retries < self.max_retries:
            job = session.query(RenderJob).filter_by(id=job_id).first()
            if job:
                job.attempt = self.request.retries + 2
                session.commit()
            raise self.retry(exc=exc, countdown=30)
        raise
    finally:
        session.close()


@celery_app.task(name="pipeline.regenerate_storyboard_task")
def regenerate_storyboard_task(project_id: str):
    """Regenerate only the storyboard data for an existing project (no re-render)."""
    from ..models import Project, Transcript, Storyboard, ProcessingStatus
    from ..knowledge import build_context, retrieve_chunks
    from ..ai_analysis import analyse_lecture

    session = _get_db_session()
    try:
        project = session.query(Project).filter_by(id=project_id).first()
        transcript = session.query(Transcript).filter_by(project_id=project_id).first()
        if not transcript or not transcript.full_text:
            raise RuntimeError("No transcript available. Run full processing first.")

        query = f"{project.title}\n{transcript.full_text[:4000]}"
        ranked_chunks = retrieve_chunks(session, project_id, query, top_k=12)
        knowledge_context, knowledge_sources = build_context(ranked_chunks)

        storyboard_data = analyse_lecture(
            transcript_text=transcript.full_text,
            document_context=None,
            duration_seconds=project.audio_duration_seconds or 0,
            transcript_segments=transcript.segments,
            knowledge_context=knowledge_context or None,
            research_sources=knowledge_sources,
        )

        sb = session.query(Storyboard).filter_by(project_id=project_id).first()
        scenes_json = [s.model_dump() for s in storyboard_data.scenes]
        sources_json = [s.model_dump() for s in storyboard_data.sources]
        if sb:
            sb.version += 1
            sb.main_topic = storyboard_data.main_topic
            sb.scenes = scenes_json
            sb.research_sources = sources_json
            sb.updated_at = datetime.utcnow()
        else:
            sb = Storyboard(
                project_id=project_id, main_topic=storyboard_data.main_topic,
                scenes=scenes_json, research_sources=sources_json,
            )
            session.add(sb)
        session.commit()
        return {"status": "storyboard_regenerated"}
    finally:
        session.close()


@celery_app.task(bind=True, max_retries=2, name="pipeline.rerender_video_task")
def rerender_video_task(self, project_id: str, job_id: str):
    """Re-render the video with the saved avatar settings, reusing existing AI data."""
    from ..models import Project, ProcessingStatus
    from ..storage import original_dir, processed_dir, output_dir, assets_dir
    from ..audio import validate_video_output
    from ..rendering.renderer import render_video

    session = _get_db_session()
    try:
        _update_job(session, job_id, "running", "animating_presenter")
        project = session.query(Project).filter_by(id=project_id).first()
        if not project or not project.audio_filename:
            raise RuntimeError("Project or audio not found.")
        if not project.storyboard or not project.storyboard.scenes:
            raise RuntimeError("Storyboard is not available. Run full processing first.")

        audio_path = str(original_dir(project_id) / project.audio_filename)
        if not Path(audio_path).exists():
            raise RuntimeError(f"Original audio not found: {audio_path}")

        lipsync_path = processed_dir(project_id) / "lipsync.json"
        with open(lipsync_path, "r", encoding="utf-8") as f:
            lipsync_cues = json.load(f)

        _update_job(session, job_id, "running", "rendering")
        _update_project_status(session, project_id, ProcessingStatus.RENDERING)

        output_filename = "lecture_output.mp4"
        out_path = str(output_dir(project_id) / output_filename)
        render_video(
            project_id=project_id,
            audio_path=audio_path,
            scenes=project.storyboard.scenes,
            lipsync_cues=lipsync_cues,
            output_path=out_path,
            avatar_config=project.avatar_config,
            character_images=_load_character_images(session, project_id),
            broll_clips=_load_broll_clips(session, project_id),
            scene_assets_dir=str(assets_dir(project_id, "scenes")),
        )

        _update_job(session, job_id, "running", "validating_output")
        final_meta = validate_video_output(out_path)

        project = session.query(Project).filter_by(id=project_id).first()
        project.status = ProcessingStatus.COMPLETED
        project.completed_at = datetime.utcnow()
        project.output_filename = output_filename
        project.output_duration_seconds = final_meta["duration"]
        project.error_message = None
        project.updated_at = datetime.utcnow()
        session.commit()

        _update_job(session, job_id, "done", "completed")
        return {"status": "completed", "output": out_path}
    except Exception as exc:
        from ..models import ProcessingStatus as PS, RenderJob

        error = str(exc)
        _update_job(session, job_id, "failed", "failed", error=error)
        _update_project_status(session, project_id, PS.FAILED, error=error)
        if self.request.retries < self.max_retries:
            job = session.query(RenderJob).filter_by(id=job_id).first()
            if job:
                job.attempt = self.request.retries + 2
                session.commit()
            raise self.retry(exc=exc, countdown=20)
        raise
    finally:
        session.close()
