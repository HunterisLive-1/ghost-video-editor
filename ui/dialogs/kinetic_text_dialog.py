"""Phase 12.2 — map lyrics/callouts to beat times, insert one kinetic ``TextClip``."""

from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from engine.kinetic_text_worker import KineticTextRequest, KineticTextResult, KineticTextWorker
from engine.project import TRACK_AUDIO, ProjectModel
from engine.text_clip import TextAnimation


class KineticTextDialog(QDialog):
    def __init__(self, parent, *, project: ProjectModel) -> None:
        super().__init__(parent)
        self._project = project
        self._worker: KineticTextWorker | None = None
        self.setWindowTitle("Kinetic text (beat sync)")
        self.setMinimumWidth(480)

        lay = QVBoxLayout(self)
        lay.addWidget(
            QLabel(
                "Type a line or lyrics (words separated by spaces). Each word gets a "
                "time slot from <b>orange beat markers</b> (in range) and/or an "
                "<b>audio</b> clip (librosa). If neither fits, times are evenly spaced."
            )
        )

        self._body = QPlainTextEdit()
        self._body.setPlaceholderText("e.g. every word gets its own beat")
        self._body.setFixedHeight(90)
        lay.addWidget(self._body)

        form = QFormLayout()
        self._combo = QComboBox()
        self._refresh_audio_combo()
        form.addRow("Audio for beats:", self._combo)

        self._markers = QCheckBox("Prefer timeline beat markers in this range")
        self._markers.setToolTip("Uses orange lines from **Edit → Beat sync…** that fall in the same time span.")
        n_mark = len(project.get_beat_markers())
        self._markers.setEnabled(n_mark > 0)
        if n_mark:
            self._markers.setChecked(True)
        else:
            self._markers.setToolTip("No beat markers — run **Beat sync** first, or use an audio clip.")
        form.addRow(self._markers)

        self._style = QComboBox()
        for key, label in (("fade", "Pop (per-word fade)"), ("none", "Hard (instant)")):
            self._style.addItem(label, key)
        form.addRow("Word look:", self._style)

        self._dur = QSpinBox()
        self._dur.setRange(1000, 300_000)
        self._dur.setValue(8000)
        self._dur.setSingleStep(500)
        self._dur.setSuffix(" ms")
        form.addRow("Kinetic block length:", self._dur)

        self._fs = QSpinBox()
        self._fs.setRange(12, 160)
        self._fs.setValue(56)
        form.addRow("Font size:", self._fs)
        lay.addLayout(form)

        self._prog = QProgressBar()
        self._prog.setRange(0, 100)
        self._prog.setValue(0)
        self._prog.hide()
        lay.addWidget(self._prog)

        self._box = QDialogButtonBox()
        self._go = self._box.addButton("Build at playhead", QDialogButtonBox.ButtonRole.ActionRole)
        self._go.setToolTip("Compute beat map and add TEXT clip at the playhead")
        self._close = self._box.addButton(QDialogButtonBox.StandardButton.Close)
        self._go.clicked.connect(self._on_build)
        self._close.clicked.connect(self.reject)
        lay.addWidget(self._box)

    def _refresh_audio_combo(self) -> None:
        self._combo.clear()
        self._combo.addItem("(none — use markers or even spacing)", None)
        for c in self._project.clips_on_track(TRACK_AUDIO):
            self._combo.addItem(
                f"{c.name} @ {c.timeline_start_ms // 1000}s", c.id
            )

    def _on_build(self) -> None:
        text = self._body.toPlainText().strip()
        if not text:
            QMessageBox.information(self, "Kinetic text", "Enter at least one word.")
            return
        if self._worker is not None and self._worker.isRunning():
            return

        use_mark = self._markers.isChecked() and self._markers.isEnabled()
        markers = self._project.get_beat_markers() if use_mark else []

        aid = self._combo.currentData()
        aclip = None
        if isinstance(aid, str) and aid:
            aclip = self._project.get_clip(aid)
            if aclip is not None and aclip.track_id != TRACK_AUDIO:
                aclip = None
        if aclip is not None:
            aclip = copy.deepcopy(aclip)

        t0 = self._project.position_ms
        d = self._dur.value()
        req = KineticTextRequest(
            text=text,
            text_start_ms=t0,
            text_duration_ms=d,
            audio_clip=aclip,
            use_timeline_beat_markers=use_mark,
            project_beat_markers_ms=tuple(markers),
        )
        self._worker = KineticTextWorker(req, parent=self)
        self._worker.finished_ok.connect(self._on_ok)
        self._worker.failed.connect(self._on_fail)
        self._worker.finished.connect(self._on_w_done)
        self._worker.progress.connect(self._prog.setValue)
        self._prog.setValue(0)
        self._prog.show()
        self._go.setEnabled(False)
        self._worker.start()

    def _on_w_done(self) -> None:
        self._go.setEnabled(True)
        self._prog.hide()

    def _on_ok(self, result: object) -> None:
        if not isinstance(result, KineticTextResult) or not result.layout.words:
            QMessageBox.information(
                self,
                "Kinetic text",
                "No word timings were produced. Add text with words separated by spaces.",
            )
            return
        st = str(self._style.currentData() or "fade")
        t0 = self._project.position_ms
        self._project.add_text_clip(
            text=result.display_text,
            timeline_start_ms=t0,
            duration_ms=self._dur.value(),
            font_size=self._fs.value(),
            box=1,
            box_color="black@0.4",
            x_expr="(w-text_w)/2",
            y_expr="(h-text_h)/2",
            animation=TextAnimation(kind="none", fade_in_ms=0, fade_out_ms=0),
            template_id=None,
            kinetic_words=[tuple(x) for x in result.layout.words],
            kinetic_style=st,
        )
        self.accept()

    def _on_fail(self, msg: str) -> None:
        QMessageBox.critical(self, "Kinetic text", msg)
