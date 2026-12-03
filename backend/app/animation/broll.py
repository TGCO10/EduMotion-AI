"""
Stream short decorative B-roll clips into the continuous renderer.

Flow exports ordinary MP4 files.  Rather than loading every decoded frame into
memory, each clip is decoded by one FFmpeg process and consumed in playback
order.  The renderer requests frames monotonically, so this stays cheap even
for several short clips.
"""
import os
import subprocess
from typing import Optional

from PIL import Image


class BrollClip:
    """A lazily decoded 16:9 B-roll clip positioned on the lecture timeline."""

    def __init__(
        self,
        path: str,
        start_time: float,
        duration: float,
        width: int,
        height: int,
        fps: int,
        label: str = "B-roll",
        purpose: str = "concept",
    ):
        self.path = str(path)
        self.start_time = max(0.0, float(start_time or 0.0))
        self.requested_duration = max(0.5, float(duration or 4.0))
        self.width = int(width)
        self.height = int(height)
        self.fps = max(1, int(fps))
        self.label = str(label or "B-roll")[:120]
        self.purpose = str(purpose or "concept")[:40]
        self.duration = self.requested_duration
        self._process: Optional[subprocess.Popen] = None
        self._next_frame = 0
        self._last_frame: Optional[Image.Image] = None

    # ── Decoder plumbing ─────────────────────────────────────────────────────

    def _filter(self) -> str:
        w, h = self.width, self.height
        return (
            f"fps={self.fps},"
            f"scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h},format=rgb24"
        )

    def _start(self) -> None:
        self.close()
        if not os.path.exists(self.path):
            return
        cmd = [
            "ffmpeg", "-loglevel", "error", "-i", self.path,
            "-an", "-vf", self._filter(),
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ]
        try:
            self._process = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
            )
        except (OSError, ValueError):
            self._process = None
            return
        self._next_frame = 0
        self._last_frame = None

    def _read_frame(self) -> Optional[Image.Image]:
        if not self._process or not self._process.stdout:
            return None
        size = self.width * self.height * 3
        try:
            raw = self._process.stdout.read(size)
        except (OSError, ValueError):
            return None
        if len(raw) != size:
            self.close()
            return None
        return Image.frombytes("RGB", (self.width, self.height), raw)

    def _restart(self) -> None:
        self._start()

    # ── Public API ───────────────────────────────────────────────────────────

    def active_at(self, t: float) -> bool:
        return self.start_time <= t < self.start_time + self.duration

    def local_time(self, t: float) -> float:
        return max(0.0, min(self.duration, t - self.start_time))

    def frame_at(self, t: float) -> Optional[Image.Image]:
        """Return the clip frame for absolute video time ``t``, or ``None``."""
        if not self.active_at(t):
            return None
        wanted = int(max(0.0, t - self.start_time) * self.fps)
        max_frame = max(1, int(self.duration * self.fps))

        if wanted >= max_frame:
            return None
        if self._process is None or wanted < self._next_frame - 1:
            self._restart()
            if self._process is None:
                return None

        # Skip frames when the renderer makes a backwards jump or starts late.
        while self._next_frame <= wanted:
            frame = self._read_frame()
            if frame is None:
                return None
            self._last_frame = frame
            self._next_frame += 1
        return self._last_frame

    def close(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            if process.stdout:
                process.stdout.close()
            process.kill()
            process.wait(timeout=2)
        except Exception:
            pass


def open_broll_clips(
    clips: Optional[list],
    width: int,
    height: int,
    fps: int,
) -> list:
    """Build BrollClip objects for renderer-ready clip dictionaries."""
    opened = []
    for clip in clips or []:
        if not isinstance(clip, dict) or not clip.get("path"):
            continue
        if not os.path.exists(str(clip["path"])):
            continue
        opened.append(BrollClip(
            path=str(clip["path"]),
            start_time=float(clip.get("start_time") or 0.0),
            duration=float(clip.get("duration") or 4.0),
            width=width,
            height=height,
            fps=fps,
            label=str(clip.get("label") or "B-roll"),
            purpose=str(clip.get("purpose") or "concept"),
        ))
    opened.sort(key=lambda item: item.start_time)
    return opened
