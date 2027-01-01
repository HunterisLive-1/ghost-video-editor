"""Phase 14.1 — output folder + transcribe backend for long clip → multiple vertical Shorts."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from engine.whisper_worker import DEFAULT_WHISPER_MODEL


class ContentSplitDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Long video → multiple Shorts")
        self.setMinimumWidth(520)

        root = QVBoxLayout(self)
        intro = QLabel(
            "Exports <b>several 9:16 MP4s</b> from the clip at the playhead. "
            "Flow: transcribe (Whisper or Gemini) → Gemini picks standalone 20–90s "
            "segments → FFmpeg center-crops to 1080×1920. Needs <code>GEMINI_API_KEY</code> "
            "for segment selection. Clip should be <b>at least 60 seconds</b>."
        )
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(intro)

        form = QFormLayout()
        self._out = QLineEdit()
        self._out.setReadOnly(True)
        self._out.setPlaceholderText("Choose a folder…")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._pick_dir)
        row = QHBoxLayout()
        row.addWidget(self._out, 1)
        row.addWidget(browse)
        form.addRow("Output folder", row)

        self._engine = QComboBox()
        self._engine.addItem("Local Whisper (faster-whisper)", "whisper")
        self._engine.addItem("Gemini transcript (no Whisper install)", "gemini")
        form.addRow("Transcription", self._engine)

        self._model = QComboBox()
        for m in ("tiny", "base", "small", "medium"):
            self._model.addItem(m, m)
        self._model.setCurrentText("base")
        form.addRow("Whisper model", self._model)

        self._max_shorts = QSpinBox()
        self._max_shorts.setRange(3, 10)
        self._max_shorts.setValue(7)
        form.addRow("Max Shorts (Gemini)", self._max_shorts)

        root.addLayout(form)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        if box.button(QDialogButtonBox.StandardButton.Ok) is not None:
            box.button(QDialogButtonBox.StandardButton.Ok).setText("Generate")
        root.addWidget(box)

    def _pick_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(
            self,
            "Output folder for Shorts",
            str(Path.home()),
        )
        if d:
            self._out.setText(d)

    def output_dir(self) -> Path | None:
        t = (self._out.text() or "").strip()
        if not t:
            return None
        p = Path(t)
        return p if p.is_absolute() else p.resolve()

    def transcriber(self) -> str:
        d = self._engine.currentData()
        return str(d) if d else "whisper"

    def whisper_model(self) -> str:
        m = self._model.currentData()
        if isinstance(m, str) and m:
            return m
        return DEFAULT_WHISPER_MODEL

    def max_shorts(self) -> int:
        return int(self._max_shorts.value())
