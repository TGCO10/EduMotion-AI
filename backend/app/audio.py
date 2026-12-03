"""
FFprobe-based audio validation.
Returns metadata dict: {duration, codec, sample_rate, channels, bit_rate}.
Raises RuntimeError if the file is invalid or unreadable.
"""
import json
import subprocess
from pathlib import Path
from typing import Dict, Any


def validate_audio_with_ffprobe(filepath: str) -> Dict[str, Any]:
    """
    Run ffprobe on the given file. Returns a metadata dictionary.
    Raises RuntimeError for invalid/unreadable files or missing audio streams.
    """
    cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_format", "-show_streams",
        filepath,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise RuntimeError("ffprobe not found. Install FFmpeg and ensure it is in PATH.")
    except subprocess.TimeoutExpired:
        raise RuntimeError("ffprobe timed out while reading file.")

    if result.returncode != 0:
        raise RuntimeError(f"ffprobe rejected file: {result.stderr[:500]}")

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError("ffprobe returned unexpected output.")

    # Find first audio stream
    streams = data.get("streams", [])
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not audio_streams:
        raise RuntimeError("No audio stream found in uploaded file.")

    audio = audio_streams[0]
    fmt = data.get("format", {})

    duration = float(fmt.get("duration") or audio.get("duration") or 0)
    codec = audio.get("codec_name", "unknown")
    sample_rate = int(audio.get("sample_rate") or 0)
    channels = int(audio.get("channels") or 0)
    bit_rate = int(fmt.get("bit_rate") or 0)

    return {
        "duration": duration,
        "codec": codec,
        "sample_rate": sample_rate,
        "channels": channels,
        "bit_rate": bit_rate,
    }


def probe_video(filepath: str) -> Dict[str, Any]:
    """Return basic video metadata without requiring an audio stream."""
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", filepath,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise RuntimeError("ffprobe not found. Install FFmpeg and ensure it is in PATH.")
    except subprocess.TimeoutExpired:
        raise RuntimeError("ffprobe timed out while reading video.")
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe rejected video: {result.stderr[:500]}")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError("ffprobe returned unexpected output.")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise RuntimeError("No video stream found in uploaded file.")
    fmt = data.get("format", {})
    duration = float(fmt.get("duration") or video.get("duration") or 0)
    return {
        "duration": duration,
        "codec": video.get("codec_name", "unknown"),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
    }


def validate_video_output(filepath: str) -> Dict[str, Any]:
    """Validate a rendered MP4: it must contain both video and audio streams."""
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", filepath,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe rejected rendered video: {result.stderr[:500]}")
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    if not any(s.get("codec_type") == "video" for s in streams):
        raise RuntimeError("Rendered video has no video stream.")
    if not any(s.get("codec_type") == "audio" for s in streams):
        raise RuntimeError("Rendered video has no audio stream (original audio was not preserved).")
    duration = float(data.get("format", {}).get("duration") or 0)
    if duration <= 0:
        raise RuntimeError("Rendered video has zero duration – render failed.")
    return {
        "duration": duration,
        "video_streams": sum(s.get("codec_type") == "video" for s in streams),
        "audio_streams": sum(s.get("codec_type") == "audio" for s in streams),
    }
