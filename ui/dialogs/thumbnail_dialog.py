"""Phase 13.3 — pick frame, title, and save path for an AI YouTube-style thumbnail."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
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

from engine.project import TRACK_VIDEO, Clip, ProjectModel


class ThumbnailDialog(QDialog):
    def __init__(self, parent=None, *, project: ProjectModel) -> None:
        super().__init__(parent)
        self._project = project
        self.setWindowTitle("AI thumbnail (1280×720)")
        self.setMinimumWidth(500)

        root = QVBoxLayout(self)
        root.addWidget(
            QLabel(
                "Choose a <b>video clip</b> and a <b>moment</b> in its trimmed range, enter a <b>title</b>, "
                "and save a <b>1280×720 JPEG</b>. With <b>Gemini layout</b>, the app asks the model for "
                "text color, position, and a short hook line."
            )
        )
        self._clip: Clip | None = None
        vids = sorted(
            [c for c in project.iter_clips() if c.track_id == TRACK_VIDEO],
            key=lambda c: c.timeline_start_ms,
        )
        if not vids:
            self._empty = True
        else:
            self._empty = False
            from PySide6.QtWidgets import QComboBox

            self._combo = QComboBox()
            for c in vids:
                self._combo.addItem(
                    f"{c.name} @ {c.timeline_start_ms // 1000}s",
                    c.id,
                )

        if self._empty:
            root.addWidget(QLabel("Add a video clip to the timeline first."))
        else:
            form = QFormLayout()
            form.addRow("Clip", self._combo)
            self._slider = QSlider(Qt.Orientation.Horizontal)
            self._slider.setRange(0, 1000)
            self._slider.setValue(200)
            self._slider.setToolTip("Position within the clip trim (0 = in-point, 1000 = out-point).")
            self._pos_label = QLabel("")
            self._slider.valueChanged.connect(self._update_pos_label)
            self._combo.currentIndexChanged.connect(self._on_clip_changed)
            row = QHBoxLayout()
            row.addWidget(self._slider, 1)
            form.addRow("Frame in clip", row)
            form.addRow("", self._pos_label)
            self._title = QLineEdit()
            self._title.setPlaceholderText("Video title (shown on thumbnail)")
            self._ai = QCheckBox("Use Gemini for colors / hook (needs GEMINI_API_KEY)")
            self._ai.setChecked(True)
            self._out = QLineEdit()
            self._out.setReadOnly(True)
            btn = QPushButton("Browse…")
            btn.clicked.connect(self._pick_out)
            orow = QHBoxLayout()
            orow.addWidget(self._out, 1)
            orow.addWidget(btn)
            form.addRow("Title", self._title)
            form.addRow(self._ai)
            form.addRow("Save as", orow)
            root.addLayout(form)
            self._sync_playhead()
            self._update_pos_label()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        if buttons.button(QDialogButtonBox.StandardButton.Ok) is not None:
            buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Generate")
        root.addWidget(buttons)

    def _current_clip(self) -> Clip | None:
        if self._empty:
            return None
        cid = self._combo.currentData()
        if not isinstance(cid, str):
            return None
        return self._project.get_clip(cid)

    def _on_clip_changed(self, *_a: int) -> None:
        self._clip = self._current_clip()
        if hasattr(self, "_pos_label"):
            self._update_pos_label()

    def _sync_playhead(self) -> None:
        c = self._current_clip()
        if c is None or not hasattr(self, "_slider"):
            return
        p = self._project.position_ms
        if c.contains_timeline_ms(p):
            t_rel = p - c.timeline_start_ms
            span = max(1, c.source_out_ms - c.source_in_ms)
            # timeline ms -> source offset
            s = c.speed
            if abs(s) < 1e-9:
                s = 1.0
            src_off = t_rel * s
            r = int(max(0, min(1000, 1000 * src_off / span)))
            self._slider.setValue(r)

    def _update_pos_label(self) -> None:
        c = self._current_clip()
        if c is None or not hasattr(self, "_pos_label"):
            return
        t = self.source_at_ms()
        self._pos_label.setText(f"Source time ≈ {t / 1000.0:.2f}s (frame grab)")

    def source_at_ms(self) -> int:
        c = self._current_clip()
        if c is None:
            return 0
        span = max(1, c.source_out_ms - c.source_in_ms)
        u = self._slider.value() / 1000.0
        return c.source_in_ms + int(u * (span - 1))

    def _pick_out(self) -> None:
        c = self._current_clip()
        stem = Path(c.source_path).stem if c else "thumbnail"
        p, _ = QFileDialog.getSaveFileName(
            self,
            "Save thumbnail",
            str(Path.home() / f"{stem}_thumb.jpg"),
            "JPEG (*.jpg *.jpeg);;All files (*.*)",
        )
        if p:
            self._out.setText(p)

    def build_request(self) -> "ThumbnailRequest | None":
        if self._empty:
            return None
        from engine.thumbnail_worker import ThumbnailRequest

        c = self._current_clip()
        if c is None:
            return None
        dest = (self._out.text() or "").strip()
        if not dest:
            return None
        return ThumbnailRequest(
            source_path=c.source_path,
            source_at_ms=self.source_at_ms(),
            title=self._title.text().strip() or c.name,
            output_path=Path(dest),
            use_gemini_layout=self._ai.isChecked(),
        )

