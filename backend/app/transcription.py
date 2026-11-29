"""
Speech-to-text adapter.
Supports:
  - Gemini multimodal transcription via the current google-genai SDK (primary)
  - Whisper (local fallback)
Provider is selected by TRANSCRIPTION_PROVIDER env var: 'gemini' | 'whisper'
"""
import os
import json
from typing import Dict, Any

from .gemini import (
    DEFAULT_GEMINI_MODEL,
    delete_file,
    extract_json,
    generate_json,
    get_client,
    upload_audio,
)


TRANSCRIPTION_PROVIDER = os.getenv("TRANSCRIPTION_PROVIDER", "gemini")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
# When no speech-to-text provider is configured, keep a clearly-labelled offline
# demo transcript so the rest of the pipeline can still be exercised locally.
ALLOW_OFFLINE_FALLBACK = os.getenv("ALLOW_OFFLINE_FALLBACK", "true").lower() == "true"


TRANSCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "language": {"type": "string"},
        "full_text": {"type": "string"},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                    "text": {"type": "string"},
                    "confidence": {"type": "number"},
                },
                "required": ["start", "end", "text"],
            },
        },
    },
    "required": ["language", "full_text", "segments"],
}


def _seconds(value: Any) -> float:
    """Accept numeric seconds or MM:SS strings from the model."""
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        parts = value.strip().split(":")
        try:
            if len(parts) == 2:
                return float(parts[0]) * 60 + float(parts[1])
            if len(parts) == 3:
                return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
            return float(parts[0])
        except ValueError:
            return 0.0
    return 0.0


def _transcribe_with_gemini(audio_path: str) -> Dict[str, Any]:
    """
    Transcribe audio with Gemini's multimodal API using the google-genai SDK.
    Returns {full_text, language, segments, provider}.
    """
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY not set. Cannot transcribe. "
            "Set GEMINI_API_KEY in .env or use TRANSCRIPTION_PROVIDER=whisper."
        )

    prompt = (
        "Transcribe this lecture audio exactly as spoken. Return a JSON object only:\n"
        '{"language": "en", "full_text": "...", '
        '"segments": [{"start": 0.0, "end": 5.2, "text": "...", "confidence": 0.98}]}\n'
        "Use seconds (floating point numbers) for start and end. "
        "Do not summarise, translate or add commentary."
    )

    uploaded = None
    client = None
    try:
        client = get_client(GEMINI_API_KEY)
        uploaded = upload_audio(client, audio_path)
        raw = generate_json(
            client,
            GEMINI_MODEL,
            [prompt, uploaded],
            temperature=0.1,
            response_schema=TRANSCRIPT_SCHEMA,
        )
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Gemini transcription failed: {exc}") from exc
    finally:
        delete_file(client, uploaded)

    try:
        data = json.loads(extract_json(raw))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Gemini returned invalid transcript JSON: {exc}") from exc

    if not isinstance(data, dict) or not isinstance(data.get("full_text"), str):
        raise RuntimeError("Gemini returned a transcript without a valid full_text field.")

    segments = []
    if isinstance(data.get("segments"), list):
        for item in data["segments"]:
            if not isinstance(item, dict):
                continue
            start = _seconds(item.get("start"))
            end = _seconds(item.get("end"))
            if end < start:
                end = start
            segment = {
                "start": start,
                "end": end,
                "text": str(item.get("text", "")).strip(),
            }
            if isinstance(item.get("confidence"), (int, float)):
                segment["confidence"] = float(item["confidence"])
            segments.append(segment)

    return {
        "language": str(data.get("language") or "unknown"),
        "full_text": data["full_text"].strip(),
        "segments": segments,
        "provider": "gemini",
    }


def _transcribe_with_whisper(audio_path: str) -> Dict[str, Any]:
    """
    Use OpenAI Whisper (local) for transcription.
    Requires: pip install openai-whisper
    """
    try:
        import whisper
    except ImportError:
        raise RuntimeError(
            "openai-whisper not installed. Run: pip install openai-whisper\n"
            "Or set TRANSCRIPTION_PROVIDER=gemini and configure GEMINI_API_KEY."
        )

    model = whisper.load_model(os.getenv("WHISPER_MODEL", "base"))
    result = model.transcribe(audio_path, verbose=False)

    segments = [
        {
            "start": float(s["start"]),
            "end": float(s["end"]),
            "text": s["text"].strip(),
            "confidence": float(s.get("avg_logprob", 0)),
        }
        for s in result.get("segments", [])
    ]

    return {
        "full_text": result.get("text", "").strip(),
        "language": result.get("language", "unknown"),
        "segments": segments,
        "provider": "whisper",
    }


def _transcribe_offline(audio_path: str) -> Dict[str, Any]:
    """
    Deterministic, clearly-labelled demo transcript for local runs without an
    AI provider. This does NOT recognise speech; it only keeps the pipeline
    runnable end to end. Configure GEMINI_API_KEY or Whisper for real text.
    """
    from .audio import validate_audio_with_ffprobe

    try:
        duration = float(validate_audio_with_ffprobe(audio_path).get("duration", 0))
    except Exception:
        duration = 0.0

    note = (
        "[DEMO MODE] Speech recognition is not configured. "
        "Set GEMINI_API_KEY or install Whisper to transcribe the lecture audio."
    )
    segment_length = 10.0
    segments = []
    t = 0.0
    while t < duration:
        segments.append({
            "start": round(t, 2),
            "end": round(min(t + segment_length, duration), 2),
            "text": note,
            "confidence": None,
        })
        t += segment_length
    return {
        "full_text": note,
        "language": "en",
        "segments": segments,
        "provider": "offline-demo",
    }


def transcribe_audio(audio_path: str) -> Dict[str, Any]:
    """
    Transcribe the audio at audio_path.
    Returns dict with keys: full_text, language, segments (list), provider.
    Falls back to a labelled offline demo transcript when no provider is
    configured (unless ALLOW_OFFLINE_FALLBACK=false).
    """
    provider = TRANSCRIPTION_PROVIDER.lower()
    try:
        if provider == "gemini":
            return _transcribe_with_gemini(audio_path)
        if provider == "whisper":
            return _transcribe_with_whisper(audio_path)
        raise RuntimeError(f"Unknown TRANSCRIPTION_PROVIDER: '{provider}'. Use 'gemini' or 'whisper'.")
    except Exception as exc:
        if not ALLOW_OFFLINE_FALLBACK:
            raise
        print(f"[transcription] {provider} unavailable ({exc}); using offline demo transcript.")
        return _transcribe_offline(audio_path)
