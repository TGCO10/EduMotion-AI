"""
Project knowledge base and optional Gemini Google-Search research.

Documents are split into citation-ready chunks.  Retrieval uses a small,
dependency-free BM25 scorer, so the knowledge base works on the existing
free/local setup.  Web research uses Gemini's Google Search grounding when a
key and the feature flag are available; otherwise it degrades to no sources.
"""
import math
import os
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy.future import select

from .gemini import DEFAULT_GEMINI_MODEL, extract_json, get_client


KNOWLEDGE_CHUNK_CHARS = int(os.getenv("KNOWLEDGE_CHUNK_CHARS", "1200"))
KNOWLEDGE_OVERLAP_CHARS = int(os.getenv("KNOWLEDGE_OVERLAP_CHARS", "180"))
KNOWLEDGE_TOP_K = int(os.getenv("KNOWLEDGE_TOP_K", "10"))
WEB_RESEARCH_ENABLED = os.getenv("WEB_RESEARCH_ENABLED", "true").lower() == "true"
WEB_RESEARCH_MAX_SOURCES = int(os.getenv("WEB_RESEARCH_MAX_SOURCES", "6"))
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)

DEFAULT_KNOWLEDGE_CONFIG: Dict[str, Any] = {
    "web_research_enabled": WEB_RESEARCH_ENABLED,
    "max_web_sources": WEB_RESEARCH_MAX_SOURCES,
}

_LOCATOR_RE = re.compile(r"^\[(Page|Slide)\s+(\d+)\]", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-z0-9']+")

WEB_RESEARCH_PROMPT = """
You are the research assistant for an educational video. Research the topic
below using Google Search. Prefer authoritative, recent sources. Return factual
material that a lecturer could cite on screen; do not invent facts or URLs.

Topic: {topic}
Extra context: {context}
Today: {today}

Return ONLY valid JSON:
{{
  "summary": "4-8 sentence synthesis of the most important verified facts",
  "sources": [
    {{
      "title": "source title",
      "url": "https://...",
      "snippet": "2-4 sentences of the specific fact or explanation from this source",
      "why": "why this source matters for the lesson"
    }}
  ]
}}
Use at most {max_sources} sources.
"""


def normalize_knowledge_config(config: Any) -> Dict[str, Any]:
    """Return a complete, validated knowledge configuration."""
    source = config if isinstance(config, dict) else {}
    enabled = source.get("web_research_enabled", DEFAULT_KNOWLEDGE_CONFIG["web_research_enabled"])
    if not isinstance(enabled, bool):
        enabled = bool(DEFAULT_KNOWLEDGE_CONFIG["web_research_enabled"])
    try:
        max_sources = int(source.get("max_web_sources", DEFAULT_KNOWLEDGE_CONFIG["max_web_sources"]))
    except (TypeError, ValueError):
        max_sources = int(DEFAULT_KNOWLEDGE_CONFIG["max_web_sources"])
    return {
        "web_research_enabled": enabled,
        "max_web_sources": max(0, min(12, max_sources)),
    }


def _tokenize(text: str) -> List[str]:
    return [token for token in _WORD_RE.findall(str(text or "").lower()) if len(token) > 1]


def _split_locator_blocks(text: str) -> List[Tuple[str, str]]:
    """Split extracted text into (locator, text) blocks using page/slide markers."""
    blocks: List[Tuple[str, str]] = []
    locator = ""
    buffer: List[str] = []

    def flush() -> None:
        if not buffer:
            return
        content = "\n".join(buffer).strip()
        if content:
            blocks.append((locator, content))
        buffer.clear()

    for line in str(text or "").splitlines():
        match = _LOCATOR_RE.match(line.strip())
        if match:
            flush()
            locator = f"{match.group(1).capitalize()} {match.group(2)}"
            continue
        buffer.append(line)
    flush()
    return blocks or [("", str(text or "").strip())]


def chunk_text(
    text: str,
    max_chars: int = KNOWLEDGE_CHUNK_CHARS,
    overlap: int = KNOWLEDGE_OVERLAP_CHARS,
) -> List[Dict[str, str]]:
    """Split text into overlapping, citation-ready chunks."""
    max_chars = max(300, int(max_chars))
    overlap = max(0, min(int(overlap), max_chars // 2))
    chunks: List[Dict[str, str]] = []
    for locator, block in _split_locator_blocks(text):
        block = re.sub(r"[ \t]+", " ", block).strip()
        if not block:
            continue
        start = 0
        while start < len(block):
            end = min(len(block), start + max_chars)
            if end < len(block):
                # Prefer a paragraph or sentence boundary near the limit.
                window = block[start:end]
                split_at = max(window.rfind("\n\n"), window.rfind(". "), window.rfind("; "))
                if split_at > max_chars * 0.55:
                    end = start + split_at + 1
            piece = block[start:end].strip()
            if piece:
                chunks.append({"locator": locator, "content": piece})
            if end >= len(block):
                break
            start = max(start + 1, end - overlap)
    return chunks


def _row_to_dict(row: Any) -> Dict[str, Any]:
    meta = row.metadata_ or {}
    return {
        "id": row.id,
        "project_id": row.project_id,
        "document_id": row.document_id,
        "source_type": row.source_type,
        "source_name": row.source_name,
        "source_url": row.source_url,
        "locator": row.locator or "",
        "chunk_index": row.chunk_index or 0,
        "content": row.content or "",
        "metadata": meta,
        "created_at": row.created_at,
    }


def rank_chunks(
    query: str,
    chunks: Sequence[Dict[str, Any]],
    top_k: int = KNOWLEDGE_TOP_K,
) -> List[Dict[str, Any]]:
    """Rank chunks with BM25 plus a phrase-match bonus."""
    if not chunks:
        return []
    query_tokens = _tokenize(query)
    if not query_tokens:
        return list(chunks[:top_k])
    query_set = set(query_tokens)
    doc_tokens = [_tokenize(c.get("content", "")) for c in chunks]
    lengths = [len(tokens) for tokens in doc_tokens]
    avg_len = sum(lengths) / max(1, len(lengths))
    doc_freq: Counter = Counter()
    for tokens in doc_tokens:
        for token in set(tokens):
            if token in query_set:
                doc_freq[token] += 1

    query_lower = " ".join(query_tokens)
    scored: List[Tuple[float, Dict[str, Any]]] = []
    k1, b = 1.5, 0.75
    for chunk, tokens, length in zip(chunks, doc_tokens, lengths):
        counts = Counter(tokens)
        score = 0.0
        for token in query_set:
            tf = counts.get(token, 0)
            if not tf:
                continue
            df = doc_freq.get(token, 0)
            idf = math.log(1 + (len(chunks) - df + 0.5) / (df + 0.5))
            score += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * length / max(1.0, avg_len)))
        content_lower = " ".join(tokens)
        if query_lower and query_lower in content_lower:
            score += 4.0
        name_tokens = set(_tokenize(chunk.get("source_name", "")))
        score += 0.6 * len(query_set & name_tokens)
        if score > 0:
            scored.append((score, chunk))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [chunk for _, chunk in scored[: max(1, top_k)]]


def build_context(chunks: Sequence[Dict[str, Any]]) -> Tuple[str, List[Dict[str, str]]]:
    """Format ranked chunks as prompt context and citation references."""
    context_parts: List[str] = []
    sources: List[Dict[str, str]] = []
    document_number = 0
    web_number = 0

    for chunk in chunks:
        content = str(chunk.get("content") or "").strip()
        if not content:
            continue
        if chunk.get("source_type") == "web":
            web_number += 1
            label = f"W{web_number}"
            kind = "web"
        else:
            document_number += 1
            label = f"K{document_number}"
            kind = "document"
        locator = str(chunk.get("locator") or "").strip()
        source_name = str(chunk.get("source_name") or "Source")
        header = f"[{label}] {source_name}" + (f" · {locator}" if locator else "")
        context_parts.append(f"{header}\n{content}")
        sources.append({
            "label": label,
            "title": source_name,
            "url": str(chunk.get("source_url") or ""),
            "kind": kind,
            "locator": locator,
        })
    return "\n\n".join(context_parts), sources


def _extract_document_text(document: Any) -> str:
    from .document_extraction import extract_document
    from .storage import original_dir

    text = str(document.extracted_text or "").strip()
    if text:
        return text
    path = original_dir(document.project_id) / document.filename
    if not path.exists():
        return ""
    try:
        return extract_document(str(path))
    except Exception:
        return ""


def index_document_chunks(session: Any, project_id: str, document: Any) -> int:
    """Replace the stored chunks for one document. Works with a sync Session."""
    from .models import KnowledgeChunk

    text = _extract_document_text(document)
    document.extracted_text = text[:50000] if text else document.extracted_text
    session.query(KnowledgeChunk).filter_by(document_id=document.id).delete()
    count = 0
    for index, chunk in enumerate(chunk_text(text)):
        session.add(KnowledgeChunk(
            project_id=project_id,
            document_id=document.id,
            source_type="document",
            source_name=document.filename,
            locator=chunk["locator"],
            chunk_index=index,
            content=chunk["content"],
            token_count=len(_tokenize(chunk["content"])),
            metadata_={"file_type": document.file_type},
        ))
        count += 1
    session.commit()
    return count


def index_project_documents(session: Any, project_id: str) -> Dict[str, int]:
    """Index every project document; safe to call repeatedly."""
    from .models import Project

    project = session.query(Project).filter_by(id=project_id).first()
    if not project:
        return {"documents": 0, "chunks": 0}
    total_chunks = 0
    documents = list(project.documents or [])
    for document in documents:
        total_chunks += index_document_chunks(session, project_id, document)
    return {"documents": len(documents), "chunks": total_chunks}


def retrieve_chunks(
    session: Any,
    project_id: str,
    query: str,
    top_k: int = KNOWLEDGE_TOP_K,
) -> List[Dict[str, Any]]:
    """Retrieve the most relevant stored chunks for a project."""
    from .models import KnowledgeChunk

    rows = (
        session.query(KnowledgeChunk)
        .filter_by(project_id=project_id)
        .all()
    )
    return rank_chunks(query, [_row_to_dict(row) for row in rows], top_k=top_k)


def get_project_sources(session: Any, project_id: str) -> List[Dict[str, Any]]:
    from .models import KnowledgeChunk

    rows = (
        session.query(KnowledgeChunk)
        .filter_by(project_id=project_id)
        .order_by(KnowledgeChunk.created_at.asc())
        .all()
    )
    return [_row_to_dict(row) for row in rows]


def _store_web_sources(
    session: Any,
    project_id: str,
    summary: str,
    sources: Sequence[Dict[str, Any]],
) -> List[Dict[str, str]]:
    from .models import KnowledgeChunk

    session.query(KnowledgeChunk).filter_by(
        project_id=project_id, source_type="web"
    ).delete()
    stored: List[Dict[str, str]] = []
    for index, source in enumerate(sources):
        title = str(source.get("title") or source.get("url") or "Web source")[:500]
        url = str(source.get("url") or "")[:1000]
        snippet = str(source.get("snippet") or source.get("why") or summary or "").strip()
        if not snippet:
            continue
        session.add(KnowledgeChunk(
            project_id=project_id,
            source_type="web",
            source_name=title,
            source_url=url or None,
            locator="Web result",
            chunk_index=index,
            content=snippet,
            token_count=len(_tokenize(snippet)),
            metadata_={"provider": "gemini-google-search"},
        ))
        stored.append({"label": f"W{index + 1}", "title": title, "url": url, "kind": "web"})
    if summary:
        session.add(KnowledgeChunk(
            project_id=project_id,
            source_type="web",
            source_name="Web research synthesis",
            source_url=None,
            locator="Synthesis",
            chunk_index=len(stored),
            content=summary,
            token_count=len(_tokenize(summary)),
            metadata_={"provider": "gemini-google-search"},
        ))
    session.commit()
    return stored


def _grounding_sources(response: Any) -> List[Dict[str, str]]:
    sources: List[Dict[str, str]] = []
    try:
        candidates = getattr(response, "candidates", None) or []
        for candidate in candidates:
            metadata = getattr(candidate, "grounding_metadata", None)
            for chunk in getattr(metadata, "grounding_chunks", None) or []:
                web = getattr(chunk, "web", None)
                if not web:
                    continue
                sources.append({
                    "title": str(getattr(web, "title", "") or "Web source"),
                    "url": str(getattr(web, "uri", "") or ""),
                    "snippet": "",
                })
    except Exception:
        pass
    return sources


def research_web(
    topic: str,
    context: str = "",
    max_sources: int = WEB_RESEARCH_MAX_SOURCES,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> Tuple[str, List[Dict[str, str]]]:
    """Research a topic with Gemini Google Search grounding."""
    key = api_key if api_key is not None else GEMINI_API_KEY
    if not key or max_sources <= 0:
        return "", []

    prompt = WEB_RESEARCH_PROMPT.format(
        topic=str(topic or "the lecture topic")[:500],
        context=str(context or "")[:2500],
        today=date.today().isoformat(),
        max_sources=max(1, min(12, int(max_sources))),
    )
    try:
        from google.genai import types

        client = get_client(key)
        config = types.GenerateContentConfig(
            temperature=0.2,
            max_output_tokens=4096,
            tools=[types.Tool(google_search=types.GoogleSearch())],
        )
        response = client.models.generate_content(
            model=model or GEMINI_MODEL,
            contents=prompt,
            config=config,
        )
    except Exception as exc:
        print(f"[knowledge] Web research unavailable ({exc}).")
        return "", []

    text = str(getattr(response, "text", "") or "").strip()
    summary = ""
    sources: List[Dict[str, str]] = []
    if text:
        try:
            import json

            data = json.loads(extract_json(text))
            summary = str(data.get("summary") or "").strip()
            for item in data.get("sources") or []:
                if not isinstance(item, dict):
                    continue
                sources.append({
                    "title": str(item.get("title") or item.get("url") or "Web source"),
                    "url": str(item.get("url") or ""),
                    "snippet": str(item.get("snippet") or item.get("why") or ""),
                })
        except Exception:
            summary = text[:2000]

    for source in _grounding_sources(response):
        if not any(existing.get("url") == source.get("url") for existing in sources):
            sources.append(source)

    deduped: List[Dict[str, str]] = []
    seen = set()
    for source in sources:
        key_text = source.get("url") or source.get("title")
        if not key_text or key_text in seen:
            continue
        seen.add(key_text)
        deduped.append(source)
    return summary, deduped[: max(1, int(max_sources))]


def research_project_topic(
    session: Any,
    project: Any,
    topic: str,
    context: str = "",
) -> Tuple[str, List[Dict[str, str]]]:
    """Run and persist web research for a project according to its settings."""
    config = normalize_knowledge_config(getattr(project, "knowledge_config", None))
    if not config["web_research_enabled"]:
        return "", []
    summary, sources = research_web(
        topic=topic,
        context=context,
        max_sources=config["max_web_sources"],
    )
    if summary or sources:
        stored = _store_web_sources(session, project.id, summary, sources)
        return summary, stored
    return "", []


# ── Async helpers used by the API router ─────────────────────────────────────

async def async_project_sources(db: Any, project_id: str) -> List[Dict[str, Any]]:
    from .models import KnowledgeChunk

    result = await db.execute(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.project_id == project_id)
        .order_by(KnowledgeChunk.created_at.asc())
    )
    return [_row_to_dict(row) for row in result.scalars().all()]


async def async_index_project_documents(db: Any, project_id: str) -> Dict[str, int]:
    from .models import KnowledgeChunk, Project, ProjectDocument
    from .document_extraction import extract_document
    from .storage import original_dir

    result = await db.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if not project:
        return {"documents": 0, "chunks": 0}

    docs_result = await db.execute(
        select(ProjectDocument).where(ProjectDocument.project_id == project_id)
    )
    documents = docs_result.scalars().all()
    total = 0
    for document in documents:
        text = str(document.extracted_text or "").strip()
        if not text:
            path = original_dir(project_id) / document.filename
            if path.exists():
                try:
                    text = extract_document(str(path))
                except Exception:
                    text = ""
                document.extracted_text = text[:50000] if text else None
        await db.execute(
            KnowledgeChunk.__table__.delete().where(KnowledgeChunk.document_id == document.id)
        )
        for index, chunk in enumerate(chunk_text(text)):
            db.add(KnowledgeChunk(
                project_id=project_id,
                document_id=document.id,
                source_type="document",
                source_name=document.filename,
                locator=chunk["locator"],
                chunk_index=index,
                content=chunk["content"],
                token_count=len(_tokenize(chunk["content"])),
                metadata_={"file_type": document.file_type},
            ))
            total += 1
    await db.commit()
    return {"documents": len(documents), "chunks": total}


async def async_research_project(
    db: Any,
    project: Any,
    topic: str,
    max_sources: Optional[int] = None,
) -> Tuple[str, List[Dict[str, str]]]:
    from .models import KnowledgeChunk

    config = normalize_knowledge_config(getattr(project, "knowledge_config", None))
    limit = max_sources if max_sources is not None else config["max_web_sources"]
    topic = str(topic or project.title or "the lecture topic")[:500]
    summary, sources = research_web(topic=topic, max_sources=limit)

    await db.execute(
        KnowledgeChunk.__table__.delete().where(
            KnowledgeChunk.project_id == project.id,
            KnowledgeChunk.source_type == "web",
        )
    )
    stored: List[Dict[str, str]] = []
    for index, source in enumerate(sources):
        title = str(source.get("title") or source.get("url") or "Web source")[:500]
        url = str(source.get("url") or "")[:1000]
        snippet = str(source.get("snippet") or source.get("why") or summary or "").strip()
        if not snippet:
            continue
        db.add(KnowledgeChunk(
            project_id=project.id,
            source_type="web",
            source_name=title,
            source_url=url or None,
            locator="Web result",
            chunk_index=index,
            content=snippet,
            token_count=len(_tokenize(snippet)),
            metadata_={"provider": "gemini-google-search"},
        ))
        stored.append({"label": f"W{index + 1}", "title": title, "url": url, "kind": "web"})
    if summary:
        db.add(KnowledgeChunk(
            project_id=project.id,
            source_type="web",
            source_name="Web research synthesis",
            source_url=None,
            locator="Synthesis",
            chunk_index=len(stored),
            content=summary,
            token_count=len(_tokenize(summary)),
            metadata_={"provider": "gemini-google-search"},
        ))
    await db.commit()
    return summary, stored
