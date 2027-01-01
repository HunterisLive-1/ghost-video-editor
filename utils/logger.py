"""Project-wide logger (Rule 4).

Thin wrapper around loguru that wires up a colorized stderr sink plus a
rotating file sink at ``logs/ghost.log``. Import ``log`` anywhere and use it
directly - no per-module getLogger ceremony needed.
"""

from __future__ import annotations

import sys
from typing import Any

from loguru import logger as log

from .paths import LOGS_DIR, ensure_runtime_dirs

_CONFIGURED = False


def setup_logger(level: str = "DEBUG") -> "Any":
    """Configure loguru sinks. Safe to call multiple times."""
    global _CONFIGURED
    if _CONFIGURED:
        return log

    ensure_runtime_dirs()
    log.remove()

    # PyInstaller --windowed / no console: sys.stderr is None; loguru cannot use it as a sink.
    if sys.stderr is not None:
        log.add(
            sys.stderr,
            level=level,
            colorize=True,
            format=(
                "<green>{time:HH:mm:ss}</green> "
                "<level>{level: <8}</level> "
                "<cyan>{name}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>"
            ),
        )

    log.add(
        LOGS_DIR / "ghost.log",
        level=level,
        rotation="10 MB",
        retention="7 days",
        encoding="utf-8",
        enqueue=True,
        backtrace=True,
        diagnose=False,
        format=(
            "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | "
            "{name}:{function}:{line} - {message}"
        ),
    )

    _CONFIGURED = True
    log.debug("Logger initialized (level={})", level)
    return log


__all__ = ["log", "setup_logger"]
