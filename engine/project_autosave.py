"""Periodic session snapshot to ``data/autosave.session`` (Phase 15.4)."""

from __future__ import annotations

from engine.project import ProjectModel
from engine.project_io import pack_project_snapshot
from utils.logger import log
from utils.paths import AUTOSAVE_PATH, ensure_runtime_dirs


AUTOSAVE_INTERVAL_MS: int = 5 * 60 * 1000


def write_session_autosave(model: ProjectModel) -> None:
    """Write the current project snapshot. Safe to call on a timer; logs failures."""
    try:
        ensure_runtime_dirs()
        AUTOSAVE_PATH.write_bytes(pack_project_snapshot(model))
    except Exception as exc:
        log.warning("Autosave failed: {}", exc)


def read_session_autosave() -> bytes | None:
    """Return raw snapshot bytes, or None if no file."""
    if not AUTOSAVE_PATH.is_file():
        return None
    try:
        return AUTOSAVE_PATH.read_bytes()
    except OSError as exc:
        log.warning("Autosave read failed: {}", exc)
        return None


def clear_session_autosave() -> None:
    """Remove autosave (clean exit or after recovery decision)."""
    try:
        if AUTOSAVE_PATH.exists():
            AUTOSAVE_PATH.unlink()
    except OSError as exc:
        log.warning("Autosave delete failed: {}", exc)
