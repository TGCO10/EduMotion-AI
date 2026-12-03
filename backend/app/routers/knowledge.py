"""Knowledge-base endpoints: document listing, re-indexing and web research."""
from datetime import datetime
from pathlib import Path
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from ..knowledge import (
    async_index_project_documents,
    async_project_sources,
    async_research_project,
    normalize_knowledge_config,
)
from ..models import KnowledgeChunk, Project, ProjectDocument, User
from ..schemas import (
    KnowledgeDocumentOut,
    KnowledgeSourceOut,
    KnowledgeStatusOut,
    ResearchOut,
    ResearchRequest,
)
from ..security import get_current_user, get_db
from ..storage import original_dir

router = APIRouter()


async def _own_project(db: AsyncSession, project_id: str, user: User) -> Project:
    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")
    if project.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    return project


def _document_out(document: ProjectDocument) -> dict:
    return {
        "id": document.id,
        "filename": document.filename,
        "file_type": document.file_type,
        "file_size_bytes": document.file_size_bytes,
        "has_text": bool(document.extracted_text),
        "created_at": document.created_at,
    }


async def _documents(db: AsyncSession, project_id: str) -> List[ProjectDocument]:
    result = await db.execute(
        select(ProjectDocument)
        .where(ProjectDocument.project_id == project_id)
        .order_by(ProjectDocument.created_at.asc())
    )
    return list(result.scalars().all())


async def _status(db: AsyncSession, project: Project) -> dict:
    documents = await _documents(db, project.id)
    chunk_count = (await db.execute(
        select(func.count()).select_from(KnowledgeChunk).where(KnowledgeChunk.project_id == project.id)
    )).scalar_one()
    web_count = (await db.execute(
        select(func.count()).select_from(KnowledgeChunk).where(
            KnowledgeChunk.project_id == project.id,
            KnowledgeChunk.source_type == "web",
        )
    )).scalar_one()
    sources = await async_project_sources(db, project.id)
    config = normalize_knowledge_config(project.knowledge_config)
    return {
        "project_id": project.id,
        "document_count": len(documents),
        "chunk_count": int(chunk_count or 0),
        "web_source_count": int(web_count or 0),
        "web_research_enabled": config["web_research_enabled"],
        "max_web_sources": config["max_web_sources"],
        "documents": [_document_out(d) for d in documents],
        "sources": [
            {
                "id": source["id"],
                "source_type": source["source_type"],
                "source_name": source["source_name"],
                "source_url": source["source_url"],
                "locator": source["locator"],
                "chunk_index": source["chunk_index"],
                "preview": str(source["content"])[:320],
                "created_at": source["created_at"],
            }
            for source in sources
        ],
    }


@router.get("/{project_id}/knowledge", response_model=KnowledgeStatusOut)
async def get_knowledge_status(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = await _own_project(db, project_id, current_user)
    return await _status(db, project)


@router.get("/{project_id}/documents", response_model=List[KnowledgeDocumentOut])
async def list_documents(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _own_project(db, project_id, current_user)
    return [_document_out(document) for document in await _documents(db, project_id)]


@router.delete("/{project_id}/documents/{document_id}", status_code=204)
async def delete_document(
    project_id: str,
    document_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _own_project(db, project_id, current_user)
    result = await db.execute(
        select(ProjectDocument).where(
            ProjectDocument.id == document_id,
            ProjectDocument.project_id == project_id,
        )
    )
    document = result.scalar_one_or_none()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")
    path = original_dir(project_id) / document.filename
    await db.execute(
        KnowledgeChunk.__table__.delete().where(KnowledgeChunk.document_id == document.id)
    )
    await db.delete(document)
    await db.commit()
    path.unlink(missing_ok=True)


@router.post("/{project_id}/knowledge/reindex", response_model=KnowledgeStatusOut)
async def reindex_knowledge(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = await _own_project(db, project_id, current_user)
    await async_index_project_documents(db, project_id)
    return await _status(db, project)


@router.post("/{project_id}/knowledge/research", response_model=ResearchOut)
async def research_knowledge(
    project_id: str,
    payload: ResearchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = await _own_project(db, project_id, current_user)
    topic = (payload.topic or project.title or "").strip()
    if not topic:
        raise HTTPException(status_code=422, detail="A research topic is required.")
    summary, sources = await async_research_project(
        db, project, topic, max_sources=payload.max_sources,
    )
    return {"summary": summary, "sources": sources}
