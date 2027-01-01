"""Reorderable stack of built-in FFmpeg effects for a clip (Phase 6.2)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from engine.effects import EFFECT_LABELS, effect_ids_ordered


class EffectsDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        clip_name: str = "",
        initial: list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Clip effects")
        self.resize(520, 420)

        self._result: list[str] = list(initial or [])

        title = QLabel(f"Effects — {clip_name}" if clip_name else "Effects")
        title.setStyleSheet("font-weight: bold;")

        hint = QLabel(
            "Order matters (top = first in FFmpeg chain after color). "
            "Double-click an available effect to add."
        )
        hint.setWordWrap(True)
        hint.setObjectName("PanelSubtitle")

        row = QHBoxLayout()

        left_col = QVBoxLayout()
        left_col.addWidget(QLabel("Available"))
        self._avail = QListWidget()
        for eid in effect_ids_ordered():
            lab = EFFECT_LABELS.get(eid, eid)
            item = QListWidgetItem(lab)
            item.setData(Qt.UserRole, eid)
            self._avail.addItem(item)
        self._avail.itemDoubleClicked.connect(self._on_add)
        left_col.addWidget(self._avail)

        mid = QVBoxLayout()
        self._btn_add = QPushButton("Add →")
        self._btn_add.clicked.connect(self._add_selected_available)
        self._btn_rm = QPushButton("← Remove")
        self._btn_rm.clicked.connect(self._remove_stack_selection)
        mid.addStretch(1)
        mid.addWidget(self._btn_add)
        mid.addWidget(self._btn_rm)
        mid.addStretch(1)

        right_col = QVBoxLayout()
        right_col.addWidget(QLabel("Stack (export order)"))
        self._stack = QListWidget()
        for eid in self._result:
            self._stack.addItem(self._make_stack_item(eid))
        self._stack.setCurrentRow(0 if self._result else -1)
        right_col.addWidget(self._stack)

        updown = QHBoxLayout()
        self._btn_up = QPushButton("Up")
        self._btn_down = QPushButton("Down")
        self._btn_up.clicked.connect(lambda: self._move_stack(-1))
        self._btn_down.clicked.connect(lambda: self._move_stack(1))
        updown.addWidget(self._btn_up)
        updown.addWidget(self._btn_down)
        right_col.addLayout(updown)

        row.addLayout(left_col, stretch=1)
        row.addLayout(mid)
        row.addLayout(right_col, stretch=1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._defaults)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addLayout(row)
        layout.addWidget(buttons)

    def _make_stack_item(self, eid: str) -> QListWidgetItem:
        lab = EFFECT_LABELS.get(eid, eid)
        it = QListWidgetItem(lab)
        it.setData(Qt.UserRole, eid)
        return it

    def _current_stack_ids(self) -> list[str]:
        out: list[str] = []
        for i in range(self._stack.count()):
            it = self._stack.item(i)
            eid = it.data(Qt.UserRole)
            if isinstance(eid, str):
                out.append(eid)
        return out

    def _add_selected_available(self) -> None:
        it = self._avail.currentItem()
        if it is None:
            return
        eid = it.data(Qt.UserRole)
        if not isinstance(eid, str):
            return
        self._stack.addItem(self._make_stack_item(eid))
        self._stack.setCurrentRow(self._stack.count() - 1)

    def _on_add(self, item: QListWidgetItem) -> None:
        eid = item.data(Qt.UserRole)
        if isinstance(eid, str):
            self._stack.addItem(self._make_stack_item(eid))

    def _remove_stack_selection(self) -> None:
        row = self._stack.currentRow()
        if row < 0:
            return
        self._stack.takeItem(row)

    def _move_stack(self, delta: int) -> None:
        row = self._stack.currentRow()
        if row < 0:
            return
        new_row = row + delta
        if new_row < 0 or new_row >= self._stack.count():
            return
        it = self._stack.takeItem(row)
        self._stack.insertItem(new_row, it)
        self._stack.setCurrentRow(new_row)

    def _defaults(self) -> None:
        self._stack.clear()

    def accept(self) -> None:
        self._result = self._current_stack_ids()
        super().accept()

    def selected_effect_ids(self) -> list[str]:
        return list(self._result)
