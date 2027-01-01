"""J-cut / L-cut: per-clip audio offset for export (Phase 9.2)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)


class JLCutDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        initial_ms: int = 0,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("J / L cut (audio offset)")
        self.resize(420, 160)

        self._slider = QSlider(Qt.Horizontal)
        self._slider.setRange(-2000, 2000)
        self._slider.setValue(max(-2000, min(2000, int(initial_ms))))
        self._slider.setSingleStep(1)
        self._label = QLabel()
        self._slider.valueChanged.connect(self._on_change)
        self._on_change()

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)

        info = QLabel(
            "Shifts the clip's audio in the export. Positive: delay (L). Negative: begin earlier (J)."
        )
        info.setWordWrap(True)
        info.setObjectName("PanelSubtitle")

        root = QVBoxLayout(self)
        root.addWidget(info)
        row = QHBoxLayout()
        row.addWidget(QLabel("Offset (ms):"))
        row.addWidget(self._slider, stretch=1)
        root.addLayout(row)
        root.addWidget(self._label)
        root.addWidget(box)

    def _on_change(self) -> None:
        v = self._slider.value()
        self._label.setText(
            f"{v} ms  —  + = later audio (L-style), − = earlier (J-style)"
        )

    def value_ms(self) -> int:
        return int(self._slider.value())
