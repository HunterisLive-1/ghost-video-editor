"""QThread base class for long-running tasks (Rule 3).

Every heavy task - FFmpeg encodes, Gemini calls, subtitle generation, silence
detection - must subclass ``BaseWorker`` and implement ``do_work``. The GUI
layer connects to the ``progress``, ``log``, ``finished_ok``, and ``failed``
signals and never blocks on the task itself.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QThread, Signal

from utils.logger import log as app_log


class BaseWorker(QThread):
    """Base class for background work.

    Subclasses override ``do_work`` and either ``return`` the result (emitted
    via ``finished_ok``) or ``raise`` (emitted via ``failed``). Use
    ``self.emit_progress(pct)`` and ``self.emit_log(msg)`` for updates.
    """

    progress = Signal(int)
    log = Signal(str)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self._cancel_requested = False

    def request_cancel(self) -> None:
        self._cancel_requested = True

    @property
    def is_cancel_requested(self) -> bool:
        return self._cancel_requested

    def emit_progress(self, value: int) -> None:
        self.progress.emit(max(0, min(100, int(value))))

    def emit_log(self, message: str) -> None:
        self.log.emit(message)
        app_log.debug("[worker] {}", message)

    def do_work(self) -> Any:
        """Override in subclasses. Return a result or raise to fail."""
        raise NotImplementedError("BaseWorker subclasses must implement do_work()")

    def run(self) -> None:  # noqa: D401 - QThread contract
        try:
            result = self.do_work()
        except Exception as exc:
            app_log.exception("Worker failed: {}", exc)
            self.failed.emit(str(exc))
            return
        self.finished_ok.emit(result)
