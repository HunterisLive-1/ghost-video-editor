"""Phase 11.1 — pick editing style for AI Auto Edit (Gemini trim plan)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)


class AutoEditDialog(QDialog):
    STYLES = (
        "vlog",
        "fast",
        "documentary",
        "tutorial",
    )

    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI Auto Edit")
        lay = QVBoxLayout(self)
        lay.addWidget(
            QLabel(
                "Uses the <b>clip at the playhead</b> (or the first clip if nothing matches). "
                "Gemini transcribes, plans keep ranges, then the clip is trimmed in one pass."
            )
        )
        form = QFormLayout()
        self._style = QComboBox()
        for s in self.STYLES:
            self._style.addItem(s.replace("_", " ").title(), s)
        self._style.setCurrentIndex(0)
        form.addRow("Style / pace:", self._style)
        lay.addLayout(form)
        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def style_choice(self) -> str:
        d = self._style.currentData()
        if isinstance(d, str):
            return d
        return str(self._style.currentText()).lower().replace(" ", "_")
