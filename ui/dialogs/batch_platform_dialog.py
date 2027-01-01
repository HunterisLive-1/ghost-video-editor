"""Phase 13.2 — pick platforms + output root for one-click multi-format merged timeline export."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from engine.batch_platform_export import BATCH_PLATFORM_TARGETS

_SETTINGS_GROUP = "GhostEditor"
_SETTINGS_KEY_BATCH_DIR = "batch_platform_last_dir"


class BatchPlatformDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Batch platform export")
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        root.addWidget(
            QLabel(
                "Exports the <b>merged timeline</b> (same as <b>Export Timeline (Single File)</b>) once per "
                "checked format. Outputs are written under subfolders: <code>…/youtube/</code>, "
                "<code>…/shorts/</code>, etc. Encodes run <b>one after another</b>."
            )
        )

        self._boxes: dict[str, QCheckBox] = {}
        grp = QGroupBox("Formats")
        gv = QVBoxLayout(grp)
        for t in BATCH_PLATFORM_TARGETS:
            cb = QCheckBox(f"{t.label}")
            cb.setChecked(True)
            cb.setObjectName(f"batch_{t.id}")
            self._boxes[t.id] = cb
            gv.addWidget(cb)
        root.addWidget(grp)

        self._out = QLineEdit()
        self._out.setReadOnly(True)
        self._out.setPlaceholderText("Choose a folder…")
        btn = QPushButton("Browse…")
        btn.clicked.connect(self._pick_dir)
        row = QHBoxLayout()
        row.addWidget(self._out, 1)
        row.addWidget(btn)
        form = QFormLayout()
        form.addRow("Output root:", row)
        root.addLayout(form)

        self._load_last_dir()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._try_accept)
        buttons.rejected.connect(self.reject)
        if buttons.button(QDialogButtonBox.StandardButton.Ok) is not None:
            buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Queue exports")
        root.addWidget(buttons)

    def _load_last_dir(self) -> None:
        s = QSettings()
        s.beginGroup(_SETTINGS_GROUP)
        last = s.value(_SETTINGS_KEY_BATCH_DIR, str(Path.home()), type=str) or str(Path.home())
        s.endGroup()
        self._out.setText(last)

    def _save_dir(self, p: Path) -> None:
        s = QSettings()
        s.beginGroup(_SETTINGS_GROUP)
        s.setValue(_SETTINGS_KEY_BATCH_DIR, str(p))
        s.endGroup()

    def _pick_dir(self) -> None:
        start = self._out.text().strip() or str(Path.home())
        d = QFileDialog.getExistingDirectory(
            self,
            "Select output folder (subfolders are created for each format)",
            start,
        )
        if d:
            self._out.setText(d)
            self._save_dir(Path(d))

    def _try_accept(self) -> None:
        if not self.selected_ids():
            QMessageBox.information(
                self, "Batch platform export", "Select at least one format."
            )
            return
        p = self.output_dir()
        if p is None:
            QMessageBox.warning(self, "Batch platform export", "Choose a valid output folder.")
            return
        p.mkdir(parents=True, exist_ok=True)
        self._save_dir(p)
        self.accept()

    def selected_ids(self) -> frozenset[str]:
        return frozenset(k for k, w in self._boxes.items() if w.isChecked())

    def output_dir(self) -> Path | None:
        t = self._out.text().strip()
        if not t:
            return None
        return Path(t)
