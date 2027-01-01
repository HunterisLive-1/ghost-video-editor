"""Release notes + open browser (Phase 8.6)."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from utils.updater import ReleaseInfo


class UpdateDialog(QDialog):
    def __init__(
        self,
        parent,
        info: ReleaseInfo,
        current_version: str,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Update available")
        self.resize(520, 420)
        self._url = QUrl(info.html_url) if info.html_url else QUrl()

        title = QLabel(
            f"<b>{info.name or info.tag_name}</b><br>"
            f"<span style='color:#8A8A96'>Installed: {current_version}</span>"
        )
        title.setTextFormat(Qt.RichText)

        notes = QPlainTextEdit(info.body.strip() or "(No release notes.)")
        notes.setReadOnly(True)

        open_btn = QPushButton("Open in browser")
        open_btn.clicked.connect(self._open_url)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.addButton(open_btn, QDialogButtonBox.ActionRole)

        root = QVBoxLayout(self)
        root.addWidget(title)
        root.addWidget(notes, stretch=1)
        root.addWidget(buttons)

    def _open_url(self) -> None:
        if self._url.isValid():
            QDesktopServices.openUrl(self._url)
