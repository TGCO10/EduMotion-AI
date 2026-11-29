"""EduMotion AI backend tests."""
import pytest
import uuid
from pathlib import Path
import sys, os

# Ensure backend is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ── Storage helpers ────────────────────────────────────────────────────────────

def test_safe_id_strips_traversal():
    from app.storage import _safe_id
    assert _safe_id("../../etc/passwd") == "etcpasswd"
    assert _safe_id("abc-123") == "abc-123"
    assert _safe_id("abc!@#$%^&*()") == "abc"


def test_safe_filename():
    from app.storage import safe_filename
    assert ".." not in safe_filename("../../evil.py")
    result = safe_filename("My Lecture (Draft).mp3")
    assert "/" not in result and "\\" not in result


def test_project_dirs_structure(tmp_path, monkeypatch):
    monkeypatch.setattr("app.storage.settings.STORAGE_DIR", str(tmp_path))
    from app.storage import ensure_project_dirs, original_dir, output_dir
    pid = str(uuid.uuid4())
    ensure_project_dirs(pid)
    assert original_dir(pid).exists()
    assert output_dir(pid).exists()


# ── Password hashing ───────────────────────────────────────────────────────────

def test_password_hash_and_verify():
    from app.security import hash_password, verify_password
    h = hash_password("supersecret123")
    assert verify_password("supersecret123", h)
    assert not verify_password("wrongpassword", h)


# ── JWT ────────────────────────────────────────────────────────────────────────

def test_jwt_roundtrip():
    from app.security import create_access_token
    from jose import jwt
    from app.config import settings
    user_id = str(uuid.uuid4())
    token = create_access_token(user_id)
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    assert payload["sub"] == user_id


# ── SVG presenter generation ───────────────────────────────────────────────────

def test_presenter_svg_generation(tmp_path):
    from app.animation.presenter import generate_presenter_frames
    scenes = [
        {
            "scene_id": "scene_1",
            "start_time": 0.0,
            "end_time": 10.0,
            "presenter": {"expression": "happy", "gesture": "pointing", "head_movement": "nod"},
            "visual_elements": [],
            "animation_instructions": "",
            "scene_transition": "cut",
            "educational_emphasis": "Test scene",
        }
    ]
    lipsync = [{"time": 0.0, "mouth_shape": "mid"}, {"time": 5.0, "mouth_shape": "open"}]
    generate_presenter_frames(scenes, lipsync, str(tmp_path))
    svg_file = tmp_path / "presenter_scene_1.svg"
    assert svg_file.exists()
    content = svg_file.read_text()
    assert "<svg" in content
    assert "data-lipsync" in content


# ── SVG board generation ───────────────────────────────────────────────────────

def test_board_svg_generation(tmp_path):
    from app.animation.board import generate_board_frames
    scenes = [
        {
            "scene_id": "scene_1",
            "start_time": 0.0,
            "end_time": 10.0,
            "visual_elements": [
                {"type": "title", "content": "Introduction to Python"},
                {"type": "equation", "content": "E = mc²"},
                {"type": "diagram", "content": "Input → Process → Output"},
            ],
            "educational_emphasis": "Core concept",
        }
    ]
    generate_board_frames(scenes, str(tmp_path))
    svg_file = tmp_path / "board_scene_1.svg"
    assert svg_file.exists()
    content = svg_file.read_text()
    assert "<svg" in content
    assert "Introduction to Python" in content


# ── Storyboard schema validation ───────────────────────────────────────────────

def test_storyboard_schema_validation():
    from app.ai_analysis import StoryboardData, Scene, ScenePresenter, VisualElement
    data = {
        "main_topic": "Newton's Laws",
        "scenes": [
            {
                "scene_id": "scene_1",
                "start_time": 0.0,
                "end_time": 30.0,
                "transcript_ref": "Let me explain the first law.",
                "presenter": {"expression": "neutral", "gesture": "resting", "head_movement": "still"},
                "visual_elements": [{"type": "title", "content": "First Law"}],
                "animation_instructions": "Title fades in.",
                "scene_transition": "cut",
                "educational_emphasis": "Inertia",
            }
        ],
    }
    sb = StoryboardData.model_validate(data)
    assert sb.main_topic == "Newton's Laws"
    assert len(sb.scenes) == 1
    assert sb.scenes[0].scene_id == "scene_1"


# ── Document extraction helpers ────────────────────────────────────────────────

def test_pdf_extraction_missing_import(monkeypatch):
    """When PyMuPDF is not installed, extraction raises a helpful error."""
    import builtins
    real_import = builtins.__import__
    def mock_import(name, *args, **kwargs):
        if name == "fitz":
            raise ImportError("No module named 'fitz'")
        return real_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", mock_import)
    from app.document_extraction import extract_pdf
    with pytest.raises(RuntimeError, match="PyMuPDF"):
        extract_pdf("some_file.pdf")


# ── Audio validation edge cases ────────────────────────────────────────────────

def test_audio_validation_no_ffprobe(monkeypatch):
    """When ffprobe is absent, a clear RuntimeError is raised."""
    import subprocess
    def mock_run(*args, **kwargs):
        raise FileNotFoundError("ffprobe not found")
    monkeypatch.setattr(subprocess, "run", mock_run)
    from app.audio import validate_audio_with_ffprobe
    with pytest.raises(RuntimeError, match="ffprobe not found"):
        validate_audio_with_ffprobe("test.mp3")
