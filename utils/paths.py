"""Central path resolution so every module agrees on where things live."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _resolve_app_root() -> Path:
    # PyInstaller onedir: resources live under sys._MEIPASS (e.g. ...\_internal\).
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass is not None:
            return Path(meipass)
    # Source tree or frozen without _MEIPASS: repo / dist next to packages.
    return Path(__file__).resolve().parent.parent


APP_ROOT: Path = _resolve_app_root()

FFMPEG_DIR: Path = APP_ROOT / "ffmpeg"
# PyInstaller install under Program Files: cannot write under _MEIPASS; use per-user data.
if getattr(sys, "frozen", False) and os.environ.get("LOCALAPPDATA"):
    _user_root = Path(os.environ["LOCALAPPDATA"]) / "GhostEditor"
    LOGS_DIR: Path = _user_root / "logs"
    DATA_DIR: Path = _user_root / "data"
else:
    LOGS_DIR = APP_ROOT / "logs"
    DATA_DIR = APP_ROOT / "data"
# Session autosave / recovery (Phase 15.4); not under `logs/` so crash log copies stay separate.
AUTOSAVE_PATH: Path = DATA_DIR / "autosave.session"
UI_RESOURCES_DIR: Path = APP_ROOT / "ui" / "resources"


def ensure_runtime_dirs() -> None:
    """Create any runtime-only directories that must exist before use."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
