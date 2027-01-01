"""Review dialog for Smart Cut suggestions.

Shows every suggested cut range with a checkbox and lets the user approve
a subset before it is applied to the active clip. Applying is performed
by the caller - this dialog only returns the selected cuts via
``selected_cuts()`` after ``exec()`` returns ``Accepted``.
"""

from __future__ import annotations

from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ai.gemini_client import CutSuggestion


def _format_ts(ms: int) -> str:
    ms = max(0, int(ms))
    total_s, frac_ms = divmod(ms, 1000)
    m, s = divmod(total_s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{frac_ms:03d}"


class SmartCutDialog(QDialog):
    def __init__(
        self,
        suggestions: Sequence[CutSuggestion],
        clip_name: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Smart Cut - Review")
        self.setModal(True)
        self.resize(720, 500)

        self._suggestions: list[CutSuggestion] = list(suggestions)
        self._checks: list[QCheckBox] = []

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 14, 16, 14)

        total_ms = sum(c.duration_ms for c in self._suggestions)
        header = QLabel(
            f"<b>{len(self._suggestions)}</b> silences detected in "
            f"<span style='color:#5EE6D0'>{clip_name}</span> - "
            f"total trim: <b>{total_ms / 1000:.2f}s</b>"
        )
        header.setStyleSheet("color:#E6E6EC; font-size: 13px;")
        layout.addWidget(header)

        hint = QLabel(
            "Uncheck anything you want to keep. Approved ranges will be "
            "split out and deleted from the timeline."
        )
        hint.setStyleSheet("color:#8A8A96;")
        layout.addWidget(hint)

        self._table = QTableWidget(len(self._suggestions), 4, self)
        self._table.setHorizontalHeaderLabels(["Keep out", "Start", "End", "Reason"])
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setAlternatingRowColors(True)

        hh = self._table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)

        for row, cut in enumerate(self._suggestions):
            check = QCheckBox()
            check.setChecked(True)
            check.setToolTip("Tick to remove this range when applying")
            self._checks.append(check)
            self._table.setCellWidget(row, 0, check)

            start_item = QTableWidgetItem(_format_ts(cut.start_ms))
            start_item.setTextAlignment(Qt.AlignCenter)
            self._table.setItem(row, 1, start_item)

            end_item = QTableWidgetItem(_format_ts(cut.end_ms))
            end_item.setTextAlignment(Qt.AlignCenter)
            self._table.setItem(row, 2, end_item)

            reason_item = QTableWidgetItem(cut.reason)
            self._table.setItem(row, 3, reason_item)

        layout.addWidget(self._table, stretch=1)

        action_row = QHBoxLayout()
        btn_all = QPushButton("Select all")
        btn_all.setCursor(Qt.PointingHandCursor)
        btn_all.clicked.connect(lambda: self._set_all(True))
        action_row.addWidget(btn_all)

        btn_none = QPushButton("Select none")
        btn_none.setCursor(Qt.PointingHandCursor)
        btn_none.clicked.connect(lambda: self._set_all(False))
        action_row.addWidget(btn_none)

        action_row.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Apply | QDialogButtonBox.Cancel
        )
        buttons.button(QDialogButtonBox.Apply).setText("Apply cuts")
        buttons.button(QDialogButtonBox.Apply).setCursor(Qt.PointingHandCursor)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        action_row.addWidget(buttons)

        layout.addLayout(action_row)

    def _set_all(self, checked: bool) -> None:
        for cb in self._checks:
            cb.setChecked(checked)

    def selected_cuts(self) -> list[CutSuggestion]:
        return [
            cut
            for cut, cb in zip(self._suggestions, self._checks)
            if cb.isChecked()
        ]
