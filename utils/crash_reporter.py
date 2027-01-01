"""Install global exception handling: log, copy session log to ``logs/crash-*.log``, notify user."""

from __future__ import annotations

import shutil
import sys
import types
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from utils.logger import log
from utils.paths import LOGS_DIR


def install_crash_reporter() -> None:
    """Set ``sys.excepthook`` to capture unhandled errors and preserve the log file."""

    def _hook(
        exc_type: type[BaseException], exc: BaseException, tb: types.TracebackType | None
    ) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.opt(exception=(exc_type, exc, tb)).critical("Unhandled exception")
        try:
            src = LOGS_DIR / "ghost.log"
            if src.exists():
                dest = LOGS_DIR / f"crash-{datetime.now():%Y%m%d-%H%M%S}.log"
                shutil.copy2(src, dest)
                if QApplication.instance() is not None:

                    def _notify() -> None:
                        QMessageBox.critical(
                            None,
                            "Ghost Editor — error",
                            "An unhandled error occurred. A copy of the session log "
                            f"(ghost.log) was saved to:\n\n{dest}\n\n"
                            "Attach this file when reporting the issue.",
                        )

                    QTimer.singleShot(0, _notify)
        except Exception:
            pass

    sys.excepthook = _hook
