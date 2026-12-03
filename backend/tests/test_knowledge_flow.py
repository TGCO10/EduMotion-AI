"""Unit tests for knowledge retrieval, citations and the Flow prompt workflow."""
import json
import zipfile


def test_chunk_text_keeps_page_locators_and_overlap():
    from app.knowledge import chunk_text

    text = "[Page 1]\n" + ("Photosynthesis converts light into sugar. " * 20) + "\n[Page 2]\nChlorophyll absorbs light."
    chunks = chunk_text(text, max_chars=400, overlap=60)

    assert len(chunks) >= 2
    assert chunks[0]["locator"] == "Page 1"
    assert chunks[-1]["locator"] == "Page 2"
    assert "Chlorophyll" in chunks[-1]["content"]
    assert all(len(chunk["content"]) <= 400 for chunk in chunks)


def test_rank_chunks_prefers_on_topic_source():
    from app.knowledge import rank_chunks

    chunks = [
        {"content": "Neural networks use weights and backpropagation.", "source_name": "ml.pdf"},
        {"content": "Photosynthesis happens in chloroplasts.", "source_name": "biology.pdf"},
        {"content": "The French Revolution began in 1789.", "source_name": "history.pdf"},
    ]
    ranked = rank_chunks("How do neural networks learn with backpropagation?", chunks, top_k=2)

    assert ranked[0]["source_name"] == "ml.pdf"


def test_build_context_assigns_document_and_web_labels():
    from app.knowledge import build_context

    context, sources = build_context([
        {"source_type": "document", "source_name": "notes.pdf", "locator": "Page 2", "content": "A fact."},
        {"source_type": "web", "source_name": "Example", "source_url": "https://example.com", "content": "A web fact."},
    ])

    assert "[K1] notes.pdf · Page 2" in context
    assert "[W1] Example" in context
    assert [source["label"] for source in sources] == ["K1", "W1"]
    assert sources[1]["url"] == "https://example.com"


def test_normalize_knowledge_config_clamps_limits():
    from app.knowledge import normalize_knowledge_config

    assert normalize_knowledge_config({"web_research_enabled": False, "max_web_sources": 99}) == {
        "web_research_enabled": False,
        "max_web_sources": 12,
    }
    assert normalize_knowledge_config({"max_web_sources": -4})["max_web_sources"] == 0


def test_flow_prompts_cover_poses_and_capped_broll():
    from app.flow import build_flow_prompts

    class Project:
        id = "project-1"
        title = "Neural Networks"
        avatar_config = {"art_style": "pixel"}

    class Storyboard:
        main_topic = "Neural Networks"
        scenes = [
            {"scene_id": "a", "start_time": 10.0, "end_time": 20.0, "title": "Weights", "explanation": "How weights adjust."},
            {"scene_id": "b", "start_time": 20.0, "end_time": 30.0, "title": "Layers", "explanation": "Hidden layers."},
        ]

    payload = build_flow_prompts(Project(), Storyboard())

    assert payload["art_style"] == "pixel"
    assert len(payload["character_prompts"]) == 9
    assert {item["pose"] for item in payload["character_prompts"]} >= {"default", "pointing", "writing"}
    assert 1 <= len(payload["broll_shots"]) <= 6
    assert payload["broll_shots"][0]["start_time"] == 0.0
    assert "pixel art" in payload["broll_shots"][0]["prompt"]


def test_async_document_indexing_populates_chunks(tmp_path, monkeypatch):
    import asyncio

    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.database import Base
    from app.knowledge import async_index_project_documents, async_project_sources
    from app.models import Project, ProjectDocument, User
    from app.storage import ensure_project_dirs, original_dir

    monkeypatch.setattr("app.storage.settings.STORAGE_DIR", str(tmp_path))
    db_path = tmp_path / "knowledge.db"

    async def scenario():
        engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
        async with session_factory() as session:
            user = User(email="index@example.com", username="indexuser", hashed_password="x")
            session.add(user)
            await session.commit()
            project = Project(owner_id=user.id, title="Indexed")
            session.add(project)
            await session.commit()

            ensure_project_dirs(project.id)
            (original_dir(project.id) / "notes.txt").write_text(
                "[Page 1]\nNeural networks learn from data.\n[Page 2]\nBackpropagation updates weights.",
                encoding="utf-8",
            )
            session.add(ProjectDocument(
                project_id=project.id,
                filename="notes.txt",
                file_type="txt",
            ))
            await session.commit()

            result = await async_index_project_documents(session, project.id)
            sources = await async_project_sources(session, project.id)
            project_id = project.id
        await engine.dispose()
        return result, sources, project_id

    result, sources, project_id = asyncio.run(scenario())
    assert result == {"documents": 1, "chunks": 2}
    assert project_id
    assert len(sources) == 2
    assert {source["locator"] for source in sources} == {"Page 1", "Page 2"}
    assert any("Backpropagation" in source["content"] for source in sources)


def test_docx_extraction_reads_paragraphs(tmp_path):
    from app.document_extraction import extract_docx

    path = tmp_path / "notes.docx"
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>Neural networks</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Weights and biases</w:t></w:r></w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", document_xml)

    assert extract_docx(str(path)) == "Neural networks\nWeights and biases"


def test_probe_video_returns_dimensions(monkeypatch):
    from app import audio

    class FakeResult:
        returncode = 0
        stderr = ""
        stdout = json.dumps({
            "streams": [{"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080}],
            "format": {"duration": "4.25"},
        })

    monkeypatch.setattr(audio.subprocess, "run", lambda *args, **kwargs: FakeResult())
    meta = audio.probe_video("clip.mp4")

    assert meta == {"duration": 4.25, "codec": "h264", "width": 1920, "height": 1080}
