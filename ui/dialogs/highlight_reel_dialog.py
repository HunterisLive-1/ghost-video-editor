"""Phase 11.2 — target duration + mood for AI highlight reel export."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)


class HighlightReelDialog(QDialog):
    DURATIONS_SEC = (30, 60, 90, 180)
    STYLES = (
        "energetic",
        "calm",
        "dramatic",
        "funny",
    )

    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI highlight reel")
        lay = QVBoxLayout(self)
        lay.addWidget(
            QLabel(
                "Exports a <b>new file</b> (does not change the timeline). "
                "Uses the clip at the playhead: transcript → Gemini scores → "
                "best bits up to the target length."
            )
        )
        form = QFormLayout()
        self._dur = QComboBox()
        for s in self.DURATIONS_SEC:
            self._dur.addItem(f"{s} seconds", s * 1000)
        self._dur.setCurrentIndex(1)
        form.addRow("Target length:", self._dur)
        self._style = QComboBox()
        for s in self.STYLES:
            self._style.addItem(s.title(), s)
        form.addRow("Mood / style:", self._style)
        lay.addLayout(form)
        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def target_duration_ms(self) -> int:
        d = self._dur.currentData()
        return int(d) if d is not None else 60_000

    def style_choice(self) -> str:
        d = self._style.currentData()
        if isinstance(d, str):
            return d
        return "energetic"
