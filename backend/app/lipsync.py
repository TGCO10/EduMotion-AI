"""
Lip-sync module.

Primary: Rhubarb Lip Sync binary (if installed as RHUBARB_PATH env var or on PATH).
Fallback: transcript-word-aligned visemes, refined with audio energy so silence
never produces mouth movement.

Output: list of {time, mouth_shape} cues using the simplified Preston Blair set:
rest | lips_together | mid | open | wide | pucker | teeth
"""
import os
import re
import json
import math
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Tuple

RHUBARB_PATH = os.getenv("RHUBARB_PATH", "rhubarb")

# Map Rhubarb extended Preston Blair phonemes to our simplified set.
PHONEME_MAP = {
    "A": "rest",
    "B": "lips_together",
    "C": "mid",
    "D": "mid",
    "E": "wide",
    "F": "teeth",
    "G": "open",
    "H": "open",
    "X": "rest",
}

_WORD_RE = re.compile(r"[A-Za-z0-9']+")


def _run_rhubarb(audio_path: str, transcript_text: str = "") -> List[Dict]:
    """Call Rhubarb Lip Sync and return normalised mouth cues."""
    with tempfile.TemporaryDirectory() as tmp:
        out_file = os.path.join(tmp, "lipsync.json")
        cmd = [RHUBARB_PATH, "-f", "json", "-o", out_file, audio_path]
        if transcript_text:
            dialog_file = os.path.join(tmp, "dialog.txt")
            with open(dialog_file, "w", encoding="utf-8") as f:
                f.write(transcript_text)
            cmd += ["--dialogFile", dialog_file]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except FileNotFoundError:
            raise RuntimeError("Rhubarb Lip Sync binary not found. See RHUBARB_PATH in .env.")
        except subprocess.TimeoutExpired:
            raise RuntimeError("Rhubarb timed out.")

        if result.returncode != 0:
            raise RuntimeError(f"Rhubarb failed: {result.stderr[:500]}")

        with open(out_file, encoding="utf-8") as f:
            data = json.load(f)

    cues = []
    for item in data.get("mouthCues", []):
        shape = PHONEME_MAP.get(item.get("value", "X"), "rest")
        cues.append({"time": float(item["start"]), "mouth_shape": shape})
    return cues


def _parse_time(value: Any) -> float:
    """Accept seconds, 'mm:ss' or 'hh:mm:ss' strings from transcription providers."""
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


def _energy_levels(audio_path: str) -> List[Tuple[float, float]]:
    """Read RMS dB levels from ffmpeg's astats metadata output."""
    cmd = [
        "ffmpeg", "-i", audio_path,
        "-af", "astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
        "-f", "null", "-",
    ]
    levels: List[Tuple[float, float]] = []
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        # ametadata=print:file=- writes metadata to stdout; some builds use stderr.
        lines = result.stdout.split("\n") + result.stderr.split("\n")
        frame_time = 0.0
        for line in lines:
            if "pts_time" in line:
                try:
                    frame_time = float(line.split("pts_time:")[1].split()[0])
                except (ValueError, IndexError):
                    pass
            if "RMS_level" in line:
                try:
                    level = float(line.split("=")[1].strip())
                    levels.append((frame_time, level))
                except (ValueError, IndexError):
                    pass
    except Exception:
        return []
    return levels


def _energy_based_fallback(audio_path: str, duration: float) -> List[Dict]:
    """Best-effort open/rest cues from audio amplitude when nothing else works."""
    levels = _energy_levels(audio_path)
    cues = []
    for t, level in levels:
        shape = "mid" if level > -40 else "rest"
        cues.append({"time": round(t, 3), "mouth_shape": shape})
    if not cues:
        t = 0.0
        while t < duration:
            cues.append({"time": round(t, 3), "mouth_shape": "mid"})
            t += 0.1
    return cues or [{"time": 0.0, "mouth_shape": "rest"}]


def _word_timings(
    transcript_text: str,
    segments: Optional[List[Dict[str, Any]]],
    duration: float,
) -> List[Tuple[float, float, str]]:
    """Distribute words over transcript segment times (or the full duration)."""
    timings: List[Tuple[float, float, str]] = []
    if segments:
        for segment in segments:
            if not isinstance(segment, dict):
                continue
            start = _parse_time(segment.get("start"))
            end = _parse_time(segment.get("end"))
            words = _WORD_RE.findall(str(segment.get("text") or ""))
            if not words or end <= start:
                continue
            step = (end - start) / len(words)
            for idx, word in enumerate(words):
                timings.append((start + idx * step, start + (idx + 1) * step, word))
    if not timings:
        words = _WORD_RE.findall(transcript_text or "")
        if not words:
            return timings
        step = max(duration, 0.5) / len(words)
        for idx, word in enumerate(words):
            timings.append((idx * step, (idx + 1) * step, word))
    return timings


def _viseme_for_word(word: str) -> str:
    """Map a word's first meaningful phonemes to a natural mouth shape."""
    lower = word.lower()
    if re.match(r"^[mbp]", lower):
        return "lips_together"
    if re.match(r"^[fv]", lower):
        return "teeth"
    if re.match(r"^[ow]", lower) or "oo" in lower:
        return "pucker"
    if re.match(r"^[aeiouy]", lower) or "ee" in lower or "ing" in lower:
        return "open" if lower.startswith("a") else "wide"
    if any(vowel in lower for vowel in "aeiou"):
        return "mid"
    return "mid"


def _transcript_visemes(
    transcript_text: str,
    segments: Optional[List[Dict[str, Any]]],
    duration: float,
    levels: List[Tuple[float, float]],
) -> List[Dict]:
    """Build word-aligned cues, gated by measured silence."""
    level_at = levels
    cues: List[Dict] = []

    def audible(t: float) -> bool:
        if not level_at:
            return True
        # Find the closest measured RMS frame.
        idx = min(range(len(level_at)), key=lambda i: abs(level_at[i][0] - t))
        return level_at[idx][1] > -48

    for start, end, word in _word_timings(transcript_text, segments, duration):
        start = max(0.0, min(start, duration))
        end = max(start + 0.04, min(end, duration))
        shape = _viseme_for_word(word)
        word_length = end - start

        if audible(start):
            cues.append({"time": round(start, 3), "mouth_shape": "lips_together" if shape == "lips_together" else "rest"})
            cues.append({"time": round(start + min(0.05, word_length * 0.2), 3), "mouth_shape": shape})
            cues.append({"time": round(max(start, end - 0.04), 3), "mouth_shape": shape})
            cues.append({"time": round(end, 3), "mouth_shape": "rest"})
        else:
            cues.append({"time": round(start, 3), "mouth_shape": "rest"})
            cues.append({"time": round(end, 3), "mouth_shape": "rest"})

    cues.sort(key=lambda cue: cue["time"])
    # Remove exact duplicate timestamps, keeping the later cue.
    deduped: List[Dict] = []
    for cue in cues:
        if deduped and math.isclose(deduped[-1]["time"], cue["time"], abs_tol=0.001):
            deduped[-1] = cue
        else:
            deduped.append(cue)
    return deduped[:6000]


def generate_lipsync_cues(
    audio_path: str,
    transcript_text: str,
    duration: float,
    transcript_segments: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict]:
    """
    Generate lip-sync cues from the original audio and transcript.

    Rhubarb is used when installed. Otherwise words are aligned to transcript
    segment timings and shaped by simple phoneme rules; audio energy gates out
    silence so the mouth does not move when nobody is speaking.
    """
    try:
        return _run_rhubarb(audio_path, transcript_text)
    except RuntimeError:
        levels = _energy_levels(audio_path)
        cues = _transcript_visemes(transcript_text, transcript_segments, duration, levels)
        return cues or _energy_based_fallback(audio_path, duration)
