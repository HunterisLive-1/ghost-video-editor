"""Sequential execution of ``BaseWorker`` export jobs (Rule 3).

Call ``enqueue`` for each job, then ``start`` once. Only one worker runs
at a time; the next starts when the previous finishes successfully. On
failure the remaining queue is discarded and ``task_failed`` fires.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal

if TYPE_CHECKING:
    from engine.worker import BaseWorker


class SequentialRenderRunner(QObject):
    task_started = Signal(str, int, int)  # label, index (1-based), total
    task_progress = Signal(int)
    task_succeeded = Signal(str, object)
    task_failed = Signal(str, str)
    all_finished = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pending: list[tuple[str, Callable[[], BaseWorker]]] = []
        self._batch_total = 0
        self._active: BaseWorker | None = None

    def enqueue(self, label: str, factory: Callable[[], BaseWorker]) -> None:
        self._pending.append((label, factory))

    def busy(self) -> bool:
        """True while a worker thread is running (pending items alone do not count)."""
        return self._active is not None

    def clear_pending(self) -> None:
        self._pending.clear()

    def cancel_all(self) -> None:
        """Request cancel on the active worker and drop queued jobs."""
        if self._active is not None:
            self._active.request_cancel()
        self._pending.clear()

    def start(self) -> None:
        if self._active is not None:
            return
        self._batch_total = len(self._pending)
        if self._batch_total == 0:
            self.all_finished.emit()
            return
        self._kick()

    def _kick(self) -> None:
        if not self._pending or self._active is not None:
            return
        label, factory = self._pending.pop(0)
        idx = self._batch_total - len(self._pending)
        worker = factory()
        self._active = worker

        self.task_started.emit(label, idx, self._batch_total)
        worker.progress.connect(self.task_progress.emit)

        def _ok(result: object) -> None:
            self.task_succeeded.emit(label, result)
            worker.deleteLater()
            self._active = None
            if self._pending:
                self._kick()
            else:
                self.all_finished.emit()

        def _fail(msg: str) -> None:
            self.task_failed.emit(label, msg)
            worker.deleteLater()
            self._active = None
            self._pending.clear()
            self.all_finished.emit()

        worker.finished_ok.connect(_ok)
        worker.failed.connect(_fail)
        worker.start()
