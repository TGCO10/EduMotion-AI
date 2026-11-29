"""
Storage path helpers for EduMotion AI.
All paths are derived from STORAGE_DIR env var.
Prevents path traversal by stripping non-alphanumeric/hyphen chars from IDs.
"""
import re
from pathlib import Path
from .config import settings


def _safe_id(val: str) -> str:
    """Remove any character that isn't alphanumeric or hyphen."""
    return re.sub(r"[^a-zA-Z0-9\-]", "", val)


def _base() -> Path:
    return Path(settings.STORAGE_DIR)


def project_root(project_id: str) -> Path:
    return _base() / "projects" / _safe_id(project_id)


def original_dir(project_id: str) -> Path:
    return project_root(project_id) / "original"


def processed_dir(project_id: str) -> Path:
    return project_root(project_id) / "processed"


def assets_dir(project_id: str, sub: str = "") -> Path:
    base = project_root(project_id) / "assets"
    return base / sub if sub else base


def output_dir(project_id: str) -> Path:
    return project_root(project_id) / "output"


def ensure_project_dirs(project_id: str) -> None:
    for d in [
        original_dir(project_id),
        processed_dir(project_id),
        assets_dir(project_id, "presenter"),
        assets_dir(project_id, "board"),
        assets_dir(project_id, "scenes"),
        assets_dir(project_id, "characters"),
        output_dir(project_id),
    ]:
        d.mkdir(parents=True, exist_ok=True)


def safe_filename(filename: str) -> str:
    """Sanitise an upload filename: keep only safe characters."""
    name = Path(filename).name
    name = re.sub(r"[^\w.\-]", "_", name)
    return name or "upload"
