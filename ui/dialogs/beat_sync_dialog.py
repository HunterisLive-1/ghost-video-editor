"""Pick a music clip (or file), run beat detection, apply orange beat marks on timeline."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from engine.beat_sync_worker import BeatSyncRequest, BeatSyncWorker
from engine.media_probe import probe as probe_media
from engine.project import TRACK_AUDIO, ProjectModel


class BeatSyncDialog(QDialog):
    def __init__(self, parent, project: ProjectModel) -> None:
        super().__init__(parent)
        self.setWindowTitle("Beat sync")
        self._project = project
        self._worker: BeatSyncWorker | None = None

        lay = QVBoxLayout(self)
        lay.addWidget(
            QLabel(
                "Detect beats from an <b>audio</b> clip or a file, then show "
                "orange lines on the timeline. Requires librosa (see requirements.txt)."
            )
        )

        row = QHBoxLayout()
        self._combo = QComboBox()
        self._combo.setMinimumWidth(320)
        self._refresh_combo()
        row.addWidget(self._combo, 1)
        browse = QPushButton("Browse file…")
        browse.clicked.connect(self._browse_file)
        row.addWidget(browse)
        lay.addLayout(row)

        self._status = QLabel("")
        self._status.setStyleSheet("color: #8A8A96;")
        self._status.setWordWrap(True)
        lay.addWidget(self._status)

        action = QHBoxLayout()
        self._btn_go = QPushButton("Detect beats")
        self._btn_go.clicked.connect(self._run_detect)
        self._btn_clear = QPushButton("Clear markers")
        self._btn_clear.clicked.connect(self._clear)
        action.addWidget(self._btn_go)
        action.addWidget(self._btn_clear)
        action.addStretch(1)
        lay.addLayout(action)

        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row_c = QHBoxLayout()
        row_c.addStretch(1)
        row_c.addWidget(close)
        lay.addLayout(row_c)

    def _refresh_combo(self) -> None:
        self._combo.clear()
        for c in self._project.clips_on_track(TRACK_AUDIO):
            self._combo.addItem(
                f"{c.name} @ {c.timeline_start_ms} ms", ("clip", c.id)
            )
        if self._combo.count() == 0:
            self._combo.addItem("(no clips on AUDIO — use Browse file)", None)

    def _browse_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Audio file",
            str(Path.home()),
            "Audio (*.mp3 *.wav *.flac *.m4a *.aac *.ogg);;All (*.*)",
        )
        if not path:
            return
        p = Path(path)
        out_ms = 300_000
        try:
            info = probe_media(p)
            if info.duration_ms and info.duration_ms > 0:
                out_ms = int(info.duration_ms)
        except OSError:
            pass
        self._combo.insertItem(0, f"{p.name} (file, {out_ms/1000:.0f}s)", ("file", p, 0, out_ms, 0))
        self._combo.setCurrentIndex(0)

    def _request_from_ui(self) -> BeatSyncRequest | None:
        data = self._combo.currentData()
        if data is None:
            return None
        if not isinstance(data, tuple) or len(data) < 2:
            return None
        if data[0] == "clip":
            c = self._project.get_clip(str(data[1]))
            if c is None:
                return None
            return BeatSyncRequest(
                source_path=c.source_path,
                source_in_ms=c.source_in_ms,
                source_out_ms=c.source_out_ms,
                timeline_start_ms=c.timeline_start_ms,
            )
        if data[0] == "file":
            _, p, a, b, t0 = data
            return BeatSyncRequest(
                source_path=Path(p),
                source_in_ms=int(a),
                source_out_ms=int(b),
                timeline_start_ms=int(t0),
            )
        return None

    def _run_detect(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        req = self._request_from_ui()
        if req is None:
            QMessageBox.information(
                self, "Beat sync", "Select an audio clip (AUDIO track) or use Browse file."
            )
            return
        self._status.setText("Analyzing… (librosa; first run can be slow)")
        self._btn_go.setEnabled(False)
        w = BeatSyncWorker(req, parent=self)
        self._worker = w
        w.finished_ok.connect(self._on_done)
        w.failed.connect(self._on_fail)
        w.finished.connect(self._on_worker_done)
        w.start()

    def _on_done(self, times: object) -> None:
        if isinstance(times, list):
            self._project.set_beat_markers([int(t) for t in times])
            self._status.setText(f"Applied {len(times)} beat markers on the timeline.")
        else:
            self._status.setText("Unexpected result.")

    def _on_fail(self, msg: str) -> None:
        self._status.setText(f"Failed: {msg}")
        from utils.logger import log

        log.error("Beat sync: {}", msg)

    def _on_worker_done(self) -> None:
        self._worker = None
        self._btn_go.setEnabled(True)

    def _clear(self) -> None:
        self._project.clear_beat_markers()
        self._status.setText("Beat markers cleared.")
