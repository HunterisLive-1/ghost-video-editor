"""Phase 14.2 — pick a TikTok-style caption preset before burning to a new file."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from engine.caption_animator import list_caption_style_ids


class CaptionStyleDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Animated caption style")
        self.setMinimumWidth(520)

        self._out: Path | None = None

        root = QVBoxLayout(self)
        intro = QLabel(
            "Choose a <b>preset</b> and <b>save path</b>. The video is re-encoded with "
            "ASS subtitles (karaoke, outlines, split lines, etc.). Best for vertical or "
            "social cuts; long jobs run in the background like burn-in."
        )
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(intro)

        form = QFormLayout()
        self._style = QComboBox()
        for sid, name, _desc in list_caption_style_ids():
            self._style.addItem(name, sid)
        self._style.currentIndexChanged.connect(self._update_blurb)
        form.addRow("Style", self._style)

        self._blurb = QLabel("")
        self._blurb.setWordWrap(True)
        self._blurb.setStyleSheet("color:#8A8A96;")
        form.addRow("", self._blurb)
        self._update_blurb()
        root.addLayout(form)

        self._path = QLineEdit()
        self._path.setReadOnly(True)
        self._path.setPlaceholderText("Choose .mp4 output…")
        br = QPushButton("Save as…")
        br.clicked.connect(self._pick_out)
        row = QHBoxLayout()
        row.addWidget(self._path, 1)
        row.addWidget(br)
        root.addLayout(row)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.accepted.connect(self._on_ok)
        box.rejected.connect(self.reject)
        if box.button(QDialogButtonBox.StandardButton.Ok) is not None:
            box.button(QDialogButtonBox.StandardButton.Ok).setText("Export")
        root.addWidget(box)

    def _all_styles(self) -> list[tuple[str, str, str]]:
        return list_caption_style_ids()

    def _update_blurb(self) -> None:
        sid = self._style.currentData()
        for s, n, d in self._all_styles():
            if s == sid:
                self._blurb.setText(f"<b>{n}</b><br>{d or ' '}")
                return
        self._blurb.setText("")

    def _pick_out(self) -> None:
        out, _ = QFileDialog.getSaveFileName(
            self,
            "Save captioned video",
            str(Path.home() / "captioned.mp4"),
            "MP4 (*.mp4);;All files (*.*)",
        )
        if out:
            p = Path(out)
            self._out = p
            self._path.setText(str(p))

    def _on_ok(self) -> None:
        if self._out is None or not (self._path.text() or "").strip():
            QMessageBox.information(
                self,
                "Output",
                "Choose where to save the new MP4.",
            )
            return
        self.accept()

    def style_id(self) -> str:
        d = self._style.currentData()
        if isinstance(d, str) and d:
            return d
        return "tiktok_classic"

    def output_path(self) -> Path | None:
        return self._out
