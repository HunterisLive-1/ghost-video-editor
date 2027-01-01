"""Phase 14.3 — face-blur: region mode, strength, and output path."""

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
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
)


class FaceBlurDialog(QDialog):
    def __init__(self, parent=None, *, suggested_stem: str = "blurred") -> None:
        super().__init__(parent)
        self.setWindowTitle("Face blur (privacy)")
        self.setMinimumWidth(500)
        self._out: Path | None = None

        root = QVBoxLayout(self)
        intro = QLabel(
            "Samples the clip, uses <b>Gemini</b> to find faces, then re-encodes a new MP4 with a "
            "<b>blurred</b> patch over a stable region (median of samples; best for a fixed camera / talking head). "
            "Requires <code>GEMINI_API_KEY</code>."
        )
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(intro)

        form = QFormLayout()
        self._mode = QComboBox()
        self._mode.addItem("Largest face (single speaker)", "largest")
        self._mode.addItem("All faces (union box)", "union")
        form.addRow("Region", self._mode)

        self._blur = QSlider(Qt.Orientation.Horizontal)
        self._blur.setRange(4, 28)
        self._blur.setValue(14)
        self._blur_l = QLabel("14")
        self._blur.valueChanged.connect(lambda v: self._blur_l.setText(str(v)))
        row = QHBoxLayout()
        row.addWidget(self._blur, 1)
        row.addWidget(self._blur_l)
        form.addRow("Blur strength", row)

        self._path = QLineEdit()
        self._path.setReadOnly(True)
        self._suggested = suggested_stem
        br = QPushButton("Save as…")
        br.clicked.connect(self._pick)
        prow = QHBoxLayout()
        prow.addWidget(self._path, 1)
        prow.addWidget(br)
        form.addRow("Output", prow)
        root.addLayout(form)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.accepted.connect(self._on_ok)
        box.rejected.connect(self.reject)
        if box.button(QDialogButtonBox.StandardButton.Ok) is not None:
            box.button(QDialogButtonBox.StandardButton.Ok).setText("Start")
        root.addWidget(box)

    def _pick(self) -> None:
        sug = f"{self._suggested}.mp4"
        out, _ = QFileDialog.getSaveFileName(
            self,
            "Save face-blurred video",
            str(Path.home() / sug),
            "MP4 (*.mp4);;All files (*.*)",
        )
        if out:
            self._out = Path(out)
            self._path.setText(out)

    def _on_ok(self) -> None:
        if self._out is None or not (self._path.text() or "").strip():
            QMessageBox.information(self, "Output", "Choose where to save the new MP4.")
            return
        self.accept()

    def mode_id(self) -> str:
        d = self._mode.currentData()
        return str(d) if d else "largest"

    def blur_power(self) -> int:
        return int(self._blur.value())

    def output_path(self) -> Path | None:
        return self._out
