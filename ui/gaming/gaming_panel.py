"""Gaming: URL → disk via yt-dlp (dock, same pattern as Maya)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class GamingDock(QDockWidget):
    """URL download panel for game capture / VOD pull."""

    download_requested = Signal(str, str)  # url, output_dir (str path)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Gaming", parent)
        self.setObjectName("GamingDock")
        self.setMinimumWidth(300)

        inner = QWidget(self)
        layout = QVBoxLayout(inner)
        layout.setSpacing(8)
        layout.setContentsMargins(10, 10, 10, 10)

        title = QLabel(
            "<b style='color:#7EB6FF;'>Gaming</b> "
            "<span style='color:#8A8A96;'>· download a URL to your project folder (yt-dlp)</span>"
        )
        layout.addWidget(title)

        layout.addWidget(QLabel("URL"))
        self._url = QLineEdit(self)
        self._url.setPlaceholderText("https://…")
        layout.addWidget(self._url)

        row = QHBoxLayout()
        row.addWidget(QLabel("Save to"))
        self._out = QLineEdit(self)
        self._out.setPlaceholderText("Folder for downloaded file")
        row.addWidget(self._out, 1)
        browse = QPushButton("Browse…", self)
        browse.clicked.connect(self._pick_folder)
        row.addWidget(browse)
        layout.addLayout(row)

        self._progress = QProgressBar(self)
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setTextVisible(True)
        self._progress.hide()
        layout.addWidget(self._progress)

        self._btn = QPushButton("Download", self)
        self._btn.clicked.connect(self._emit_download)
        layout.addWidget(self._btn)

        self._hint = QLabel("", self)
        self._hint.setStyleSheet("color: #8A8A96; font-size: 11px;")
        self._hint.setWordWrap(True)
        layout.addWidget(self._hint)

        self.setWidget(inner)

    def set_download_progress(self, value: int) -> None:
        self._progress.setValue(max(0, min(100, int(value))))
        self._progress.show()

    def set_download_busy(self, busy: bool) -> None:
        self._btn.setEnabled(not busy)
        self._url.setEnabled(not busy)
        self._out.setEnabled(not busy)
        if not busy:
            self._progress.hide()
            self._progress.setValue(0)

    def set_hint(self, text: str) -> None:
        self._hint.setText(text)

    def _pick_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(
            self, "Download folder", str(Path.home())
        )
        if d:
            self._out.setText(d)

    def _emit_download(self) -> None:
        url = self._url.text().strip()
        out = self._out.text().strip() or str(Path.home() / "Downloads")
        if not url:
            self.set_hint("Enter a video or stream URL.")
            return
        self.set_hint("")
        self.download_requested.emit(url, out)
