"""
Additional backend tests: schema validation, storage, more security, rendering logic.
"""
import pytest
import uuid
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ── Schema validation tests ──────────────────────────────────────────────────

def test_user_register_schema_valid():
    from app.schemas import UserRegister
    u = UserRegister(email="test@example.com", username="testuser", password="password123")
    assert u.email == "test@example.com"
    assert u.username == "testuser"


def test_user_register_schema_short_password():
    from app.schemas import UserRegister
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        UserRegister(email="test@example.com", username="ab", password="short")


def test_project_create_schema():
    from app.schemas import ProjectCreate
    p = ProjectCreate(title="Quantum Mechanics Lecture")
    assert p.title == "Quantum Mechanics Lecture"
    assert p.description is None


def test_project_create_empty_title():
    from app.schemas import ProjectCreate
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        ProjectCreate(title="")


def test_scene_schema():
    from app.schemas import Scene, ScenePresenter, VisualElement
    s = Scene(
        scene_id="scene_1",
        start_time=0.0,
        end_time=30.0,
        transcript_ref="Hello everyone",
        presenter=ScenePresenter(expression="happy", gesture="pointing", head_movement="nod"),
        visual_elements=[VisualElement(type="title", content="Welcome")],
        animation_instructions="Title fades in",
        scene_transition="fade",
        educational_emphasis="Introduction",
    )
    assert s.scene_id == "scene_1"
    assert s.presenter.expression == "happy"
    assert len(s.visual_elements) == 1


def test_transcript_segment_schema():
    from app.schemas import TranscriptSegment
    seg = TranscriptSegment(start=0.0, end=3.5, text="Hello", confidence=0.95)
    assert seg.start == 0.0
    assert seg.end == 3.5


# ── Storage tests ────────────────────────────────────────────────────────────

def test_storage_path_traversal_protection():
    from app.storage import _safe_id
    dangerous = "../../etc/passwd"
    safe = _safe_id(dangerous)
    assert ".." not in safe
    assert "/" not in safe


def test_storage_safe_filename_null_bytes():
    from app.storage import safe_filename
    result = safe_filename("evil\x00.mp3")
    assert "\x00" not in result


def test_storage_ensure_dirs_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr("app.storage.settings.STORAGE_DIR", str(tmp_path))
    from app.storage import ensure_project_dirs
    pid = str(uuid.uuid4())
    # Should not raise on repeated calls
    ensure_project_dirs(pid)
    ensure_project_dirs(pid)


# ── JWT tests ────────────────────────────────────────────────────────────────

def test_jwt_expired_token():
    from datetime import datetime, timedelta
    from jose import jwt
    from app.config import settings
    payload = {"sub": str(uuid.uuid4()), "exp": datetime.utcnow() - timedelta(hours=1)}
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    from jose import ExpiredSignatureError
    with pytest.raises(ExpiredSignatureError):
        jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


def test_jwt_invalid_signature():
    from jose import jwt, JWTError
    from app.config import settings
    payload = {"sub": str(uuid.uuid4()), "exp": 9999999999}
    token = jwt.encode(payload, "wrong_secret", algorithm=settings.ALGORITHM)
    with pytest.raises(JWTError):
        jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


# ── Password hashing tests ──────────────────────────────────────────────────

def test_hash_different_per_call():
    from app.security import hash_password
    h1 = hash_password("test123456")
    h2 = hash_password("test123456")
    assert h1 != h2  # bcrypt generates different salts


def test_verify_wrong_password():
    from app.security import hash_password, verify_password
    h = hash_password("correct_pw")
    assert not verify_password("wrong_pw", h)


# ── Presenter SVG tests ─────────────────────────────────────────────────────

def test_presenter_all_expressions(tmp_path):
    from app.animation.presenter import generate_presenter_frames
    for expr in ["neutral", "happy", "thinking", "excited", "concerned"]:
        scenes = [{
            "scene_id": f"expr_{expr}",
            "start_time": 0.0, "end_time": 5.0,
            "presenter": {"expression": expr, "gesture": "resting", "head_movement": "still"},
            "visual_elements": [], "animation_instructions": "",
            "scene_transition": "cut", "educational_emphasis": "",
        }]
        generate_presenter_frames(scenes, [{"time": 0, "mouth_shape": "rest"}], str(tmp_path))
        svg = tmp_path / f"presenter_expr_{expr}.svg"
        assert svg.exists()
        content = svg.read_text()
        assert "<svg" in content


def test_presenter_all_gestures(tmp_path):
    from app.animation.presenter import generate_presenter_frames
    for gest in ["resting", "pointing", "explaining", "raising_hand", "writing"]:
        scenes = [{
            "scene_id": f"gest_{gest}",
            "start_time": 0.0, "end_time": 5.0,
            "presenter": {"expression": "neutral", "gesture": gest, "head_movement": "still"},
            "visual_elements": [], "animation_instructions": "",
            "scene_transition": "cut", "educational_emphasis": "",
        }]
        generate_presenter_frames(scenes, [{"time": 0, "mouth_shape": "mid"}], str(tmp_path))
        svg = tmp_path / f"presenter_gest_{gest}.svg"
        assert svg.exists()


def test_presenter_lipsync_data_embedded(tmp_path):
    from app.animation.presenter import generate_presenter_frames
    scenes = [{
        "scene_id": "lipsync_test",
        "start_time": 0.0, "end_time": 10.0,
        "presenter": {"expression": "neutral", "gesture": "resting", "head_movement": "still"},
        "visual_elements": [], "animation_instructions": "",
        "scene_transition": "cut", "educational_emphasis": "",
    }]
    cues = [
        {"time": 0.0, "mouth_shape": "rest"},
        {"time": 1.5, "mouth_shape": "mid"},
        {"time": 3.0, "mouth_shape": "open"},
        {"time": 7.0, "mouth_shape": "wide"},
    ]
    generate_presenter_frames(scenes, cues, str(tmp_path))
    svg = (tmp_path / "presenter_lipsync_test.svg").read_text()
    # All cues in range 0-10 should be embedded
    assert '"time": 1.5' in svg
    assert '"time": 7.0' in svg


# ── Board SVG tests ──────────────────────────────────────────────────────────

def test_board_all_visual_types(tmp_path):
    from app.animation.board import generate_board_frames
    scenes = [{
        "scene_id": "all_types",
        "start_time": 0.0, "end_time": 60.0,
        "visual_elements": [
            {"type": "title", "content": "Main Title"},
            {"type": "label", "content": "Some label text"},
            {"type": "equation", "content": "E = mc^2"},
            {"type": "highlight", "content": "Important concept"},
            {"type": "arrow", "content": "cause leads to effect"},
            {"type": "diagram", "content": "Input → Processing → Output"},
            {"type": "list", "content": "Item 1\nItem 2\nItem 3"},
            {"type": "chart", "content": "Physics,Maths,Chemistry"},
        ],
        "educational_emphasis": "Visual element showcase",
    }]
    generate_board_frames(scenes, str(tmp_path))
    svg = (tmp_path / "board_all_types.svg").read_text()
    assert "Main Title" in svg
    assert "E = mc^2" in svg  # escaped
    assert "Important concept" in svg
    assert "Visual element showcase" in svg


def test_board_empty_visual_elements(tmp_path):
    from app.animation.board import generate_board_frames
    scenes = [{"scene_id": "empty", "start_time": 0, "end_time": 10, "visual_elements": []}]
    generate_board_frames(scenes, str(tmp_path))
    svg = (tmp_path / "board_empty.svg").read_text()
    assert "<svg" in svg  # Renders even with no content


def test_board_html_escape(tmp_path):
    from app.animation.board import generate_board_frames
    scenes = [{
        "scene_id": "escape",
        "start_time": 0, "end_time": 10,
        "visual_elements": [{"type": "title", "content": "A < B && C > D"}],
    }]
    generate_board_frames(scenes, str(tmp_path))
    svg = (tmp_path / "board_escape.svg").read_text()
    assert "&lt;" in svg  # < is escaped
    assert "&gt;" in svg  # > is escaped
    assert "&amp;" in svg  # & is escaped


# ── AI storyboard validation tests ───────────────────────────────────────────

def test_storyboard_data_validates_good_json():
    from app.ai_analysis import StoryboardData
    data = {
        "main_topic": "Machine Learning Basics",
        "scenes": [
            {
                "scene_id": "s1",
                "start_time": 0.0, "end_time": 60.0,
                "transcript_ref": "Welcome to ML basics.",
                "presenter": {"expression": "happy", "gesture": "explaining", "head_movement": "nod"},
                "visual_elements": [
                    {"type": "title", "content": "Machine Learning"},
                    {"type": "diagram", "content": "Data → Model → Prediction"},
                ],
                "animation_instructions": "Show title first, then diagram draws in",
                "scene_transition": "fade",
                "educational_emphasis": "What is ML?",
            },
            {
                "scene_id": "s2",
                "start_time": 60.0, "end_time": 120.0,
                "transcript_ref": "There are three types of ML.",
                "presenter": {"expression": "thinking", "gesture": "pointing", "head_movement": "still"},
                "visual_elements": [
                    {"type": "list", "content": "Supervised\nUnsupervised\nReinforcement"},
                ],
                "animation_instructions": "List items appear one by one",
                "scene_transition": "cut",
                "educational_emphasis": "Three paradigms of ML",
            },
        ],
    }
    sb = StoryboardData.model_validate(data)
    assert sb.main_topic == "Machine Learning Basics"
    assert len(sb.scenes) == 2
    assert sb.scenes[1].presenter.gesture == "pointing"


def test_storyboard_data_rejects_missing_fields():
    from app.ai_analysis import StoryboardData
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        StoryboardData.model_validate({"scenes": []})  # missing main_topic


def test_json_extraction():
    from app.ai_analysis import _extract_json
    # Fenced code block
    raw = '```json\n{"main_topic": "test", "scenes": []}\n```'
    extracted = _extract_json(raw)
    data = json.loads(extracted)
    assert data["main_topic"] == "test"


def test_json_extraction_no_fence():
    from app.ai_analysis import _extract_json
    raw = '{"main_topic": "test", "scenes": []}'
    extracted = _extract_json(raw)
    data = json.loads(extracted)
    assert data["main_topic"] == "test"


# ── Lip-sync phoneme map tests ──────────────────────────────────────────────

def test_lipsync_phoneme_map():
    from app.lipsync import PHONEME_MAP
    assert PHONEME_MAP["A"] == "rest"
    assert PHONEME_MAP["B"] == "lips_together"
    assert PHONEME_MAP["G"] == "open"
    assert PHONEME_MAP["X"] == "rest"


# ── Config tests ────────────────────────────────────────────────────────────

def test_config_database_url():
    from app.config import settings
    url = settings.DATABASE_URL
    assert "postgresql+asyncpg://" in url


def test_config_celery_urls():
    from app.config import settings
    assert "redis://" in settings.CELERY_BROKER_URL
    assert "redis://" in settings.CELERY_RESULT_BACKEND
