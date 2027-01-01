"""Phase 12.4 — generate a full-frame end card MP4 and append on the video track."""

from __future__ import annotations

import uuid

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QVBoxLayout,
)

from engine.end_screen_ffmpeg import load_endscreen_layouts
from engine.end_screen_worker import EndScreenRequest, EndScreenWorker
from engine.project import TRACK_VIDEO, ProjectModel
from utils.paths import LOGS_DIR


class EndScreenDialog(QDialog):
    def __init__(self, parent, *, project: ProjectModel) -> None:
        super().__init__(parent)
        self._project = project
        self._worker: EndScreenWorker | None = None
        self.setWindowTitle("YouTube end screen")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Builds a 1920×1080 end card (no audio) with ffmpeg and <b>appends</b> it on the "
                "<b>Video</b> track at the <b>end of the timeline</b> (not as an overlay), so it "
                "merges correctly with PiP and other compositing."
            )
        )
        layout.addWidget(QLabel("Use 5–20 seconds to match YouTube end screen limits."))

        self._combo = QComboBox()
        for row in load_endscreen_layouts():
            lid = row.get("id")
            name = row.get("name", lid)
            if isinstance(lid, str) and lid:
                self._combo.addItem(name, lid)
        if self._combo.count() == 0:
            self._combo.addItem("(no layouts — add manifest)", "")

        self._handle = QLineEdit()
        self._handle.setPlaceholderText("@YourChannelName")

        self._dur = QDoubleSpinBox()
        self._dur.setRange(5.0, 20.0)
        self._dur.setValue(20.0)
        self._dur.setSuffix(" s")
        self._dur.setDecimals(1)
        self._dur.setSingleStep(0.5)

        form = QFormLayout()
        form.addRow("Layout", self._combo)
        form.addRow("Channel handle", self._handle)
        form.addRow("Duration", self._dur)
        layout.addLayout(form)

        self._prog = QProgressBar()
        self._prog.setRange(0, 100)
        self._prog.setValue(0)
        self._prog.hide()
        layout.addWidget(self._prog)

        self._box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._box.accepted.connect(self._on_accept)
        self._box.rejected.connect(self.reject)
        layout.addWidget(self._box)
        self._ok = self._box.button(QDialogButtonBox.StandardButton.Ok)
        if self._ok is not None:
            self._ok.setText("Generate & append…")

    def _on_accept(self) -> None:
        lid = self._combo.currentData()
        if not isinstance(lid, str) or not lid:
            QMessageBox.information(
                self, "End screen", "No end screen layouts were found. Check assets/templates/endscreens/manifest.json."
            )
            return
        if self._worker is not None and self._worker.isRunning():
            return

        handle = self._handle.text().strip() or "@yourchannel"
        duration_s = float(self._dur.value())
        out = LOGS_DIR / f"endscreen_{lid}_{uuid.uuid4().hex[:8]}.mp4"
        req = EndScreenRequest(
            output_path=out,
            layout_id=lid,
            channel_handle=handle,
            duration_s=duration_s,
        )
        self._worker = EndScreenWorker(req, parent=self)
        self._worker.finished_ok.connect(self._on_ok)
        self._worker.failed.connect(self._on_fail)
        self._worker.finished.connect(self._on_w_done)
        self._worker.progress.connect(self._prog.setValue)
        self._prog.setValue(0)
        self._prog.show()
        if self._ok is not None:
            self._ok.setEnabled(False)
        self._worker.start()

    def _on_w_done(self) -> None:
        if self._ok is not None:
            self._ok.setEnabled(True)
        self._prog.hide()

    def _on_ok(self, result: object) -> None:
        if not isinstance(result, Path) or not result.is_file():
            QMessageBox.critical(self, "End screen", "Output file is missing.")
            return
        tail = self._project.duration_ms
        d_ms = max(1, int(round(self._dur.value() * 1000.0)))
        self._project.add_clip(
            result,
            TRACK_VIDEO,
            source_duration_ms=d_ms,
            at_ms=tail,
            source_in_ms=0,
            source_out_ms=d_ms,
        )
        self.accept()

    def _on_fail(self, msg: str) -> None:
        QMessageBox.critical(self, "End screen", msg)
