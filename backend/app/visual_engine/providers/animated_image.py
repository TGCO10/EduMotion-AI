"""Optional FFmpeg camera motion for generated still images."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Sequence


def build_animated_image_filter(
    movement: str,
    *,
    width: int,
    height: int,
    fps: int,
    duration: float,
) -> str:
    """Return an FFmpeg filter that keeps 16:9 and applies planned motion.

    The overscan (``width * 1.12``) gives every pan/zoom room to move without
    exposing an edge.  Output dimensions and frame rate are always exact.
    """
    movement = str(movement or "static").strip().lower()
    over_w = int(round(width * 1.12 / 2) * 2)
    over_h = int(round(height * 1.12 / 2) * 2)
    base = (
        f"scale={over_w}:{over_h}:force_original_aspect_ratio=increase,"
        f"crop={over_w}:{over_h},setsar=1,"
    )
    frames = max(1, int(round(max(0.1, float(duration)) * max(1, fps))))
    center_x = "(in_w-out_w)/2"
    center_y = "(in_h-out_h)/2"

    if movement in ("slow_push_in", "push_in"):
        zoom = (
            f"zoompan=z='min(1.0+0.0012*on,1.12)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={width}x{height}:fps={fps}"
        )
    elif movement in ("pull_out",):
        zoom = (
            f"zoompan=z='max(1.12-0.0012*on,1.0)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={width}x{height}:fps={fps}"
        )
    elif movement in ("pan_left", "pan_right"):
        distance = max(1, over_w - width)
        if movement == "pan_left":
            x_expr = f"{center_x}-({distance}/2)*min(t/{max(0.1, float(duration))},1)"
        else:
            x_expr = f"{center_x}+({distance}/2)*min(t/{max(0.1, float(duration))},1)"
        return (
            base
            + f"crop={width}:{height}:x='{x_expr}':y='{center_y}',"
            + f"fps={fps},format=yuv420p"
        )
    elif movement in ("tilt",):
        distance = max(1, over_h - height)
        return (
            base
            + f"crop={width}:{height}:x='{center_x}':"
            + f"y='{center_y}-({distance}/2)*min(t/{max(0.1, float(duration))},1)',"
            + f"fps={fps},format=yuv420p"
        )
    elif movement in ("orbit", "tracking"):
        # A restrained diagonal drift reads as parallax without depth estimation.
        distance_x = max(1, over_w - width)
        distance_y = max(1, over_h - height)
        return (
            base
            + f"crop={width}:{height}:"
            + f"x='{center_x}+({distance_x}/3)*min(t/{max(0.1, float(duration))},1)':"
            + f"y='{center_y}-({distance_y}/4)*min(t/{max(0.1, float(duration))},1)',"
            + f"fps={fps},format=yuv420p"
        )
    else:
        return (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1,fps={fps},format=yuv420p"
        )

    return base + zoom + ",setsar=1,format=yuv420p"


def animate_image(
    image_path: str | Path,
    output_path: str | Path,
    *,
    movement: str,
    width: int = 1280,
    height: int = 720,
    fps: int = 24,
    duration: float = 4.0,
    ffmpeg: str = "ffmpeg",
) -> Path:
    """Render a still image to a silent clip with deterministic camera motion."""
    source = Path(image_path)
    if not source.exists():
        raise FileNotFoundError(f"Still image not found: {source}")
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    filter_graph = build_animated_image_filter(
        movement, width=width, height=height, fps=fps, duration=duration
    )
    command: Sequence[str] = [
        ffmpeg, "-y", "-loglevel", "error",
        "-loop", "1", "-i", str(source),
        "-t", f"{max(0.1, float(duration)):.3f}",
        "-vf", filter_graph,
        "-r", str(int(fps)), "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", str(destination),
    ]
    result = subprocess.run(list(command), capture_output=True, text=True, timeout=1800)
    if result.returncode != 0:
        raise RuntimeError(f"Animated-image render failed: {result.stderr[-800:]}")
    if not destination.exists() or destination.stat().st_size == 0:
        raise RuntimeError("Animated-image render produced an empty file.")
    return destination
