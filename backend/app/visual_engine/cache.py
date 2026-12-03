"""Scene-level asset cache.

Only generation-affecting inputs are hashed.  Caption text, overlay text and
transition choices are intentionally excluded: editing a caption must not burn a
fresh GPU request.  The cache stores a small JSON index plus content-addressed
asset files on disk; binaries never go into PostgreSQL.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

CACHE_INDEX = "_scene_cache.json"


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def file_checksum(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def asset_cache_key(
    scene: Dict[str, Any],
    *,
    provider: str,
    model_version: str,
    visual_type: str,
    prompt: str,
    seed: int,
    width: int,
    height: int,
    fps: int,
    duration: float,
    style: Optional[Dict[str, Any]] = None,
    reference_hash: str = "",
    cache_version: str = "1",
) -> str:
    """Stable SHA-256 key covering every generation-affecting input."""
    generation = {
        "cache_version": str(cache_version),
        "provider": str(provider),
        "model_version": str(model_version),
        "visual_type": str(visual_type),
        "prompt": " ".join(str(prompt or "").split()).strip(),
        "seed": int(seed),
        "width": int(width),
        "height": int(height),
        "fps": int(fps),
        "duration": round(float(duration), 3),
        "style": style or {},
        "reference_hash": str(reference_hash or ""),
        # Deterministic motion templates depend on the structured elements.
        "elements": scene.get("visual_elements") or [],
        "camera": scene.get("camera") or {},
    }
    return hashlib.sha256(_canonical(generation).encode("utf-8")).hexdigest()


class SceneAssetCache:
    """Small filesystem-backed cache with an atomic JSON index."""

    def __init__(self, cache_dir: str | Path, *, enabled: bool = True):
        self.cache_dir = Path(cache_dir)
        self.enabled = bool(enabled)
        self.index_path = self.cache_dir / CACHE_INDEX

    def _load(self) -> Dict[str, Dict[str, Any]]:
        if not self.index_path.exists():
            return {}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write(self, index: Dict[str, Dict[str, Any]]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        temp = self.index_path.with_suffix(".tmp")
        temp.write_text(json.dumps(index, indent=2, sort_keys=True), encoding="utf-8")
        temp.replace(self.index_path)

    def lookup(self, key: str) -> Optional[Dict[str, Any]]:
        if not self.enabled:
            return None
        entry = self._load().get(key)
        if not entry:
            return None
        path = Path(str(entry.get("path") or ""))
        if not path.exists() or path.stat().st_size == 0:
            return None
        # Detect partially written/corrupted assets.
        expected = str(entry.get("checksum") or "")
        if expected and file_checksum(path) != expected:
            return None
        return {**entry, "cached": True}

    def store(
        self,
        key: str,
        source_path: str | Path,
        *,
        provider: str,
        model_version: str,
        prompt: str,
        media_type: str,
        fallback: bool,
        ai_generated: bool,
        settings: Optional[Dict[str, Any]] = None,
        error: str = "",
    ) -> Dict[str, Any]:
        source = Path(source_path)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        suffix = source.suffix or (".png" if media_type == "image" else ".mp4")
        destination = self.cache_dir / f"{key}{suffix}"
        if source.resolve() != destination.resolve():
            shutil.copy2(source, destination)
        entry = {
            "cache_key": key,
            "path": str(destination),
            "provider": provider,
            "model_version": model_version,
            "prompt": prompt,
            "settings": settings or {},
            "media_type": media_type,
            "checksum": file_checksum(destination),
            "created_at": time.time(),
            "fallback": bool(fallback),
            "ai_generated": bool(ai_generated),
            "error": error,
        }
        if self.enabled:
            index = self._load()
            index[key] = entry
            self._write(index)
        return {**entry, "cached": False}

    def purge(self, keys: Optional[Iterable[str]] = None) -> int:
        index = self._load()
        removed = 0
        for key in list(index.keys()):
            if keys is not None and key not in set(keys):
                continue
            entry = index.pop(key, {})
            path = Path(str(entry.get("path") or ""))
            if path.exists():
                try:
                    path.unlink()
                    removed += 1
                except OSError:
                    pass
        self._write(index)
        return removed

    def entries(self) -> List[Dict[str, Any]]:
        return list(self._load().values())
