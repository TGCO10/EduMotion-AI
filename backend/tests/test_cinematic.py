"""Tests for the continuous image-driven renderer and character assets."""
import io
import json

import pytest
from PIL import Image, ImageDraw

from app.animation.character_image import PreparedCharacter
from app.animation.video import AnimatedVideoRenderer


def _character_png(width=260, height=360):
    image = Image.new("RGB", (width, height), (238, 238, 238))
    draw = ImageDraw.Draw(image)
    draw.ellipse([70, 40, 190, 180], fill=(226, 176, 140))
    draw.ellipse([60, 160, 200, 340], fill=(48, 96, 168))
    draw.line([110, 125, 120, 125], fill=(40, 30, 25), width=4)
    draw.line([145, 125, 155, 125], fill=(40, 30, 25), width=4)
    draw.arc([110, 130, 155, 155], start=20, end=160, fill=(120, 45, 50), width=4)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


SCENES = [
    {
        "scene_id": "beat_1", "start_time": 0.0, "end_time": 3.0,
        "title": "How light becomes sugar",
        "explanation": "Chlorophyll captures light energy and stores it in glucose.",
        "presenter": {"expression": "happy", "gesture": "explaining", "camera": "push"},
        "visual_elements": [
            {"type": "title", "content": "Photosynthesis", "reveal_at": 0.0},
            {"type": "diagram", "content": "Light -> Chlorophyll -> Sugar", "reveal_at": 0.35},
        ],
    },
    {
        "scene_id": "beat_2", "start_time": 3.0, "end_time": 6.0,
        "title": "Why it matters",
        "explanation": "The stored chemical energy feeds the rest of the food chain.",
        "presenter": {"expression": "neutral", "gesture": "pointing", "camera": "wide"},
        "visual_elements": [
            {"type": "highlight", "content": "Energy enters the ecosystem", "reveal_at": 0.2},
        ],
    },
]


def test_image_presenter_is_dynamic_and_camera_is_continuous(tmp_path):
    path = tmp_path / "professor.png"
    path.write_bytes(_character_png())

    renderer = AnimatedVideoRenderer(
        scenes=SCENES,
        lipsync_cues=[
            {"time": 0.0, "mouth_shape": "rest"},
            {"time": 0.6, "mouth_shape": "open"},
            {"time": 1.2, "mouth_shape": "wide"},
        ],
        avatar_config={"presenter_mode": "image", "remove_background": True},
        character_images=[{"id": "c1", "path": str(path), "is_primary": True, "role": "presenter"}],
    )

    assert renderer.main_character is not None
    first_bytes = renderer.render_frame(0.2).tobytes()
    first = Image.frombytes("RGB", (1280, 720), first_bytes)
    assert len(first.getcolors(maxcolors=2_000_000) or []) > 100

    across_boundary_bytes = renderer.render_frame(3.4).tobytes()
    assert first_bytes != across_boundary_bytes

    before = renderer._camera_at(2.99)
    after = renderer._camera_at(3.01)
    assert abs(before.zoom - after.zoom) < 0.02
    assert abs(before.shift_x - after.shift_x) < 0.02

    assert renderer._mouth_state(0.1) != renderer._mouth_state(0.7)


def test_line_art_character_uses_drawn_ink_for_the_mouth(tmp_path):
    image = Image.new("RGB", (300, 300), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.ellipse([110, 30, 190, 110], outline=(20, 20, 20), width=2)
    draw.line([150, 110, 150, 240], fill=(20, 20, 20), width=2)
    path = tmp_path / "line_art.png"
    image.save(path)

    character = PreparedCharacter(
        str(path), (430, 720),
        {"remove_background": True, "mouth_x": 0.5, "mouth_y": 0.5},
    )

    assert character.line_art is True
    assert max(character.lip) < 80


def test_renderer_does_not_draw_a_diagonal_accent_sweep():
    renderer = AnimatedVideoRenderer(
        scenes=[{
            "scene_id": "plain", "start_time": 0.0, "end_time": 20.0,
            "title": "Plain board", "visual_elements": [],
        }],
        lipsync_cues=[],
        avatar_config={
            "background_theme": "neutral", "accent_color": "#FF0000",
            "presenter_mode": "drawn",
        },
    )

    frame = renderer.render_frame(3.0)
    middle_board_row = [frame.getpixel((x, 300)) for x in range(430, 1280)]
    assert (255, 0, 0) not in middle_board_row


def test_ai_timeline_prompt_rejects_fixed_five_beats(monkeypatch):
    from app import ai_analysis

    captured = {}

    def fake_call(prompt):
        captured["prompt"] = prompt
        return json.dumps({
            "main_topic": "Photosynthesis",
            "scenes": [{
                "scene_id": "beat_1", "start_time": 0.0, "end_time": 20.0,
                "transcript_ref": " Plants use light ",
                "title": "Capturing light",
                "explanation": "Chlorophyll absorbs photons and starts the energy conversion.",
                "motion_intent": "Presenter leans in as the diagram builds.",
                "presenter": {
                    "expression": "neutral", "gesture": "explaining",
                    "head_movement": "tilt", "camera": "push", "energy": "normal",
                },
                "visual_elements": [
                    {"type": "diagram", "content": "Light -> Chlorophyll -> Sugar", "reveal_at": 0.3},
                ],
                "scene_transition": "cut",
                "educational_emphasis": "Light becomes chemical energy",
            }],
        })

    monkeypatch.setattr(ai_analysis, "_call_gemini", fake_call)
    result = ai_analysis.analyse_lecture(
        "Plants use light to make sugar.", None, 20.0,
        transcript_segments=[{"start": 0, "end": 20, "text": "Plants use light to make sugar."}],
    )

    assert "Do not default to five beats" in captured["prompt"]
    assert "Timed Transcript Segments" in captured["prompt"]
    assert result.scenes[0].scene_transition == "dissolve"
    assert result.scenes[0].explanation.startswith("Chlorophyll")
    assert result.scenes[0].visual_elements[0].reveal_at == 0.3
    assert result.scenes[-1].end_time == pytest.approx(20.0)


def test_transcript_visemes_replace_energy_only_mouth(monkeypatch):
    from app import lipsync

    monkeypatch.setattr(lipsync, "_run_rhubarb", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("no rhubarb")))
    monkeypatch.setattr(
        lipsync, "_energy_levels",
        lambda path: [(0.0, -52.0), (1.0, -18.0), (2.0, -18.0), (3.0, -18.0), (4.0, -52.0)],
    )

    cues = lipsync.generate_lipsync_cues(
        "unused.wav",
        "Hello beautiful world.",
        6.0,
        transcript_segments=[
            {"start": 0.0, "end": 1.0, "text": "Hello"},
            {"start": 1.0, "end": 3.0, "text": "beautiful"},
            {"start": 3.0, "end": 4.0, "text": "world"},
        ],
    )

    shapes = {cue["mouth_shape"] for cue in cues}
    assert "lips_together" in shapes  # b in beautiful
    assert "pucker" in shapes         # w in world
    assert cues[0]["mouth_shape"] == "rest"  # silence is gated
    assert all(0 <= cue["time"] <= 6.0 for cue in cues)


def test_character_upload_endpoints(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.future import select
    from app.main import app
    from app.database import Base, get_db
    from app.models import User, Project
    from app import storage

    monkeypatch.setattr(storage.settings, "STORAGE_DIR", str(tmp_path / "storage"))
    db_file = tmp_path / "characters.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", future=True)
    SessionLocal = sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    import asyncio

    async def create_all():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(create_all())

    async def override_get_db():
        async with SessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            client.post(
                "/api/v1/auth/register",
                json={"email": "chars@example.com", "username": "chars", "password": "strongpass123"},
            )
            token = client.post(
                "/api/v1/auth/login",
                json={"email": "chars@example.com", "password": "strongpass123"},
            ).json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            project_id = client.post(
                "/api/v1/projects", json={"title": "Character test"}, headers=headers
            ).json()["id"]

            response = client.post(
                f"/api/v1/files/projects/{project_id}/characters",
                files={"file": ("professor.png", _character_png(), "image/png")},
                data={"label": "Professor Ada", "role": "presenter"},
                headers=headers,
            )
            assert response.status_code == 201, response.text
            asset = response.json()
            assert asset["is_primary"] is True
            assert asset["width"] == 260

            listed = client.get(f"/api/v1/files/projects/{project_id}/characters", headers=headers)
            assert listed.status_code == 200
            assert len(listed.json()) == 1

            image = client.get(
                f"/api/v1/files/projects/{project_id}/characters/{asset['id']}/image",
                headers=headers,
            )
            assert image.status_code == 200
            assert image.content[:8] == b"\x89PNG\r\n\x1a\n"

            patched = client.patch(
                f"/api/v1/files/projects/{project_id}/characters/{asset['id']}",
                json={"label": "Ada", "role": "supporting"},
                headers=headers,
            )
            assert patched.status_code == 200
            assert patched.json()["label"] == "Ada"
            assert patched.json()["role"] == "supporting"

            deleted = client.delete(
                f"/api/v1/files/projects/{project_id}/characters/{asset['id']}", headers=headers
            )
            assert deleted.status_code == 204
            assert client.get(f"/api/v1/files/projects/{project_id}/characters", headers=headers).json() == []
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())
