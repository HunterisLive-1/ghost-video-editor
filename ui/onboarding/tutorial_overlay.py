"""Fullscreen dim overlay with spotlight and bottom card (Phase 15.1)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.onboarding.tutorial_steps import TutorialStep

_HOLE_PAD = 8


class TutorialOverlay(QWidget):
    """Child of :class:`QMainWindow` covering the client area: dim, optional spotlight, instructions."""

    finish_clicked = Signal()
    skip_clicked = Signal()

    def __init__(
        self,
        main_window: QMainWindow,
        steps: list[TutorialStep],
        rect_for_index: Callable[[int], QRect | None],
    ) -> None:
        super().__init__(main_window)
        self._main = main_window
        self._steps = steps
        self._rect_for_index = rect_for_index
        self._index = 0
        self._hole = QRect()
        self.setObjectName("TutorialOverlay")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setAutoFillBackground(False)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self._title = QLabel(self)
        self._title.setObjectName("TutorialTitle")
        self._title.setStyleSheet("font-size: 16px; font-weight: bold; color: #E6E6EC;")
        self._body = QLabel(self)
        self._body.setObjectName("TutorialBody")
        self._body.setWordWrap(True)
        self._body.setTextFormat(Qt.TextFormat.MarkdownText)
        self._body.setStyleSheet("font-size: 13px; color: #B8B8C4; min-height: 3em;")
        self._body.setOpenExternalLinks(True)

        self._btn_back = QPushButton("Back", self)
        self._btn_back.clicked.connect(self._go_back)
        self._btn_next = QPushButton("Next", self)
        self._btn_next.setObjectName("TutorialNext")
        self._btn_next.setDefault(True)
        self._btn_next.clicked.connect(self._go_next)
        self._btn_skip = QPushButton("Skip tour", self)
        self._btn_skip.setObjectName("TutorialSkip")
        self._btn_skip.clicked.connect(self._on_skip)
        sc_esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        sc_esc.activated.connect(self._on_skip)

        self._card = QFrame(self)
        self._card.setObjectName("TutorialCard")
        self._card.setStyleSheet(
            "QFrame#TutorialCard { background: #1C1C25; border: 1px solid #2E2E3A; border-radius: 10px; }"
        )
        cl = QVBoxLayout(self._card)
        cl.setContentsMargins(20, 16, 20, 16)
        cl.setSpacing(10)
        cl.addWidget(self._title)
        cl.addWidget(self._body, 1)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addWidget(self._btn_back, 0, Qt.AlignLeft)
        btn_row.addStretch(1)
        btn_row.addWidget(self._btn_skip, 0, Qt.AlignRight)
        btn_row.addWidget(self._btn_next, 0, Qt.AlignRight)
        cl.addLayout(btn_row)

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(0)
        self._root.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self._card, 0, Qt.AlignHCenter)
        self._card.setFixedWidth(520)
        row.addStretch(1)
        self._root.addLayout(row)
        self._root.addSpacing(28)

        self._main.installEventFilter(self)
        self.setGeometry(0, 0, self._main.width(), self._main.height())
        self.raise_()
        self._apply_step(0, initial=True)

    def _apply_step(self, idx: int, *, initial: bool = False) -> None:
        self._index = max(0, min(idx, len(self._steps) - 1))
        s = self._steps[self._index]
        self._title.setText(s.title)
        self._body.setText(s.body)
        self._btn_back.setEnabled(self._index > 0)
        on_last = self._index >= len(self._steps) - 1
        self._btn_next.setText("Done" if on_last else "Next")
        r = self._rect_for_index(self._index)
        if r is not None and r.isValid():
            self._hole = r.adjusted(-_HOLE_PAD, -_HOLE_PAD, _HOLE_PAD, _HOLE_PAD)
        else:
            self._hole = QRect()
        self.raise_()
        self.update()
        self._btn_next.setDefault(True)
        self._btn_next.setAutoDefault(True)
        if self._index >= len(self._steps) - 1:
            self._btn_skip.hide()
        else:
            self._btn_skip.show()

    def eventFilter(self, obj: object, event: QEvent) -> bool:  # noqa: N802
        if obj is self._main and event.type() == QEvent.Resize:
            self.setGeometry(0, 0, self._main.width(), self._main.height())
            r = self._rect_for_index(self._index)
            if r is not None and r.isValid():
                self._hole = r.adjusted(-_HOLE_PAD, -_HOLE_PAD, _HOLE_PAD, _HOLE_PAD)
            else:
                self._hole = QRect()
            self.update()
        return super().eventFilter(obj, event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        full = QPainterPath()
        full.addRect(self.rect())
        if self._hole.isValid():
            path_hole = QPainterPath()
            x, y, w, h = self._hole.x(), self._hole.y(), self._hole.width(), self._hole.height()
            if w > 0 and h > 0:
                path_hole.addRoundedRect(float(x), float(y), float(w), float(h), 10.0, 10.0)
                full = full.subtracted(path_hole)
        p.fillPath(full, QColor(12, 12, 18, 210))
        if self._hole.isValid() and self._hole.width() > 0 and self._hole.height() > 0:
            p.setPen(QPen(QColor("#5EE6D0"), 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(self._hole, 10, 10)

    def _go_back(self) -> None:
        self._apply_step(self._index - 1)

    def _go_next(self) -> None:
        if self._index >= len(self._steps) - 1:
            self.finish_clicked.emit()
            return
        self._apply_step(self._index + 1)

    def _on_skip(self) -> None:
        self.skip_clicked.emit()

    def close_and_cleanup(self) -> None:
        """Detach from the main window and schedule deletion (caller clears its reference)."""
        self._main.removeEventFilter(self)
        self.hide()
        self.deleteLater()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._main.width(), self._main.height())
