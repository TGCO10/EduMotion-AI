"""Tests for the frame-by-frame animated renderer and avatar settings."""
from PIL import Image

from app.animation.avatar import normalize_avatar_config
from app.animation.video import AnimatedVideoRenderer


SCENES = [{
    "scene_id": "scene_1",
    "start_time": 0.0,
    "end_time": 3.0,
    "presenter": {"expression": "happy", "gesture": "explaining", "head_movement": "nod"},
    "visual_elements": [
        {"type": "title", "content": "Photosynthesis"},
        {"type": "label", "content": "Plants convert light into energy"},
    ],
    "educational_emphasis": "Light becomes chemical energy",
}]


def test_avatar_config_is_normalised():
    config = normalize_avatar_config({
        "style": "SCIENTIST",
        "shirt_color": "not-a-colour",
        "accent_color": "#00ff00",
        "motion": "wild",
    })
    assert config["style"] == "scientist"
    assert config["shirt_color"] == "#2F6FED"
    assert config["accent_color"] == "#00FF00"
    assert config["motion"] == "normal"
    assert config["presenter_mode"] == "auto"
    assert config["mouth_x"] == 0.5
    assert len(config) >= 7


def test_animated_frames_have_colour_and_motion():
    renderer = AnimatedVideoRenderer(
        scenes=SCENES,
        lipsync_cues=[
            {"time": 0.0, "mouth_shape": "rest"},
            {"time": 0.4, "mouth_shape": "open"},
            {"time": 0.8, "mouth_shape": "wide"},
        ],
        avatar_config={"style": "teacher", "background_theme": "ocean"},
    )

    first_bytes = renderer.render_frame(0.2).tobytes()
    second_bytes = renderer.render_frame(0.9).tobytes()
    first = Image.frombytes("RGB", (1280, 720), first_bytes)

    assert first.size == (1280, 720)
    # A black-and-white slideshow would never produce this many distinct colours.
    assert len(first.getcolors(maxcolors=2_000_000) or []) > 50
    assert first_bytes != second_bytes
    assert renderer._mouth_state(0.2) != renderer._mouth_state(0.9)


def test_structured_visuals_tolerate_model_formatted_numbers():
    renderer = AnimatedVideoRenderer(
        scenes=[{
            "scene_id": "structured",
            "start_time": 0.0,
            "end_time": 4.0,
            "presenter": {"expression": "neutral", "gesture": "pointing"},
            "visual_elements": [
                {
                    "type": "chart",
                    "content": "",
                    "data": {"labels": ["Before", "After"], "values": ["40%", "1,200"]},
                },
                {
                    "type": "list",
                    "content": "First step\\nSecond step",
                },
            ],
        }],
        lipsync_cues=[],
    )

    frame = renderer.render_frame(1.0)
    assert frame.size == (1280, 720)
    assert len(frame.getcolors(maxcolors=2_000_000) or []) > 30
