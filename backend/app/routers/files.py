"""Files router: audio, document and character-image uploads plus downloads."""
import mimetypes
import os
import shutil
import uuid
from pathlib import Path
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from ..models import User, Project, ProjectAsset, ProjectDocument, ProcessingStatus
from ..schemas import CharacterImageOut, CharacterImageUpdate, ProjectOut
from ..security import get_current_user, get_db
from ..storage import (
    original_dir, ensure_project_dirs, safe_filename, output_dir,
    project_root, assets_dir,
)
from ..audio import validate_audio_with_ffprobe

router = APIRouter()

ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac"}
ALLOWED_DOCUMENT_EXTENSIONS = {".pdf", ".pptx"}
ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
CHARACTER_ROLES = {"presenter", "supporting", "prop"}
MAX_AUDIO_SIZE_MB = 500
MAX_DOC_SIZE_MB = 100
MAX_IMAGE_SIZE_MB = 25
MAX_IMAGE_PIXELS = 20_000_000
MAX_DURATION_SECONDS = 600  # 10 minutes


def _own_or_404(project: Optional[Project], user: User) -> Project:
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    if project.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    return project


@router.post("/projects/{project_id}/audio", response_model=ProjectOut)
async def upload_audio(
    project_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)

    # Extension check
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported audio format '{ext}'. Allowed: {', '.join(ALLOWED_AUDIO_EXTENSIONS)}"
        )

    ensure_project_dirs(project_id)
    dest_name = "lecture_original" + ext
    dest_path = original_dir(project_id) / dest_name

    # Stream to disk
    total_bytes = 0
    with open(dest_path, "wb") as out_f:
        while True:
            chunk = await file.read(1024 * 1024)  # 1 MB chunks
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > MAX_AUDIO_SIZE_MB * 1024 * 1024:
                out_f.close()
                dest_path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"Audio file exceeds {MAX_AUDIO_SIZE_MB} MB limit.")
            out_f.write(chunk)

    # FFprobe validation
    try:
        meta = validate_audio_with_ffprobe(str(dest_path))
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail=f"Audio validation failed: {exc}")

    duration = meta.get("duration", 0)
    if duration > MAX_DURATION_SECONDS:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=422,
            detail=f"Lecture audio exceeds maximum duration of {MAX_DURATION_SECONDS // 60} minutes."
        )
    if duration <= 0:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="Audio file appears to have zero duration.")

    # Persist metadata
    project.audio_filename = dest_name
    project.audio_duration_seconds = duration
    project.audio_codec = meta.get("codec")
    project.audio_sample_rate = meta.get("sample_rate")
    project.status = ProcessingStatus.PENDING
    project.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(project)
    return project


@router.post("/projects/{project_id}/document", status_code=201)
async def upload_document(
    project_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported document type '{ext}'. Allowed: pdf, pptx"
        )

    ensure_project_dirs(project_id)
    sane_name = safe_filename(file.filename)
    dest_path = original_dir(project_id) / sane_name

    total_bytes = 0
    with open(dest_path, "wb") as out_f:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > MAX_DOC_SIZE_MB * 1024 * 1024:
                out_f.close()
                dest_path.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"Document exceeds {MAX_DOC_SIZE_MB} MB limit.")
            out_f.write(chunk)

    doc = ProjectDocument(
        project_id=project_id,
        filename=sane_name,
        file_type=ext.lstrip("."),
        file_size_bytes=total_bytes,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)
    return {"id": doc.id, "filename": doc.filename, "file_type": doc.file_type, "size_bytes": doc.file_size_bytes}


def _character_out(asset: ProjectAsset) -> dict:
    """Flatten stored character metadata into the public response shape."""
    meta = asset.metadata_ or {}
    return {
        "id": asset.id,
        "project_id": asset.project_id,
        "filename": asset.display_name or Path(asset.relative_path).name,
        "label": str(meta.get("label") or asset.display_name or "Character"),
        "role": str(meta.get("role") or "presenter"),
        "width": meta.get("width"),
        "height": meta.get("height"),
        "is_primary": bool(meta.get("is_primary", False)),
        "created_at": asset.created_at,
    }


async def _character_assets(db: AsyncSession, project_id: str) -> List[ProjectAsset]:
    result = await db.execute(
        select(ProjectAsset)
        .where(
            ProjectAsset.project_id == project_id,
            ProjectAsset.asset_type == "character_image",
        )
        .order_by(ProjectAsset.created_at.asc())
    )
    return result.scalars().all()


@router.get("/projects/{project_id}/characters", response_model=List[CharacterImageOut])
async def list_characters(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    _own_or_404(result.scalar_one_or_none(), current_user)
    assets = await _character_assets(db, project_id)
    return [_character_out(asset) for asset in assets]


@router.post("/projects/{project_id}/characters", response_model=CharacterImageOut, status_code=201)
async def upload_character(
    project_id: str,
    file: UploadFile = File(...),
    label: str = Form(""),
    role: str = Form("presenter"),
    is_primary: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload a PNG/JPG/WEBP character image that the renderer can animate."""
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)

    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported image format '{ext or 'none'}'. Allowed: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}",
        )
    role = role.strip().lower()
    if role not in CHARACTER_ROLES:
        raise HTTPException(status_code=422, detail=f"Invalid role '{role}'. Allowed: {', '.join(sorted(CHARACTER_ROLES))}")

    ensure_project_dirs(project_id)
    asset_id = str(uuid.uuid4())
    relative = Path("assets") / "characters" / f"{asset_id}{ext}"
    dest_path = project_root(project_id) / relative
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    total_bytes = 0
    try:
        with open(dest_path, "wb") as out_f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_IMAGE_SIZE_MB * 1024 * 1024:
                    raise HTTPException(status_code=413, detail=f"Image exceeds {MAX_IMAGE_SIZE_MB} MB limit.")
                out_f.write(chunk)

        # Validate that the bytes are really a usable image before storing the asset.
        with Image.open(dest_path) as image:
            image.verify()
        with Image.open(dest_path) as image:
            image.load()
            width, height = image.size
        if width * height > MAX_IMAGE_PIXELS:
            raise HTTPException(status_code=413, detail="Image resolution is too large.")
    except HTTPException:
        dest_path.unlink(missing_ok=True)
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail=f"Invalid image file: {exc}")

    existing = await _character_assets(db, project_id)
    make_primary = is_primary or not any((a.metadata_ or {}).get("is_primary") for a in existing)
    if make_primary:
        for asset in existing:
            meta = dict(asset.metadata_ or {})
            meta["is_primary"] = False
            asset.metadata_ = meta

    safe_name = safe_filename(file.filename or f"character{ext}")
    display_label = (label or "").strip()[:200] or Path(safe_name).stem
    meta = {
        "label": display_label,
        "role": role,
        "is_primary": make_primary,
        "width": width,
        "height": height,
        "original_filename": safe_name,
    }
    asset = ProjectAsset(
        id=asset_id,
        project_id=project_id,
        asset_type="character_image",
        relative_path=relative.as_posix(),
        display_name=safe_name,
        metadata_=meta,
    )
    db.add(asset)
    project.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(asset)
    return _character_out(asset)


@router.patch("/projects/{project_id}/characters/{asset_id}", response_model=CharacterImageOut)
async def update_character(
    project_id: str,
    asset_id: str,
    payload: CharacterImageUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)

    result2 = await db.execute(
        select(ProjectAsset).where(
            ProjectAsset.id == asset_id,
            ProjectAsset.project_id == project_id,
            ProjectAsset.asset_type == "character_image",
        )
    )
    asset = result2.scalar_one_or_none()
    if not asset:
        raise HTTPException(status_code=404, detail="Character image not found.")

    meta = dict(asset.metadata_ or {})
    if payload.label is not None:
        label = payload.label.strip()[:200] or "Character"
        meta["label"] = label
        asset.display_name = label
    if payload.role is not None:
        meta["role"] = payload.role
    if payload.is_primary is True:
        for other in await _character_assets(db, project_id):
            if other.id == asset.id:
                continue
            other_meta = dict(other.metadata_ or {})
            other_meta["is_primary"] = False
            other.metadata_ = other_meta
        meta["is_primary"] = True
    elif payload.is_primary is False:
        # Never leave a project without a main presenter.
        others = [a for a in await _character_assets(db, project_id) if a.id != asset.id]
        if others:
            first_meta = dict(others[0].metadata_ or {})
            first_meta["is_primary"] = True
            others[0].metadata_ = first_meta
        meta["is_primary"] = False

    asset.metadata_ = meta
    project.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(asset)
    return _character_out(asset)


@router.delete("/projects/{project_id}/characters/{asset_id}", status_code=204)
async def delete_character(
    project_id: str,
    asset_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)

    result2 = await db.execute(
        select(ProjectAsset).where(
            ProjectAsset.id == asset_id,
            ProjectAsset.project_id == project_id,
            ProjectAsset.asset_type == "character_image",
        )
    )
    asset = result2.scalar_one_or_none()
    if not asset:
        raise HTTPException(status_code=404, detail="Character image not found.")

    path = project_root(project_id) / asset.relative_path
    await db.delete(asset)

    remaining = await _character_assets(db, project_id)
    if remaining and not any((a.metadata_ or {}).get("is_primary") for a in remaining):
        meta = dict(remaining[0].metadata_ or {})
        meta["is_primary"] = True
        remaining[0].metadata_ = meta

    project.updated_at = datetime.utcnow()
    await db.commit()
    path.unlink(missing_ok=True)


@router.get("/projects/{project_id}/characters/{asset_id}/image")
async def download_character_image(
    project_id: str,
    asset_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    _own_or_404(result.scalar_one_or_none(), current_user)

    result2 = await db.execute(
        select(ProjectAsset).where(
            ProjectAsset.id == asset_id,
            ProjectAsset.project_id == project_id,
            ProjectAsset.asset_type == "character_image",
        )
    )
    asset = result2.scalar_one_or_none()
    if not asset:
        raise HTTPException(status_code=404, detail="Character image not found.")

    path = project_root(project_id) / asset.relative_path
    if not path.exists():
        raise HTTPException(status_code=404, detail="Character image file is missing.")
    media_type = mimetypes.guess_type(path.name)[0] or "image/png"
    return FileResponse(path=str(path), media_type=media_type)


@router.get("/projects/{project_id}/output")
async def download_output(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = _own_or_404(result.scalar_one_or_none(), current_user)

    if project.status != ProcessingStatus.COMPLETED or not project.output_filename:
        raise HTTPException(status_code=404, detail="Output video not yet available.")

    out_path = output_dir(project_id) / project.output_filename
    if not out_path.exists():
        raise HTTPException(status_code=404, detail="Output file not found on disk.")

    return FileResponse(
        path=str(out_path),
        media_type="video/mp4",
        filename=project.output_filename,
    )
