"""Ghost Editor entry point.

Keeps itself as thin as possible (Rule 2): bootstrap logging, install the
theme, mount the main window, and hand control to the Qt event loop.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.theme import apply_theme
from utils.crash_reporter import install_crash_reporter
from utils.logger import log, setup_logger
from utils.prefs import updates_check_on_startup
from utils.paths import ensure_runtime_dirs


def main() -> int:
    setup_logger()
    install_crash_reporter()
    log.info("Launching Ghost Editor")
    ensure_runtime_dirs()

    app = QApplication(sys.argv)
    app.setApplicationName("Ghost Editor")
    app.setOrganizationName("Ghost Editor")

    from utils import credentials

    credentials.apply_stored_api_keys_to_environ()

    apply_theme(app)

    window = MainWindow()
    window.show()
    if updates_check_on_startup():
        QTimer.singleShot(1800, window.schedule_update_check)

    exit_code = app.exec()
    log.info("Ghost Editor exited with code {}", exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
