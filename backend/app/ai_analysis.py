"""
AI analysis module: Gemini-based lecture understanding and editorial timeline
generation using the current google-genai SDK.

The stored field is still called ``scenes`` for compatibility, but each item is
now a *timing beat on one continuous video*, not a hard-cut slide.
"""
import json
import math
import os
import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, ValidationError

from .gemini import DEFAULT_GEMINI_MODEL, extract_json, generate_json, get_client


GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
ALLOW_OFFLINE_FALLBACK = os.getenv("ALLOW_OFFLINE_FALLBACK", "true").lower() == "true"


class VisualElement(BaseModel):
    type: str
    content: str
    position: str = "center"
    detail: str = ""
    reveal_at: float = Field(0.0, ge=0.0, le=1.0)


class ScenePresenter(BaseModel):
    expression: str = "neutral"
    gesture: str = "explaining"
    head_movement: str = "tilt"
    camera: str = "medium"
    energy: str = "normal"


class Scene(BaseModel):
    """A continuous-timeline beat (legacy name preserved for stored data)."""
    scene_id: str
    start_time: float
    end_time: float
    transcript_ref: str
    presenter: ScenePresenter = Field(default_factory=ScenePresenter)
    visual_elements: List[VisualElement] = Field(default_factory=list)
    animation_instructions: str = ""
    scene_transition: str = "dissolve"
    educational_emphasis: str = ""
    title: str = ""
    explanation: str = ""
    motion_intent: str = ""


class StoryboardData(BaseModel):
    main_topic: str
    scenes: List[Scene]


STORYBOARD_SYSTEM_PROMPT = """
You are a senior video editor and visual lesson designer. You are given a lecture
transcript (with optional timed segments) and supporting notes. Create the
annotation timeline for ONE continuous, professionally edited explainer video.

CRITICAL EDITORIAL RULES:
- This is NOT a five-slide presentation. Do not default to five beats.
- Choose the number of beats from the lecture's real structure: 1-3 for a short
  single idea, 4-8 for a normal lecture, up to 12 for a long multi-part lesson.
  Use fewer beats when the explanation is simple; use more only when the topic
  genuinely changes.
- Beats are timing cues only. The presenter and camera never reset at a beat.
  Use "dissolve" or "continuous" transitions, never "cut" unless the lecturer
  explicitly changes topic.
- Beats must be contiguous, non-overlapping and cover the whole audio duration.
  The first beat starts at 0.0 and the last ends at the audio duration.
- Map beats to actual moments in the transcript. Quote a short exact phrase in
  transcript_ref. If timed segments are supplied, align start_time/end_time to them.

PRESENTER / CAMERA:
- presenter.expression: neutral | happy | thinking | excited | concerned
- presenter.gesture: resting | pointing | explaining | raising_hand | writing
- presenter.head_movement: still | nod | shake | tilt
- presenter.camera: wide | medium | close | push | pull | pan_left | pan_right
- presenter.energy: calm | normal | energetic
- motion_intent describes one continuous physical action, e.g. "lean toward the
  board while the second term appears". Never describe a loop.

BOARD CONTENT:
The board must TEACH, not decorate. Use real terms, numbers, equations, steps
and cause/effect relationships taken from the transcript or documents.
- Give each beat a short title (max 8 words) and an explanation of 1-2 sentences
  that a learner could follow without hearing the audio.
- visual_elements types: title | label | diagram | equation | list | chart |
  highlight | arrow | character
- Each element needs concise content (max 90 chars), optional one-line detail,
  and reveal_at: a number from 0.0 to 0.85 showing the fraction of the beat at
  which it should appear. Reveal elements progressively in teaching order.
- Use "diagram" for processes with arrows (e.g. "Light -> Chlorophyll -> Sugar"),
  "equation" for formulas, "list" for enumerating items, "chart" for comparisons.
- Use "character" only when another uploaded character should react; put the
  character's name/label in content.
- animation_instructions should describe the continuous camera and board motion.

Return ONLY valid JSON in this exact schema:
{
  "main_topic": "string",
  "scenes": [
    {
      "scene_id": "beat_1",
      "start_time": 0.0,
      "end_time": 42.0,
      "transcript_ref": "exact short quote",
      "title": "Short chapter title",
      "explanation": "One or two teaching sentences.",
      "motion_intent": "Continuous action description",
      "presenter": {
        "expression": "neutral", "gesture": "explaining",
        "head_movement": "tilt", "camera": "medium", "energy": "normal"
      },
      "visual_elements": [
        {"type": "title", "content": "...", "position": "top",
         "detail": "", "reveal_at": 0.0}
      ],
      "animation_instructions": "Camera pushes in as the diagram builds.",
      "scene_transition": "dissolve",
      "educational_emphasis": "The single key takeaway"
    }
  ]
}
"""


STORYBOARD_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "main_topic": {"type": "string"},
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "scene_id": {"type": "string"},
                    "start_time": {"type": "number"},
                    "end_time": {"type": "number"},
                    "transcript_ref": {"type": "string"},
                    "title": {"type": "string"},
                    "explanation": {"type": "string"},
                    "motion_intent": {"type": "string"},
                    "presenter": {
                        "type": "object",
                        "properties": {
                            "expression": {"type": "string"},
                            "gesture": {"type": "string"},
                            "head_movement": {"type": "string"},
                            "camera": {"type": "string"},
                            "energy": {"type": "string"},
                        },
                        "required": ["expression", "gesture"],
                    },
                    "visual_elements": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "type": {"type": "string"},
                                "content": {"type": "string"},
                                "position": {"type": "string"},
                                "detail": {"type": "string"},
                                "reveal_at": {"type": "number"},
                            },
                            "required": ["type", "content"],
                        },
                    },
                    "animation_instructions": {"type": "string"},
                    "scene_transition": {"type": "string"},
                    "educational_emphasis": {"type": "string"},
                },
                "required": ["scene_id", "start_time", "end_time", "transcript_ref"],
            },
        },
    },
    "required": ["main_topic", "scenes"],
}


def _call_gemini(prompt: str) -> str:
    """Call Gemini with the google-genai SDK and return raw JSON text."""
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY not configured. Set it in .env to enable AI timeline generation."
        )

    try:
        client = get_client(GEMINI_API_KEY)
        return generate_json(
            client,
            GEMINI_MODEL,
            prompt,
            temperature=0.35,
            response_schema=STORYBOARD_SCHEMA,
        )
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Gemini storyboard generation failed: {exc}") from exc


def _extract_json(text: str) -> str:
    """Extract the first JSON object/array from an LLM response."""
    return extract_json(text)


def _parse_time(value: Any) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "0").strip()
    try:
        return float(text)
    except ValueError:
        pass
    parts = text.split(":")
    try:
        numbers = [float(p) for p in parts]
    except ValueError:
        return 0.0
    if len(numbers) == 2:
        return numbers[0] * 60 + numbers[1]
    if len(numbers) == 3:
        return numbers[0] * 3600 + numbers[1] * 60 + numbers[2]
    return numbers[-1]


def _normalise_storyboard(data: StoryboardData, duration: float) -> StoryboardData:
    """Make AI output safe for a continuous render (coverage, order, limits)."""
    duration = max(float(duration or 0), 1.0)
    scenes = sorted(data.scenes, key=lambda s: s.start_time)[:14]
    if not scenes:
        scenes = [Scene(
            scene_id="beat_1", start_time=0.0, end_time=duration,
            transcript_ref=data.main_topic, title=data.main_topic[:60],
        )]

    for idx, scene in enumerate(scenes):
        scene.start_time = max(0.0, float(scene.start_time))
        scene.end_time = max(scene.start_time + 0.5, float(scene.end_time))
        if scene.scene_transition.lower() in ("cut", "wipe"):
            scene.scene_transition = "dissolve"
        scene.visual_elements = scene.visual_elements[:8]
        for element in scene.visual_elements:
            element.content = element.content[:180]
            element.detail = element.detail[:220]
            element.reveal_at = min(0.85, max(0.0, float(element.reveal_at)))
        scene.title = scene.title[:120] or scene.educational_emphasis[:120] or f"Chapter {idx + 1}"
        scene.explanation = scene.explanation[:600] or scene.educational_emphasis[:600]

    scenes[0].start_time = 0.0
    # Close gaps and force full coverage without overlapping.
    for idx in range(len(scenes) - 1):
        if scenes[idx + 1].start_time < scenes[idx].end_time:
            scenes[idx + 1].start_time = scenes[idx].end_time
        if scenes[idx + 1].end_time <= scenes[idx + 1].start_time:
            scenes[idx + 1].end_time = min(duration, scenes[idx + 1].start_time + 0.5)
    scenes[-1].end_time = duration
    for idx in range(len(scenes) - 2, -1, -1):
        scenes[idx].end_time = min(scenes[idx].end_time, scenes[idx + 1].start_time)
        if scenes[idx].end_time <= scenes[idx].start_time:
            scenes[idx].end_time = scenes[idx + 1].start_time

    data.scenes = scenes
    return data


def analyse_lecture(
    transcript_text: str,
    document_context: Optional[str],
    duration_seconds: float,
    transcript_segments: Optional[List[Dict[str, Any]]] = None,
) -> StoryboardData:
    """Send the transcript to Gemini and return a validated continuous timeline."""
    context_section = ""
    if document_context:
        context_section = f"\n\n## Supporting Document Context\n{document_context[:6000]}"

    segment_section = ""
    if transcript_segments:
        lines = []
        for segment in transcript_segments[:120]:
            if not isinstance(segment, dict):
                continue
            lines.append(
                f"[{_parse_time(segment.get('start')):.1f}-{_parse_time(segment.get('end')):.1f}] "
                f"{str(segment.get('text') or '')[:300]}"
            )
        if lines:
            segment_section = "\n\n## Timed Transcript Segments\n" + "\n".join(lines)

    prompt = (
        STORYBOARD_SYSTEM_PROMPT
        + f"\n\n## Full Transcript (audio duration: {duration_seconds:.1f}s)\n"
        + transcript_text[:18000]
        + segment_section
        + context_section
    )

    try:
        raw = _call_gemini(prompt)
        data = json.loads(_extract_json(raw))
        return _normalise_storyboard(StoryboardData.model_validate(data), duration_seconds)
    except (RuntimeError, json.JSONDecodeError, ValidationError) as exc:
        if not ALLOW_OFFLINE_FALLBACK:
            raise
        print(f"[ai_analysis] Gemini unavailable ({exc}); using offline demo timeline.")
        return _offline_storyboard(transcript_text, duration_seconds, document_context)


def _offline_storyboard(
    transcript_text: str,
    duration_seconds: float,
    document_context: Optional[str],
) -> StoryboardData:
    """Deterministic, clearly-labelled demo timeline when Gemini is unavailable."""
    words = " ".join((transcript_text or "").split())
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", words) if s.strip()] or ["Lecture content"]
    duration = max(float(duration_seconds or 0), 1.0)
    # Variable pacing: short lectures get few beats, long lectures get more,
    # but never an arbitrary fixed five.
    beat_count = max(1, min(9, math.ceil(duration / 14.0)))
    beat_duration = duration / beat_count
    topic = (document_context or "").strip().splitlines()
    topic_title = topic[0][:70] if topic else "Lecture overview"

    scenes: List[Scene] = []
    for i in range(beat_count):
        start = round(i * beat_duration, 2)
        end = round((i + 1) * beat_duration, 2)
        excerpt = sentences[i % len(sentences)][:180]
        scenes.append(Scene(
            scene_id=f"beat_{i + 1}",
            start_time=start,
            end_time=end,
            transcript_ref=excerpt,
            presenter=ScenePresenter(
                expression="neutral", gesture="explaining", head_movement="tilt",
                camera=["medium", "push", "wide", "close"][i % 4], energy="normal",
            ),
            visual_elements=[
                {"type": "title", "content": topic_title if i == 0 else f"Part {i + 1}", "reveal_at": 0.0},
                {"type": "label", "content": excerpt[:90], "detail": "Demo content — configure Gemini for real analysis", "reveal_at": 0.25},
            ],
            animation_instructions="Continuous camera motion; board elements reveal progressively.",
            scene_transition="dissolve",
            educational_emphasis=excerpt[:100],
            title=topic_title if i == 0 else f"Part {i + 1}",
            explanation=excerpt[:300],
            motion_intent="Presenter leans toward the board while the next idea appears.",
        ))

    return StoryboardData(
        main_topic=f"[OFFLINE DEMO] {topic_title} ({int(duration)}s)",
        scenes=scenes,
    )
