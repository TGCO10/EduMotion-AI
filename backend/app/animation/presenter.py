"""
Presenter animation engine.
Generates per-scene SVG frames for the doodle-style male teacher character.
Each scene produces a named SVG file: presenter_scene_{n}.svg
The mouth shapes are driven by lip-sync cues embedded as data attributes
for the front-end or Remotion composition to animate.
"""
import json
import os
from pathlib import Path
from typing import List, Dict, Any


# ── Doodle presenter SVG components ──────────────────────────────────────────

MOUTH_SHAPES = {
    "rest":         "M 44 68 Q 50 70 56 68",          # slight closed line
    "open":         "M 42 66 Q 50 76 58 66",           # wide open
    "mid":          "M 44 66 Q 50 73 56 66",           # speaking mid
    "wide":         "M 40 66 Q 50 78 60 66",           # wide / excited
    "pucker":       "M 46 67 Q 50 71 54 67",           # tight
    "teeth":        "M 44 66 L 56 66 L 56 70 L 44 70 Z",  # teeth show
    "lips_together":"M 44 68 L 56 68",                 # closed lips
}

EXPRESSIONS = {
    "neutral": {"eyebrow_offset": 0, "eye_shape": "normal"},
    "happy": {"eyebrow_offset": -2, "eye_shape": "squint"},
    "thinking": {"eyebrow_offset": 2, "eye_shape": "normal"},
    "excited": {"eyebrow_offset": -4, "eye_shape": "wide"},
    "concerned": {"eyebrow_offset": 4, "eye_shape": "normal"},
}

GESTURE_ARMS = {
    "resting":       '<line x1="30" y1="105" x2="20" y2="135" stroke="#000" stroke-width="4"/>'
                     '<line x1="70" y1="105" x2="80" y2="135" stroke="#000" stroke-width="4"/>',
    "pointing":      '<line x1="30" y1="105" x2="10" y2="90" stroke="#000" stroke-width="4"/>'
                     '<line x1="10" y1="90" x2="2" y2="82" stroke="#000" stroke-width="4"/>'
                     '<line x1="70" y1="105" x2="80" y2="135" stroke="#000" stroke-width="4"/>',
    "explaining":    '<line x1="30" y1="105" x2="15" y2="95" stroke="#000" stroke-width="4"/>'
                     '<line x1="70" y1="105" x2="85" y2="95" stroke="#000" stroke-width="4"/>',
    "raising_hand":  '<line x1="30" y1="105" x2="20" y2="135" stroke="#000" stroke-width="4"/>'
                     '<line x1="70" y1="105" x2="80" y2="75" stroke="#000" stroke-width="4"/>'
                     '<circle cx="80" cy="72" r="5" fill="#000"/>',
    "writing":       '<line x1="30" y1="105" x2="20" y2="135" stroke="#000" stroke-width="4"/>'
                     '<line x1="70" y1="105" x2="85" y2="118" stroke="#000" stroke-width="4"/>',
}


def _build_presenter_svg(
    expression: str,
    gesture: str,
    mouth_shape: str,
    lipsync_cues_json: str,
    scene_id: str,
    start_time: float,
    end_time: float,
) -> str:
    """Build a complete standalone SVG for one presenter scene state."""
    expr = EXPRESSIONS.get(expression, EXPRESSIONS["neutral"])
    brow_dy = expr["eyebrow_offset"]
    eye_shape = expr["eye_shape"]
    mouth_path = MOUTH_SHAPES.get(mouth_shape, MOUTH_SHAPES["rest"])
    arms_svg = GESTURE_ARMS.get(gesture, GESTURE_ARMS["resting"])

    # Eye geometry
    if eye_shape == "wide":
        eye_rx, eye_ry = 7, 8
    elif eye_shape == "squint":
        eye_rx, eye_ry = 7, 4
    else:
        eye_rx, eye_ry = 7, 7

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg"
     viewBox="0 0 100 200" width="200" height="400"
     id="presenter_{scene_id}"
     data-start="{start_time}" data-end="{end_time}"
     data-lipsync='{lipsync_cues_json}'>

  <!-- Body -->
  <rect x="22" y="100" width="56" height="70" fill="white" stroke="#000" stroke-width="3"/>

  <!-- Tie -->
  <polygon points="50,105 46,120 50,130 54,120" fill="#000"/>

  <!-- Head -->
  <ellipse cx="50" cy="55" rx="28" ry="30" fill="white" stroke="#000" stroke-width="3"/>

  <!-- Hair (doodle lines) -->
  <line x1="30" y1="30" x2="25" y2="23" stroke="#000" stroke-width="2.5"/>
  <line x1="40" y1="26" x2="38" y2="18" stroke="#000" stroke-width="2.5"/>
  <line x1="50" y1="25" x2="50" y2="17" stroke="#000" stroke-width="2.5"/>
  <line x1="60" y1="26" x2="62" y2="18" stroke="#000" stroke-width="2.5"/>
  <line x1="70" y1="30" x2="75" y2="23" stroke="#000" stroke-width="2.5"/>

  <!-- Eyebrows -->
  <line x1="37" y1="{43 + brow_dy}" x2="45" y2="{41 + brow_dy}" stroke="#000" stroke-width="2.5"/>
  <line x1="55" y1="{41 + brow_dy}" x2="63" y2="{43 + brow_dy}" stroke="#000" stroke-width="2.5"/>

  <!-- Eyes -->
  <ellipse class="eye-left" cx="41" cy="52" rx="{eye_rx}" ry="{eye_ry}" fill="white" stroke="#000" stroke-width="2"/>
  <circle cx="41" cy="52" r="3" fill="#000"/>
  <ellipse class="eye-right" cx="59" cy="52" rx="{eye_rx}" ry="{eye_ry}" fill="white" stroke="#000" stroke-width="2"/>
  <circle cx="59" cy="52" r="3" fill="#000"/>

  <!-- Nose -->
  <path d="M 48 57 Q 50 63 52 57" stroke="#000" stroke-width="1.5" fill="none"/>

  <!-- Mouth (driven by lip-sync) -->
  <path class="mouth" d="{mouth_path}" stroke="#000" stroke-width="2" fill="none"/>

  <!-- Neck -->
  <rect x="44" y="82" width="12" height="20" fill="white" stroke="#000" stroke-width="2"/>

  <!-- Arms -->
  {arms_svg}

  <!-- Legs -->
  <line x1="37" y1="170" x2="33" y2="195" stroke="#000" stroke-width="4"/>
  <line x1="63" y1="170" x2="67" y2="195" stroke="#000" stroke-width="4"/>
  <rect x="28" y="193" width="10" height="6" fill="#000"/>
  <rect x="62" y="193" width="10" height="6" fill="#000"/>
</svg>"""
    return svg


def generate_presenter_frames(
    scenes: List[Dict[str, Any]],
    lipsync_cues: List[Dict[str, Any]],
    output_dir: str,
):
    """
    Generate one SVG presenter frame per scene.
    Each SVG embeds the lip-sync cue data for that scene's time range.
    """
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    for idx, scene in enumerate(scenes):
        scene_id = scene.get("scene_id", f"scene_{idx+1}")
        start_time = scene.get("start_time", 0.0)
        end_time = scene.get("end_time", start_time + 10.0)

        presenter = scene.get("presenter", {})
        expression = presenter.get("expression", "neutral")
        gesture = presenter.get("gesture", "resting")

        # Determine default mouth shape from first cue at scene start
        default_mouth = "rest"
        for cue in lipsync_cues:
            if cue["time"] >= start_time:
                default_mouth = cue["mouth_shape"]
                break

        # Embed only cues within this scene's time range
        scene_cues = [
            c for c in lipsync_cues
            if start_time <= c["time"] <= end_time
        ]
        cues_json = json.dumps(scene_cues)

        svg_content = _build_presenter_svg(
            expression=expression,
            gesture=gesture,
            mouth_shape=default_mouth,
            lipsync_cues_json=cues_json,
            scene_id=scene_id,
            start_time=start_time,
            end_time=end_time,
        )

        out_path = Path(output_dir) / f"presenter_{scene_id}.svg"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(svg_content)
