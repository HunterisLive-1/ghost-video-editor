"""Pick a transition type for the selected clip (Phase 5.1)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QMouseEvent
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from engine.transitions import Transition, TransitionType


class _TransitionTile(QLabel):
    double_clicked = Signal(TransitionType)

    def __init__(self, tt: TransitionType) -> None:
        super().__init__()
        self._tt = tt
        self.setFixedSize(140, 72)
        self.setStyleSheet(
            "background:#262631;border-radius:8px;border:1px solid #5EE6D0;"
        )
        self.setAlignment(Qt.AlignCenter)
        self.setText("\n".join(s.title() for s in tt.name.split("_")))
        self.setWordWrap(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"xfade: {tt.value}")

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.double_clicked.emit(self._tt)
        event.accept()


class TransitionsDialog(QDialog):
    """Thumbnail-style grid of transition types. Double-click applies and closes."""

    transition_chosen = Signal(object)  # Transition (default duration)

    def __init__(
        self,
        parent: QWidget | None = None,
        clip_name: str = "",
        initial: Transition | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add transition")
        self.resize(700, 520)
        self._initial = initial

        title = QLabel(f"Transition — {clip_name}" if clip_name else "Choose transition")
        f = QFont()
        f.setBold(True)
        title.setFont(f)

        grid = QGridLayout()
        grid.setSpacing(12)
        col = 4
        for i, tt in enumerate(TransitionType):
            cell = QWidget()
            v = QVBoxLayout(cell)
            v.setContentsMargins(4, 4, 4, 4)
            thumb = _TransitionTile(tt)
            thumb.double_clicked.connect(self._pick)

            lab = QLabel(tt.name.replace("_", " ").title())
            lab.setAlignment(Qt.AlignHCenter)
            v.addWidget(thumb)
            v.addWidget(lab)
            grid.addWidget(cell, i // col, i % col)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner.setLayout(grid)
        scroll.setWidget(inner)

        hint = QLabel("Double-click a tile to apply to this clip's right edge (overlap with next clip).")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#8A8A96;")

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addWidget(title)
        root.addWidget(scroll)
        root.addWidget(hint)
        root.addWidget(buttons)

    def _pick(self, tt: TransitionType) -> None:
        dur = 500
        curve = "tri"
        if self._initial is not None:
            dur = self._initial.duration_ms
            curve = self._initial.curve
        tr = Transition(type=tt, duration_ms=dur, curve=curve)
        self.transition_chosen.emit(tr)
        self.accept()
