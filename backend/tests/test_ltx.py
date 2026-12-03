"""Regression tests for the LTX-Video storyboard fields, client and composer."""
import json
import shutil
import subprocess

import pytest
from PIL import Image

from app.animation.ltx_client import (
    LTX_NEGATIVE_PROMPT,
    scene_slide_text,
    wrap_visual_prompt,
)
from app.animation.ltx_composer import normalise_scene_timeline
from app.animation.static_slides import render_scene_slide, render_text_overlay


def test_ltx_prompt_wrapper_uses_doodle_style_and_strong_negative_prompt():
    wrapped = wrap_visual_prompt("a teacher points at a glowing leaf")
    assert "a teacher points at a glowing leaf" in wrapped
    assert "2D hand-drawn doodle" in wrapped
    assert "whiteboard" in wrapped
    assert "no text" in wrapped

    # Every required negative term is present.
    for term in (
        "photorealistic", "3d render", "blurry", "garbled text",
        "watermark", "distorted",
    ):
        assert term in LTX_NEGATIVE_PROMPT


def test_storyboard_keeps_visual_prompt_and_slide_overlay_text(monkeypatch):
    from app import ai_analysis

    payload = {
        "main_topic": "Photosynthesis",
        "scenes": [{
            "scene_id": "beat_1",
            "start_time": 0.0,
            "end_time": 20.0,
            "transcript_ref": "Plants use light",
            "title": "Capturing light",
            "explanation": "Chlorophyll absorbs photons.",
            "motion_intent": "Slow push toward the leaf.",
            "visual_prompt": "A teacher points at a glowing leaf while sunlight particles flow into it.",
            "slide_overlay_text": "Photosynthesis\n6CO2 + 6H2O -> C6H12O6 + 6O2",
            "presenter": {"expression": "neutral", "gesture": "pointing"},
            "visual_elements": [],
        }],
    }
    monkeypatch.setattr(ai_analysis, "_call_gemini", lambda prompt: json.dumps(payload))

    storyboard = ai_analysis.analyse_lecture("Plants use light.", None, 20.0)
    scene = storyboard.scenes[0]

    assert scene.visual_prompt.startswith("A teacher points")
    assert "6CO2" in scene.slide_overlay_text
    assert scene.start_time == 0.0
    assert scene.end_time == pytest.approx(20.0)


def test_storyboard_normalises_escaped_newlines_and_fills_gaps(monkeypatch):
    from app import ai_analysis

    payload = {
        "main_topic": "Gradient descent",
        "scenes": [
            {
                "scene_id": "beat_1",
                "start_time": 0.0,
                "end_time": 3.0,
                "transcript_ref": "The loss surface",
                "title": "Loss surface",
                "explanation": "We walk downhill.",
                "visual_prompt": "A doodle ball on a smooth valley",
                "slide_overlay_text": "Loss surface\\n- downhill\\n- small steps",
                "presenter": {"expression": "neutral", "gesture": "pointing"},
                "visual_elements": [],
            },
            {
                "scene_id": "beat_2",
                "start_time": 5.0,
                "end_time": 8.0,
                "transcript_ref": "Learning rate",
                "title": "Learning rate",
                "explanation": "Step size matters.",
                "visual_prompt": "A doodle seesaw labelled by arrows",
                "slide_overlay_text": "Learning rate\\nToo big: overshoot",
                "presenter": {"expression": "neutral", "gesture": "explaining"},
                "visual_elements": [],
            },
        ],
    }
    monkeypatch.setattr(ai_analysis, "_call_gemini", lambda prompt: json.dumps(payload))

    storyboard = ai_analysis.analyse_lecture("Loss surface and learning rate.", None, 10.0)
    first, second = storyboard.scenes

    assert "\\n" not in first.slide_overlay_text
    assert first.slide_overlay_text.splitlines() == ["Loss surface", "- downhill", "- small steps"]
    assert first.end_time == pytest.approx(5.0)
    assert second.start_time == pytest.approx(5.0)
    assert second.end_time == pytest.approx(10.0)


def test_storyboard_fills_missing_visual_fields(monkeypatch):
    from app import ai_analysis

    payload = {
        "main_topic": "Neural networks",
        "scenes": [{
            "scene_id": "beat_1",
            "start_time": 0.0,
            "end_time": 12.0,
            "transcript_ref": "Weights and biases",
            "title": "Weights and biases",
            "explanation": "Weights scale inputs; biases shift the result.",
            "motion_intent": "Presenter gestures toward a simple network diagram.",
            "presenter": {"expression": "neutral", "gesture": "explaining"},
            "visual_elements": [{"type": "label", "content": "Weights scale inputs"}],
        }],
    }
    monkeypatch.setattr(ai_analysis, "_call_gemini", lambda prompt: json.dumps(payload))

    scene = ai_analysis.analyse_lecture("Weights and biases.", None, 12.0).scenes[0]

    assert scene.visual_prompt
    assert "Weights" in scene.slide_overlay_text
    assert scene.slide_overlay_text


def test_scene_slide_text_falls_back_to_title_and_explanation():
    text = scene_slide_text({
        "title": "Gradient descent",
        "explanation": "Step downhill along the loss surface.",
    })
    assert text.splitlines()[0] == "Gradient descent"
    assert "loss surface" in text


def test_timeline_normalisation_covers_audio_and_has_no_overlaps():
    timeline = normalise_scene_timeline([
        {"scene_id": "a", "start_time": 3.0, "end_time": 6.0},
        {"scene_id": "b", "start_time": 5.0, "end_time": 9.0},
    ], 12.0)

    assert timeline[0]["start_time"] == 0.0
    assert timeline[-1]["end_time"] == pytest.approx(12.0)
    assert sum(scene["duration"] for scene in timeline) == pytest.approx(12.0)
    for previous, current in zip(timeline, timeline[1:]):
        assert previous["end_time"] <= current["start_time"] + 1e-6


def test_timeline_gap_extends_previous_scene_without_shifting_later_beats():
    timeline = normalise_scene_timeline([
        {"scene_id": "a", "start_time": 0.0, "end_time": 3.0},
        {"scene_id": "b", "start_time": 5.0, "end_time": 8.0},
    ], 10.0)

    assert timeline[0]["end_time"] == pytest.approx(5.0)
    assert timeline[1]["start_time"] == pytest.approx(5.0)
    assert timeline[1]["end_time"] == pytest.approx(10.0)
    assert timeline[1]["duration"] == pytest.approx(5.0)
    assert sum(scene["duration"] for scene in timeline) == pytest.approx(10.0)


def test_static_slide_and_overlay_render(tmp_path):
    scene = {
        "scene_id": "beat_1",
        "start_time": 0.0,
        "end_time": 9.0,
        "title": "Photosynthesis",
        "explanation": "Plants convert light into chemical energy.",
        "slide_overlay_text": "Photosynthesis\n6CO2 + 6H2O -> C6H12O6 + 6O2\nLight becomes sugar",
        "sources": ["K1", "W1"],
    }
    slide_path = render_scene_slide(scene, tmp_path / "slide.png")
    overlay_path = render_text_overlay(scene, tmp_path / "overlay.png")

    slide = Image.open(slide_path)
    overlay = Image.open(overlay_path)
    assert slide.size == (1280, 720)
    assert overlay.size == (1280, 720)
    assert overlay.mode == "RGBA"
    assert slide_path.stat().st_size > 10_000
    assert overlay_path.stat().st_size > 1_000


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_mock_composer_produces_video_with_original_audio(tmp_path):
    from app.animation.ltx_composer import compose_scene_video
    from app.audio import validate_video_output

    audio_path = tmp_path / "lecture.wav"
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1.4",
        str(audio_path),
    ], check=True)

    output_path = tmp_path / "lecture_output.mp4"
    compose_scene_video(
        str(audio_path),
        [{
            "scene_id": "beat_1",
            "start_time": 0.0,
            "end_time": 1.4,
            "title": "Test beat",
            "explanation": "A deterministic slide with the original audio.",
            "slide_overlay_text": "Test beat\nE = mc^2",
            "visual_prompt": "A teacher points at a glowing equation on a whiteboard",
        }],
        str(output_path),
        duration=1.4,
        work_dir=str(tmp_path / "scene_work"),
        mock=True,
    )

    meta = validate_video_output(str(output_path))
    assert meta["video_streams"] == 1
    assert meta["audio_streams"] == 1
    assert meta["duration"] > 0
