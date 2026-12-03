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
    data: Dict[str, Any] = Field(default_factory=dict)
    source: str = ""


class ScenePresenter(BaseModel):
    expression: str = "neutral"
    gesture: str = "explaining"
    head_movement: str = "tilt"
    camera: str = "medium"
    energy: str = "normal"


class SceneCamera(BaseModel):
    shot_type: str = "medium"
    movement: str = "static"
    angle: str = "eye_level"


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
    # LTX-Video sees only the visual description. Crisp teaching text is rendered
    # separately by Pillow/FFmpeg so letters and formulas never get garbled.
    visual_prompt: str = ""
    slide_overlay_text: str = ""
    sources: List[str] = Field(default_factory=list)
    # ── Visual director fields (optional; normalised with safe defaults) ────
    visual_type: str = ""
    camera: SceneCamera = Field(default_factory=SceneCamera)
    animation_prompt: str = ""
    reference_image_prompt: str = ""
    render_config: Dict[str, Any] = Field(default_factory=dict)


class SourceRef(BaseModel):
    label: str
    title: str = ""
    url: str = ""
    kind: str = "document"
    locator: str = ""


class StoryboardData(BaseModel):
    main_topic: str
    scenes: List[Scene]
    sources: List[SourceRef] = Field(default_factory=list)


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

VISUAL DIRECTION (HYBRID DOCUMENTARY):
- Default to a presenter-free, cinematic educational film. The presenter fields
  exist for the optional legacy renderer and are ignored by the primary pipeline.
- Choose ONE visual_type per beat:
  cinematic_video (selective, high-value moving shot), animated_image (a still
  with deliberate camera movement), motion_graphic (kinetic typography/shapes),
  diagram (process, hierarchy, cause/effect), chart (data), timeline (history or
  steps), map (geographic/spatial), existing_broll (only if an owned clip fits),
  minimal_title (restrained section card).
- Use cinematic_video for at most 1-3 beats in a normal lecture. Prefer diagram,
  chart, timeline or motion_graphic when the beat teaches a structure, process,
  number or relationship. Never request a video for a simple list.
- CAMERA: choose shot_type (wide | medium | close_up | macro | aerial | top_down),
  movement (slow_push_in | pull_out | pan_left | pan_right | tilt | orbit |
  tracking | static) and angle (eye_level | low_angle | high_angle | top_down).
  Vary adjacent shots; keep the same lecture-level palette and lighting.
- animation_prompt describes how a still image or diagram should move, for
  example "slow push toward the second tier while its connector draws".
- reference_image_prompt describes a clean, reusable still image for visual
  consistency. It must contain no text.
- scene_transition: cut | dissolve | match_cut | wipe | fade. Use dissolve for
  idea shifts and cut for fast comparisons; never randomise transitions.
- visual_prompt must describe ONE coherent shot with lighting, composition,
  subjects and motion. No words, numbers, formulas, captions, logos or UI.
- Do not fabricate evidence, dates, labels, charts or numbers. Prefer content
  that is explicitly stated in the transcript or knowledge context.
- Keep a consistent visual language across beats: same palette, lighting,
  recurring objects and camera grammar.

BOARD CONTENT:
The board must TEACH, not decorate. Use real terms, numbers, equations, steps
and cause/effect relationships taken from the transcript or knowledge context.
- Give each beat a short title (max 8 words) and an explanation of 1-2 sentences
  that a learner could follow without hearing the audio.
- visual_elements types: title | label | diagram | equation | list | chart |
  highlight | arrow | character | flowchart | timeline | comparison | metric |
  quote | callout
- Each element needs concise content (max 90 chars), optional one-line detail,
  and reveal_at: a number from 0.0 to 0.85 showing the fraction of the beat at
  which it should appear. Reveal elements progressively in teaching order.
- Use "diagram" for simple chains (e.g. "Light -> Chlorophyll -> Sugar"),
  "flowchart" for multi-step processes, "timeline" for chronological events,
  "comparison" for two ideas side by side, "metric" for one important number,
  "quote" for a short source quote, "equation" for formulas, "list" for items,
  and "chart" for quantitative comparisons.
- Use the optional "data" object for structured visuals. For example:
  chart: {"labels": ["A", "B"], "values": [30, 70]}
  timeline: {"events": [{"label": "1990", "detail": "..."}, ...]}
  flowchart: {"steps": ["Step 1", "Step 2", "Step 3"]}
  comparison: {"left": {"title": "...", "points": ["..."]},
               "right": {"title": "...", "points": ["..."]}}
  metric: {"value": "78%", "label": "efficiency"}
- Use "character" only when another uploaded character should react; put the
  character's name/label in content.
- animation_instructions should describe the continuous camera and board motion.

VISUAL GENERATION (LTX-VIDEO) AND TEXT OVERLAY:
- visual_prompt describes ONLY the moving illustration for this beat: the setting,
  characters, objects, actions, camera movement and mood. It must contain NO text,
  letters, numbers, formulas, captions, logos or readable UI. Write it as a visual
  scene a video model can draw, for example: "a friendly teacher points at a
  glowing leaf while sunlight particles flow into a simple plant, soft whiteboard
  doodle, gentle push-in". Never put an equation or a bullet list in visual_prompt.
- slide_overlay_text is the exact crisp text a deterministic Pillow/FFmpeg layer
  will draw over the visual. Use 1-5 short lines separated by real newlines: a
  title, a key formula, a definition, or 2-4 bullet points. Keep it under 220
  characters. Put every formula and every number here, never in visual_prompt.
- The visual and the text must teach the same idea, but they must not duplicate
  the whole explanation. The generated animation is the background; the overlay
  is the readable teaching layer.

KNOWLEDGE AND CITATIONS:
- A knowledge-base context may be supplied with labels such as [K1] and [W1].
- Prefer its verified facts, numbers and definitions. Never invent a citation.
- When an element uses a specific source, set "source": "K1". Add every label
  used by the beat to the beat's "sources" array.
- The top-level "sources" array must contain one object for each label you use:
  {"label": "K1", "title": "...", "url": "...", "kind": "document|web", "locator": "..."}.

Return ONLY valid JSON in this exact schema:
{
  "main_topic": "string",
  "sources": [{"label": "K1", "title": "...", "url": "", "kind": "document", "locator": "Page 2"}],
  "scenes": [
    {
      "scene_id": "beat_1",
      "start_time": 0.0,
      "end_time": 42.0,
      "transcript_ref": "exact short quote",
      "title": "Short chapter title",
      "explanation": "One or two teaching sentences.",
      "motion_intent": "Continuous action description",
      "visual_type": "animated_image",
      "camera": {"shot_type": "medium", "movement": "slow_push_in", "angle": "eye_level"},
      "animation_prompt": "Slow push toward the leaf while light particles drift downward",
      "reference_image_prompt": "A clean still of a leaf and sunlight, no text",
      "visual_prompt": "Teacher gestures beside a simple glowing plant; sunlight particles flow into the leaves; doodle whiteboard, gentle push-in, no text",
      "slide_overlay_text": "Photosynthesis\\n6CO2 + 6H2O -> C6H12O6 + 6O2\\nLight energy becomes chemical energy",
      "presenter": {
        "expression": "neutral", "gesture": "explaining",
        "head_movement": "tilt", "camera": "medium", "energy": "normal"
      },
      "visual_elements": [
        {"type": "flowchart", "content": "Input -> Process -> Output",
         "position": "center", "detail": "", "reveal_at": 0.1,
         "data": {"steps": ["Input", "Process", "Output"]}, "source": "K1"}
      ],
      "sources": ["K1"],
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
        "sources": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "title": {"type": "string"},
                    "url": {"type": "string"},
                    "kind": {"type": "string"},
                    "locator": {"type": "string"},
                },
                "required": ["label"],
            },
        },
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
                    "visual_type": {"type": "string"},
                    "camera": {
                        "type": "object",
                        "properties": {
                            "shot_type": {"type": "string"},
                            "movement": {"type": "string"},
                            "angle": {"type": "string"},
                        },
                    },
                    "animation_prompt": {"type": "string"},
                    "reference_image_prompt": {"type": "string"},
                    "visual_prompt": {"type": "string"},
                    "slide_overlay_text": {"type": "string"},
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
                                "data": {"type": "object"},
                                "source": {"type": "string"},
                            },
                            "required": ["type", "content"],
                        },
                    },
                    "sources": {"type": "array", "items": {"type": "string"}},
                    "animation_instructions": {"type": "string"},
                    "scene_transition": {"type": "string"},
                    "educational_emphasis": {"type": "string"},
                },
                "required": [
                    "scene_id", "start_time", "end_time", "transcript_ref",
                    "visual_prompt", "slide_overlay_text",
                ],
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


_FORMULA_HINT = re.compile(r"[=^_\\]|\b\d+\s*[+\-*/]\s*\d+")


def _fallback_visual_prompt(scene: Scene) -> str:
    """Build a text-free LTX prompt when the model omits ``visual_prompt``."""
    candidates = [scene.title, scene.motion_intent]
    clean = []
    for candidate in candidates:
        text = re.sub(r"\s+", " ", str(candidate or "")).strip()
        if not text:
            continue
        # Do not leak equations or number-heavy captions into a diffusion prompt.
        if _FORMULA_HINT.search(text) or len(re.findall(r"\d", text)) >= 3:
            continue
        clean.append(text)
    if not clean:
        clean.append("A friendly teacher gestures beside a simple doodle diagram of the current idea")
    return ". ".join(dict.fromkeys(clean))[:900]


def _fallback_slide_overlay_text(scene: Scene) -> str:
    """Build a readable teaching overlay when the model omits it."""
    lines: List[str] = []
    if scene.title.strip():
        lines.append(scene.title.strip())
    if scene.explanation.strip():
        lines.append(scene.explanation.strip())
    if len(lines) < 2:
        for element in scene.visual_elements:
            if element.type == "character" or not element.content.strip():
                continue
            lines.append(element.content.strip())
            if len(lines) >= 4:
                break
    return "\n".join(dict.fromkeys(line for line in lines if line))[:500]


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
        scene.visual_elements = scene.visual_elements[:9]
        for element in scene.visual_elements:
            element.content = element.content[:180]
            element.detail = element.detail[:220]
            element.source = element.source[:40]
            element.reveal_at = min(0.85, max(0.0, float(element.reveal_at)))
            if not isinstance(element.data, dict):
                element.data = {}
        scene.sources = [str(label)[:40] for label in scene.sources[:8]]
        scene.title = scene.title[:120] or scene.educational_emphasis[:120] or f"Chapter {idx + 1}"
        scene.explanation = scene.explanation[:600] or scene.educational_emphasis[:600]
        scene.visual_prompt = scene.visual_prompt.strip()[:900] or _fallback_visual_prompt(scene)
        overlay = scene.slide_overlay_text.strip().replace("\\n", "\n")[:500]
        scene.slide_overlay_text = overlay or _fallback_slide_overlay_text(scene)
        scene.visual_type = (scene.visual_type or "").strip().lower()[:40]
        scene.camera.shot_type = (scene.camera.shot_type or "medium").strip().lower()[:20]
        scene.camera.movement = (scene.camera.movement or "static").strip().lower()[:30]
        scene.camera.angle = (scene.camera.angle or "eye_level").strip().lower()[:20]
        scene.animation_prompt = (
            scene.animation_prompt or scene.motion_intent or ""
        ).strip()[:500]
        scene.reference_image_prompt = scene.reference_image_prompt.strip()[:500]
        if not isinstance(scene.render_config, dict):
            scene.render_config = {}

    scenes[0].start_time = 0.0
    # Close gaps and force full coverage without overlapping.
    for idx in range(len(scenes) - 1):
        if scenes[idx + 1].start_time < scenes[idx].end_time:
            scenes[idx + 1].start_time = scenes[idx].end_time
        elif scenes[idx + 1].start_time > scenes[idx].end_time:
            # Extend the earlier visual so later transcript timings do not shift.
            scenes[idx].end_time = scenes[idx + 1].start_time
        if scenes[idx + 1].end_time <= scenes[idx + 1].start_time:
            scenes[idx + 1].end_time = min(duration, scenes[idx + 1].start_time + 0.5)
    scenes[-1].end_time = duration
    for idx in range(len(scenes) - 2, -1, -1):
        scenes[idx].end_time = min(scenes[idx].end_time, scenes[idx + 1].start_time)
        if scenes[idx].end_time <= scenes[idx].start_time:
            scenes[idx].end_time = scenes[idx + 1].start_time

    data.scenes = scenes
    data.sources = data.sources[:20]
    for source in data.sources:
        source.label = source.label[:40]
        source.title = source.title[:300]
        source.url = source.url[:1000]
        source.kind = source.kind[:40] or "document"
        source.locator = source.locator[:120]
    return data


def analyse_lecture(
    transcript_text: str,
    document_context: Optional[str],
    duration_seconds: float,
    transcript_segments: Optional[List[Dict[str, Any]]] = None,
    knowledge_context: Optional[str] = None,
    research_context: Optional[str] = None,
    research_sources: Optional[List[Dict[str, Any]]] = None,
) -> StoryboardData:
    """Send the transcript to Gemini and return a validated continuous timeline."""
    context_parts = []
    if document_context:
        context_parts.append(f"## Supporting Document Context\n{document_context[:6000]}")
    if knowledge_context:
        context_parts.append(f"## Knowledge Base Context (cite these labels)\n{knowledge_context[:12000]}")
    if research_context:
        context_parts.append(f"## Current Web Research (cite these labels)\n{research_context[:6000]}")
    context_section = ("\n\n" + "\n\n".join(context_parts)) if context_parts else ""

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
        storyboard = _normalise_storyboard(StoryboardData.model_validate(data), duration_seconds)
        if research_sources and not storyboard.sources:
            storyboard.sources = [SourceRef(**{
                "label": str(item.get("label", "")),
                "title": str(item.get("title", "")),
                "url": str(item.get("url", "")),
                "kind": str(item.get("kind", "web")),
                "locator": str(item.get("locator", "")),
            }) for item in research_sources if isinstance(item, dict) and item.get("label")]
        return storyboard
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
            visual_prompt=(
                "A friendly teacher gestures beside a simple doodle diagram while soft "
                "particles and arrows animate the current idea, whiteboard illustration, "
                "gentle push-in"
            ),
            slide_overlay_text=(
                f"{topic_title if i == 0 else f'Part {i + 1}'}\n{excerpt[:180]}"
            ),
            visual_type=["animated_image", "diagram", "motion_graphic", "chart"][i % 4],
            camera=SceneCamera(
                shot_type=["wide", "medium", "close_up", "top_down"][i % 4],
                movement=["slow_push_in", "pan_right", "static", "pull_out"][i % 4],
                angle=["eye_level", "eye_level", "low_angle", "top_down"][i % 4],
            ),
            animation_prompt="Slow, deliberate camera movement with progressive reveals.",
        ))

    return StoryboardData(
        main_topic=f"[OFFLINE DEMO] {topic_title} ({int(duration)}s)",
        scenes=scenes,
    )
