"""Change clip playback speed (Phase 5.2)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)


class SpeedDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        initial_speed: float = 1.0,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Change speed")
        self.resize(400, 160)

        # Slider 1–100 → 0.1×–10.0× (step 0.1)
        self._slider = QSlider(Qt.Horizontal)
        self._slider.setRange(1, 100)
        self._slider.setValue(self._speed_to_slider(initial_speed))
        self._slider.setTickPosition(QSlider.TicksBelow)
        self._slider.setSingleStep(1)

        self._label = QLabel()
        self._reverse = QCheckBox("Reverse (negative speed)")

        self._slider.valueChanged.connect(self._update_label)
        self._reverse.toggled.connect(self._update_label)
        self._update_label()

        row = QHBoxLayout()
        row.addWidget(QLabel("Speed:"))
        row.addWidget(self._slider, stretch=1)

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addLayout(row)
        root.addWidget(self._label)
        root.addWidget(self._reverse)
        root.addWidget(box)

    @staticmethod
    def _speed_to_slider(s: float) -> int:
        v = round(abs(s) * 10)
        return max(1, min(100, int(v)))

    def _update_label(self) -> None:
        mag = self._slider.value() / 10.0
        if self._reverse.isChecked():
            s = -mag
            self._label.setText(f"Current: {s:.1f}× (reversed)")
        else:
            self._label.setText(f"Current: {mag:.1f}×")

    def selected_speed(self) -> float:
        mag = self._slider.value() / 10.0
        return -mag if self._reverse.isChecked() else mag
