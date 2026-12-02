"""
Image-driven presenter animation.

Uploaded character images are converted into lightweight transparent sprites and
animated with continuous, non-looping 2.5D motion: breathing scale, slow drift,
subtle rotation, camera parallax, blinking and transcript-aligned mouth motion.

No paid video-generation model is required; the original audio remains the
soundtrack.
"""
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any, Dict, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from .avatar import normalize_avatar_config


@dataclass
class Camera:
    zoom: float = 1.0
    shift_x: float = 0.0
    shift_y: float = 0.0


def _color_distance(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


def _remove_flat_background(image: Image.Image) -> Image.Image:
    """Cut out images that have a simple, near-uniform background.

    This is deliberately conservative: opaque photos with busy backgrounds are
    kept intact instead of being badly eroded. Transparent PNGs are untouched.
    """
    rgba = image.convert("RGBA")
    if rgba.getchannel("A").getextrema()[0] < 250:
        return rgba  # already has transparency

    work = rgba.copy()
    work.thumbnail((420, 420))
    w, h = work.size
    pixels = work.load()

    border = []
    for x in range(w):
        border.append(pixels[x, 0][:3])
        border.append(pixels[x, h - 1][:3])
    for y in range(h):
        border.append(pixels[0, y][:3])
        border.append(pixels[w - 1, y][:3])

    base = tuple(int(median([p[i] for p in border])) for i in range(3))
    spread = sum(_color_distance(p, base) for p in border) / max(1, len(border))
    if spread > 52:
        return rgba

    threshold = 58
    visited = [[False] * h for _ in range(w)]
    queue = deque()
    for x in range(w):
        for y in (0, h - 1):
            if not visited[x][y] and _color_distance(pixels[x, y][:3], base) < threshold:
                visited[x][y] = True
                queue.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if not visited[x][y] and _color_distance(pixels[x, y][:3], base) < threshold:
                visited[x][y] = True
                queue.append((x, y))

    removed = 0
    while queue:
        x, y = queue.popleft()
        removed += 1
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and not visited[nx][ny]:
                if _color_distance(pixels[nx, ny][:3], base) < threshold:
                    visited[nx][ny] = True
                    queue.append((nx, ny))

    if removed < w * h * 0.04:
        return rgba

    mask = Image.new("L", (w, h), 255)
    mask_px = mask.load()
    for x in range(w):
        for y in range(h):
            if visited[x][y]:
                mask_px[x, y] = 0
    mask = mask.filter(ImageFilter.GaussianBlur(1.2)).resize(rgba.size, Image.Resampling.BILINEAR)
    alpha = ImageChops.multiply(rgba.getchannel("A"), mask)
    rgba.putalpha(alpha)
    return rgba


def _fit_to_panel(image: Image.Image, size: Tuple[int, int], cutout: bool) -> Image.Image:
    panel_w, panel_h = size
    margin = 12 if cutout else 26
    fitted = ImageOps.contain(
        image,
        (panel_w - margin * 2, panel_h - margin * 2),
        method=Image.Resampling.LANCZOS,
    )
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    x = (panel_w - fitted.width) // 2
    y = panel_h - fitted.height - (8 if cutout else 18)
    canvas.alpha_composite(fitted, (x, max(0, y)))
    return canvas


def _sample_color(image: Image.Image, x: float, y: float, fallback: Tuple[int, int, int]) -> Tuple[int, int, int]:
    px = image.load()
    w, h = image.size
    cx, cy = int(x), int(y)
    if not (0 <= cx < w and 0 <= cy < h):
        return fallback
    colors = []
    for dx in range(-2, 3):
        for dy in range(-2, 3):
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < w and 0 <= ny < h:
                r, g, b, a = px[nx, ny]
                if a > 80:
                    colors.append((r, g, b))
    if not colors:
        return fallback
    return tuple(int(median([c[i] for c in colors])) for i in range(3))


def _sample_ink(
    image: Image.Image,
    x: float,
    y: float,
    width: float,
    height: float,
    fallback: Tuple[int, int, int] = (32, 32, 32),
) -> Tuple[int, int, int]:
    """Find the dark stroke colour around a facial feature."""
    px = image.load()
    w, h = image.size
    rx = int(max(width * 1.2, 24))
    ry = int(max(height * 1.5, 20))
    candidates = []
    for dy in range(-ry, ry + 1):
        for dx in range(-rx, rx + 1):
            nx, ny = int(x + dx), int(y + dy)
            if 0 <= nx < w and 0 <= ny < h:
                r, g, b, a = px[nx, ny]
                if a > 120 and max(r, g, b) < 170:
                    candidates.append((r, g, b))
    if not candidates:
        return fallback
    candidates.sort(key=lambda color: sum(color))
    darkest = candidates[:max(1, len(candidates) // 2)]
    return tuple(int(median([c[i] for c in darkest])) for i in range(3))


def _antialiased_overlay(size: Tuple[int, int], draw_fn) -> Image.Image:
    """Draw an overlay at 4x resolution and downsample for smooth edges."""
    scale = 4
    hi = Image.new("RGBA", (size[0] * scale, size[1] * scale), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(hi), scale)
    return hi.resize(size, Image.Resampling.LANCZOS)


class PreparedCharacter:
    """A fitted, transparent character sprite plus calibration points."""

    def __init__(
        self,
        path: str,
        size: Tuple[int, int],
        config: Optional[Dict[str, Any]] = None,
        remove_background: Optional[bool] = None,
        mirror: Optional[bool] = None,
    ):
        cfg = normalize_avatar_config(config)
        self.size = size
        with Image.open(path) as source:
            original = source.convert("RGBA")
        if remove_background if remove_background is not None else cfg["remove_background"]:
            original = _remove_flat_background(original)
        if mirror if mirror is not None else cfg["mirror_character"]:
            original = ImageOps.mirror(original)

        cutout = original.getchannel("A").getextrema()[0] < 250
        self.base = _fit_to_panel(original, size, cutout)

        alpha = self.base.getchannel("A")
        alpha_bbox = alpha.getbbox()
        w, h = self.size
        self.face_box = alpha_bbox or (int(w * 0.15), int(h * 0.05), int(w * 0.85), int(h * 0.95))
        bx0, by0, bx1, by1 = self.face_box
        fw, fh = max(1, bx1 - bx0), max(1, by1 - by0)

        self.mouth = (
            bx0 + fw * cfg["mouth_x"],
            by0 + fh * cfg["mouth_y"],
            max(12.0, fw * cfg["mouth_width"]),
            max(6.0, fh * cfg["mouth_height"]),
        )
        # Full-body line art needs feature offsets relative to the mouth, not
        # to the whole-body bounding box (which put the eyes above the head).
        self.eye_y = self.mouth[1] - max(1.7 * self.mouth[3], fh * 0.07)
        self.eye_dx = max(6.0, self.mouth[2] * 0.55)
        self.eye_size = max(6.0, fw * 0.05)

        fallback_skin = tuple(bytes.fromhex(cfg["skin_tone"].lstrip("#")))
        visible = [
            (r, g, b) for r, g, b, a in self.base.getdata()
            if a > 128 and max(r, g, b) < 245
        ]
        dark = sum(1 for r, g, b in visible if max(r, g, b) < 110)
        self.line_art = bool(visible) and dark / len(visible) > 0.55
        self.ink = _sample_ink(self.base, self.mouth[0], self.mouth[1], self.mouth[2], self.mouth[3])
        if self.line_art:
            # Sparse black strokes on a cut-out background: use the drawn ink
            # colour for the mouth and erase the eye during a blink.
            self.skin = fallback_skin
            self.lip = self.ink
        else:
            self.skin = _sample_color(self.base, self.mouth[0] - self.mouth[2], self.eye_y, fallback_skin)
            self.lip = tuple(max(0, int(c * 0.55)) for c in self.skin) or (110, 42, 50)

    def transform(self, t: float, camera: Camera, motion_scale: float, seed: float):
        """Return the transformed sprite and a forward point mapper."""
        w, h = self.size
        cx, cy = w / 2, h / 2
        zoom = max(0.7, camera.zoom * (1 + 0.006 * motion_scale * math_sin(0.23, t, seed)))
        shift_x = camera.shift_x * 34 + 9 * motion_scale * math_sin(0.19, t, seed * 1.1)
        shift_y = camera.shift_y * 18 + 5 * motion_scale * math_sin(0.31, t, seed * 1.7)
        angle = 0.55 * motion_scale * math_sin(0.13, t, seed * 0.7)
        cos_a, sin_a = cos(angle), sin(angle)
        inv = 1.0 / zoom

        # AFFINE coefficients map output pixels back to source pixels.
        a, b = cos_a * inv, sin_a * inv
        d, e = -sin_a * inv, cos_a * inv
        tx, ty = cx - shift_x, cy - shift_y
        c = cx - a * tx - b * ty
        f = cy - d * tx - e * ty
        sprite = self.base.transform(
            self.size, Image.Transform.AFFINE, (a, b, c, d, e, f),
            resample=Image.Resampling.BICUBIC,
        )

        def map_point(x: float, y: float) -> Tuple[float, float]:
            px, py = x - cx, y - cy
            rx = cos_a * px - sin_a * py
            ry = sin_a * px + cos_a * py
            return (tx + rx * zoom, ty + ry * zoom)

        return sprite, map_point

    def animate(
        self,
        t: float,
        camera: Camera,
        motion_scale: float,
        seed: float,
        mouth_state: Optional[Tuple[float, float]] = None,
        blink: float = 0.0,
    ) -> Image.Image:
        sprite, map_point = self.transform(t, camera, motion_scale, seed)
        if mouth_state:
            openness, width = mouth_state
            mx, my, mw, mh = self.mouth
            px, py = map_point(mx, my)
            sprite = self._warp_and_draw_mouth(sprite, px, py, mw * zoom_of(camera), mh * zoom_of(camera), openness, width)
        if blink > 0.03:
            _, _, fw, _ = self.mouth
            for ex in (self.mouth[0] - self.eye_dx, self.mouth[0] + self.eye_dx):
                px, py = map_point(ex, self.eye_y)
                sprite = self._blink_eye(
                    sprite, px, py, self.eye_size * zoom_of(camera), blink,
                    erase=self.line_art, ink=self.ink,
                )
        return sprite

    def _warp_and_draw_mouth(
        self,
        sprite: Image.Image,
        x: float,
        y: float,
        width: float,
        height: float,
        openness: float,
        mouth_width: float,
    ) -> Image.Image:
        region_w = int(max(56, width * 2.4))
        region_h = int(max(38, height * 4.2))
        left = int(x - region_w / 2)
        top = int(y - region_h / 2)
        crop = sprite.crop((left, top, left + region_w, top + region_h))
        target_w = max(1, int(region_w * (0.96 + 0.08 * mouth_width)))
        target_h = max(1, int(region_h * (1 + 0.12 * openness)))
        warped = crop.resize((target_w, target_h), Image.Resampling.BICUBIC)
        sprite.alpha_composite(warped, (left, top))

        cx, cy = region_w / 2, region_h / 2
        mw = width * (0.75 + 0.30 * mouth_width)
        mh = height * (0.30 + 1.35 * openness)
        lip = self.lip + (215,)
        interior = (max(0, lip[0] - 25), max(0, lip[1] - 10), max(0, lip[2] - 5), 235)

        def draw(overlay_draw, scale):
            if openness < 0.12:
                overlay_draw.arc(
                    [(cx - mw / 2) * scale, (cy - mh) * scale, (cx + mw / 2) * scale, (cy + mh) * scale],
                    start=15, end=165, fill=lip, width=max(1, int(2 * scale)),
                )
                return
            overlay_draw.ellipse(
                [(cx - mw / 2) * scale, (cy - mh / 2) * scale, (cx + mw / 2) * scale, (cy + mh / 2) * scale],
                fill=interior, outline=lip, width=max(1, int(2 * scale)),
            )
            if openness > 0.25:
                overlay_draw.ellipse(
                    [(cx - mw * 0.42) * scale, (cy - mh * 0.42) * scale,
                     (cx + mw * 0.42) * scale, (cy - mh * 0.08) * scale],
                    fill=(245, 240, 228, 230),
                )
            if openness > 0.62:
                overlay_draw.ellipse(
                    [(cx - mw * 0.24) * scale, (cy + mh * 0.12) * scale,
                     (cx + mw * 0.24) * scale, (cy + mh * 0.46) * scale],
                    fill=(190, 78, 88, 210),
                )

        overlay = _antialiased_overlay((region_w, region_h), draw)
        sprite.alpha_composite(overlay, (left, top))
        return sprite

    def _blink_eye(
        self,
        sprite: Image.Image,
        x: float,
        y: float,
        size: float,
        blink: float,
        erase: bool = False,
        ink: Optional[Tuple[int, int, int]] = None,
    ) -> Image.Image:
        region = int(max(18, size * 3))
        left, top = int(x - region / 2), int(y - region / 2)
        closed = min(1.0, blink)

        if erase:
            # Transparent line-art interior: remove the drawn eye instead of
            # covering it with a skin-coloured patch, then redraw the lid line.
            half_w, half_h = size / 1.3, (size / 2) * (1 - 0.75 * closed)
            box = [x - half_w, y - half_h, x + half_w, y + half_h]
            draw = ImageDraw.Draw(sprite)
            draw.ellipse(box, fill=(0, 0, 0, 0))
            draw.arc(box, start=10, end=170, fill=(ink or (52, 36, 32)) + (255,), width=2)
            return sprite

        alpha = int(190 * closed)
        skin = self.skin + (alpha,)

        def draw(overlay_draw, scale):
            overlay_draw.ellipse(
                [(region / 2 - size / 1.3) * scale, (region / 2 - size / 2) * scale,
                 (region / 2 + size / 1.3) * scale, (region / 2 + size / 2) * scale],
                fill=skin,
            )
            overlay_draw.arc(
                [(region / 2 - size / 1.3) * scale, (region / 2 - size / 2) * scale,
                 (region / 2 + size / 1.3) * scale, (region / 2 + size / 2) * scale],
                start=10, end=170, fill=(52, 36, 32, min(alpha + 40, 255)), width=max(1, int(1.6 * scale)),
            )

        overlay = _antialiased_overlay((region, region), draw)
        sprite.alpha_composite(overlay, (left, top))
        return sprite


def zoom_of(camera: Camera) -> float:
    return max(0.7, camera.zoom)


# Small local helpers avoid importing math in every hot render frame module.
def math_sin(frequency: float, t: float, seed: float) -> float:
    import math
    return math.sin(2 * math.pi * frequency * t + seed)


def cos(value: float) -> float:
    import math
    return math.cos(value)


def sin(value: float) -> float:
    import math
    return math.sin(value)


def composite_character(
    frame: Image.Image,
    sprite: Image.Image,
    position: Tuple[int, int],
    shadow: bool = True,
) -> None:
    """Composite a prepared/animated sprite onto an RGB frame."""
    x, y = position
    alpha = sprite.getchannel("A")
    if shadow and alpha.getbbox():
        shadow_alpha = alpha.filter(ImageFilter.GaussianBlur(11)).point(lambda value: int(value * 0.22))
        shadow_layer = Image.new("RGB", sprite.size, (12, 24, 42))
        frame.paste(shadow_layer, (x + 10, y + 12), shadow_alpha)
    frame.paste(sprite, (x, y), alpha)
