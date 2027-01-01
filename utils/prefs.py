"""Application preferences via ``QSettings`` (Phase 8.7)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from PySide6.QtCore import QByteArray, QSettings

_PREF_GROUP = "GhostEditor/preferences"


def _settings() -> QSettings:
    return QSettings()


def default_export_directory() -> str:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    v = s.value("export/default_directory", "", type=str)
    s.endGroup()
    return v or ""


def set_default_export_directory(path: str) -> None:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    s.setValue("export/default_directory", path)
    s.endGroup()


def default_export_directory_path() -> Path | None:
    raw = default_export_directory().strip()
    if not raw:
        return None
    p = Path(raw)
    return p if p.is_dir() else None


def export_skip_file_dialog() -> bool:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    v = s.value("export/skip_file_dialog", False, type=bool)
    s.endGroup()
    return v


def set_export_skip_file_dialog(enabled: bool) -> None:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    s.setValue("export/skip_file_dialog", enabled)
    s.endGroup()


def export_dialog_start_path(suggested_file: Path) -> str:
    base = default_export_directory_path()
    if base is not None:
        return str(base / suggested_file.name)
    return str(suggested_file)


def unique_export_path(directory: Path, filename: str) -> Path:
    p = directory / filename
    if not p.exists():
        return p
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    for i in range(2, 10000):
        cand = directory / f"{stem}_{i}{suffix}"
        if not cand.exists():
            return cand
    return p


def save_window_geometry_enabled() -> bool:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    v = s.value("editor/save_window_geometry", True, type=bool)
    s.endGroup()
    return v


def set_save_window_geometry_enabled(enabled: bool) -> None:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    s.setValue("editor/save_window_geometry", enabled)
    s.endGroup()


def window_geometry() -> QByteArray | None:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    v = s.value("editor/window_geometry")
    s.endGroup()
    if v is None:
        return None
    if isinstance(v, QByteArray):
        return v if not v.isEmpty() else None
    if isinstance(v, (bytes, bytearray)):
        return QByteArray(v)
    return None


def set_window_geometry(data: QByteArray) -> None:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    s.setValue("editor/window_geometry", data)
    s.endGroup()


def updates_check_on_startup() -> bool:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    v = s.value("updates/check_on_startup", True, type=bool)
    s.endGroup()
    return v


def set_updates_check_on_startup(enabled: bool) -> None:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    s.setValue("updates/check_on_startup", enabled)
    s.endGroup()


def updates_github_repo() -> str:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    v = s.value("updates/github_repo", "", type=str)
    s.endGroup()
    return (v or "").strip()


def set_updates_github_repo(repo: str) -> None:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    s.setValue("updates/github_repo", repo.strip())
    s.endGroup()


def has_completed_tutorial() -> bool:
    """True after the user finishes or skips the first-run interactive tour (Phase 15.1)."""
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    v = s.value("onboarding/completed_tutorial", False, type=bool)
    s.endGroup()
    return v


def set_tutorial_completed(completed: bool) -> None:
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    s.setValue("onboarding/completed_tutorial", bool(completed))
    s.endGroup()


def get_stored_api_key(service: Literal["gemini", "pexels", "pixabay"]) -> str:
    """Return a key saved in Preferences (not from ``.env``). Empty string if unset."""
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    s.beginGroup("api_keys")
    v = s.value(service, "", type=str)
    s.endGroup()
    s.endGroup()
    return (v or "").strip()


def set_stored_api_key(service: str, value: str) -> None:
    """Persist a key, or clear it when ``value`` is empty (``.env`` is used for that var)."""
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    s.beginGroup("api_keys")
    val = (value or "").strip()
    if val:
        s.setValue(service, val)
    else:
        s.remove(service)
    s.endGroup()
    s.endGroup()


def clear_stored_api_keys() -> None:
    """Remove all app-stored API keys (fall back to ``.env``)."""
    s = _settings()
    s.beginGroup(_PREF_GROUP)
    s.beginGroup("api_keys")
    for k in ("gemini", "pexels", "pixabay"):
        s.remove(k)
    s.endGroup()
    s.endGroup()


def effective_github_releases_repo() -> str | None:
    override = updates_github_repo()
    if override:
        return override
    from utils import version as app_version

    return app_version.GITHUB_RELEASES_REPO


def export_folder_dialog_start() -> str:
    p = default_export_directory_path()
    return str(p) if p is not None else ""
