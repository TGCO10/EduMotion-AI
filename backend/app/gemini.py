"""
Shared helpers for the Google GenAI SDK (`google-genai`).

Both transcription and storyboard generation use the current SDK and the
Files API for audio uploads. Keeping the setup here avoids duplicating the
client/config wiring in every module.
"""
import os
import re
import time
from typing import Any, Dict, Optional

# Free-tier model that accepts text, audio, images and PDFs.
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

_AUDIO_MIME_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/m4a",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".aiff": "audio/aiff",
    ".aif": "audio/aiff",
    ".webm": "audio/webm",
    ".opus": "audio/opus",
}


def get_client(api_key: str):
    """Create a Google GenAI client for the Gemini Developer API."""
    from google import genai

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY not set. Create a free key at https://aistudio.google.com/apikey "
            "and add it to .env."
        )
    return genai.Client(api_key=api_key)


def audio_mime_type(path: str) -> str:
    """Return a Gemini-supported audio MIME type for the given file path."""
    ext = os.path.splitext(str(path))[1].lower()
    return _AUDIO_MIME_TYPES.get(ext, "audio/wav")


def upload_audio(client: Any, path: str):
    """Upload an audio file via the Files API and wait until it is ACTIVE."""
    from google.genai import types

    uploaded = client.files.upload(
        file=path,
        config=types.UploadFileConfig(
            mime_type=audio_mime_type(path),
            display_name=os.path.basename(str(path)),
        ),
    )

    deadline = time.monotonic() + 120
    while True:
        state = getattr(uploaded, "state", None)
        # Some SDK versions omit `state` on the upload response; treat that as ready.
        if state in (None, types.FileState.ACTIVE):
            return uploaded
        if state == types.FileState.FAILED:
            raise RuntimeError("Gemini could not process the uploaded audio file.")
        if time.monotonic() >= deadline:
            raise RuntimeError("Timed out waiting for Gemini to process the audio upload.")
        time.sleep(1)
        uploaded = client.files.get(name=uploaded.name)


def delete_file(client: Any, uploaded: Any) -> None:
    """Best-effort cleanup of a Gemini Files API upload."""
    if not uploaded or not getattr(uploaded, "name", None):
        return
    try:
        client.files.delete(name=uploaded.name)
    except Exception:
        pass


def generate_json(
    client: Any,
    model: str,
    contents: Any,
    *,
    temperature: float = 0.2,
    max_output_tokens: int = 8192,
    response_schema: Optional[Dict[str, Any]] = None,
) -> str:
    """Generate a JSON response with the current GenAI SDK."""
    from google.genai import types

    config = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        response_mime_type="application/json",
    )
    if response_schema:
        config.response_schema = response_schema

    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=config,
    )
    text = getattr(response, "text", None)
    if not text or not text.strip():
        raise RuntimeError("Gemini returned an empty response.")
    return text.strip()


def extract_json(text: str) -> str:
    """Extract the outermost JSON object from an LLM response."""
    match = re.search(r"```(?:json)?\s*([\s\S]+?)```", text)
    if match:
        return match.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return text[start:end + 1].strip()
    return text.strip()
