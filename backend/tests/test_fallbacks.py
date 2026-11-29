"""Regression tests for offline fallbacks and rendered-output validation."""
import json

import pytest


def test_password_hashing_handles_long_inputs():
    from app.security import hash_password, verify_password
    hashed = hash_password("a" * 100)
    assert verify_password("a" * 100, hashed)
    assert not verify_password("b" * 100, hashed)


def test_transcription_falls_back_when_provider_unavailable(monkeypatch):
    from app import audio, transcription

    monkeypatch.setattr(transcription, "TRANSCRIPTION_PROVIDER", "gemini")
    monkeypatch.setattr(transcription, "GEMINI_API_KEY", "")
    monkeypatch.setattr(transcription, "ALLOW_OFFLINE_FALLBACK", True)
    monkeypatch.setattr(audio, "validate_audio_with_ffprobe", lambda p: {"duration": 12.0})

    result = transcription.transcribe_audio("unused.wav")
    assert result["provider"] == "offline-demo"
    assert "DEMO MODE" in result["full_text"]
    assert result["segments"][-1]["end"] == 12.0


def test_ai_analysis_falls_back_without_api_key(monkeypatch):
    from app import ai_analysis

    monkeypatch.setattr(ai_analysis, "ALLOW_OFFLINE_FALLBACK", True)
    monkeypatch.setattr(
        ai_analysis, "_call_gemini", lambda prompt: (_ for _ in ()).throw(RuntimeError("no key"))
    )
    storyboard = ai_analysis.analyse_lecture("Hello class. Today we learn.", None, 20.0)
    assert storyboard.main_topic.startswith("[OFFLINE DEMO]")
    assert len(storyboard.scenes) >= 1
    assert storyboard.scenes[-1].end_time == pytest.approx(20.0)


def test_video_output_validation_requires_audio_stream(monkeypatch):
    from app import audio

    class FakeResult:
        returncode = 0
        stderr = ""

        def __init__(self, streams):
            self.stdout = json.dumps({"streams": streams, "format": {"duration": "5.0"}})

    both = [
        {"codec_type": "video"},
        {"codec_type": "audio"},
    ]
    monkeypatch.setattr(audio.subprocess, "run", lambda *a, **k: FakeResult(both))
    meta = audio.validate_video_output("out.mp4")
    assert meta["duration"] == 5.0
    assert meta["video_streams"] == 1 and meta["audio_streams"] == 1

    monkeypatch.setattr(audio.subprocess, "run", lambda *a, **k: FakeResult([{"codec_type": "video"}]))
    with pytest.raises(RuntimeError, match="audio stream"):
        audio.validate_video_output("out.mp4")


class _FakeUploadedFile:
    name = "files/abc123"
    uri = "https://example.invalid/files/abc123"
    mime_type = "audio/wav"
    state = None


class _FakeFiles:
    def __init__(self):
        self.deleted = []

    def upload(self, *, file, config=None):
        self.uploaded_path = file
        self.upload_config = config
        return _FakeUploadedFile()

    def get(self, *, name):
        return _FakeUploadedFile()

    def delete(self, *, name):
        self.deleted.append(name)


class _FakeModels:
    def __init__(self, text):
        self.text = text
        self.calls = []

    def generate_content(self, *, model, contents, config=None):
        self.calls.append({"model": model, "contents": contents, "config": config})
        return type("FakeResponse", (), {"text": self.text})()


class _FakeGenAIClient:
    def __init__(self, response_text):
        self.files = _FakeFiles()
        self.models = _FakeModels(response_text)


def test_gemini_transcription_uses_current_sdk(monkeypatch):
    from app import transcription

    payload = {
        "language": "en",
        "full_text": "Hello class, today we learn photosynthesis.",
        "segments": [{"start": "00:00", "end": 3.5, "text": "Hello class", "confidence": 0.9}],
    }
    fake = _FakeGenAIClient(json.dumps(payload))
    monkeypatch.setattr(transcription, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(transcription, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(transcription, "get_client", lambda api_key: fake)

    result = transcription._transcribe_with_gemini("lecture.wav")

    assert result["provider"] == "gemini"
    assert result["full_text"] == payload["full_text"]
    assert result["segments"][0]["start"] == 0.0
    assert result["segments"][0]["end"] == 3.5
    assert fake.files.uploaded_path == "lecture.wav"
    assert fake.files.upload_config.mime_type == "audio/wav"
    assert fake.models.calls[0]["model"] == "gemini-3.5-flash-lite"
    assert fake.files.deleted == ["files/abc123"]


def test_gemini_storyboard_uses_current_sdk(monkeypatch):
    from app import ai_analysis

    payload = {
        "main_topic": "Photosynthesis",
        "scenes": [{
            "scene_id": "scene_1",
            "start_time": 0.0,
            "end_time": 20.0,
            "transcript_ref": "Hello class",
            "presenter": {"expression": "happy", "gesture": "explaining", "head_movement": "nod"},
            "visual_elements": [{"type": "title", "content": "Photosynthesis", "position": "top"}],
            "animation_instructions": "Fade in title.",
            "scene_transition": "cut",
            "educational_emphasis": "Overview",
        }],
    }
    fake = _FakeGenAIClient(json.dumps(payload))
    monkeypatch.setattr(ai_analysis, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(ai_analysis, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(ai_analysis, "get_client", lambda api_key: fake)

    storyboard = ai_analysis.analyse_lecture("Hello class", None, 20.0)

    assert storyboard.main_topic == "Photosynthesis"
    assert storyboard.scenes[0].presenter.expression == "happy"
    assert fake.models.calls[0]["model"] == "gemini-3.5-flash-lite"
    assert fake.models.calls[0]["config"].response_mime_type == "application/json"
