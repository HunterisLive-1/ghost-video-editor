"""Per-track volume / pan / mute / solo (Phase 5.3).

Phase 10 — on Video / Audio strips: denoise (afftdn), 3-band EQ, EBU loudnorm;
values apply on **merged and single-clip** export.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from engine.audio_mix import linear_db_label
from engine.project import (
    TRACK_AUDIO,
    TRACK_OVERLAY,
    TRACK_SUBS,
    TRACK_VIDEO,
    ProjectModel,
    TrackSettings,
)

from ._common import PanelFrame


def _label_for_eq_slider(slider: QSlider, lab: QLabel) -> None:
    v = slider.value() / 10.0
    lab.setText(f"{v:+.1f}")


class _Strip(QWidget):
    def __init__(
        self,
        track_id: str,
        title: str,
        on_change,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._track_id = track_id
        self._on_change = on_change
        self._loading = False
        self._has_audio_fx = track_id in (TRACK_VIDEO, TRACK_AUDIO, TRACK_OVERLAY)
        self._has_duck = track_id == TRACK_AUDIO

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)

        head = QLabel(title)
        head.setObjectName("PanelHeader")
        grid.addWidget(head, 0, 0, 1, 4)

        self._db = QLabel("0.0 dB")
        self._db.setObjectName("PanelSubtitle")
        grid.addWidget(self._db, 1, 0)

        self._vol = QSlider(Qt.Horizontal)
        self._vol.setRange(0, 200)
        self._vol.setValue(100)
        self._vol.setToolTip("Track volume (100% = unity)")
        self._vol.valueChanged.connect(self._emit_change)
        grid.addWidget(self._vol, 1, 1)

        pan_l = QLabel("Pan")
        grid.addWidget(pan_l, 1, 2)

        self._pan = QSlider(Qt.Horizontal)
        self._pan.setRange(-100, 100)
        self._pan.setValue(0)
        self._pan.setToolTip("Stereo pan (L ← → R)")
        self._pan.valueChanged.connect(self._emit_change)
        grid.addWidget(self._pan, 1, 3)

        row2 = QHBoxLayout()
        self._mute = QCheckBox("M")
        self._mute.setToolTip("Mute")
        self._mute.toggled.connect(self._emit_change)
        row2.addWidget(self._mute)
        self._solo = QCheckBox("S")
        self._solo.setToolTip("Solo (other tracks muted unless also solo)")
        self._solo.toggled.connect(self._emit_change)
        row2.addWidget(self._solo)
        row2.addStretch(1)
        grid.addLayout(row2, 2, 0, 1, 4)

        self._nr: QCheckBox | None = None
        self._nr_sl: QSlider | None = None
        self._eq_b: QSlider | None = None
        self._eq_m: QSlider | None = None
        self._eq_t: QSlider | None = None
        self._eq_b_l: QLabel | None = None
        self._eq_m_l: QLabel | None = None
        self._eq_t_l: QLabel | None = None
        self._loud: QCheckBox | None = None
        self._duck: QCheckBox | None = None
        self._duck_att: QSpinBox | None = None
        self._duck_rel: QSpinBox | None = None
        self._duck_thr: QDoubleSpinBox | None = None
        self._duck_ratio: QDoubleSpinBox | None = None

        if self._has_audio_fx:
            self._nr = QCheckBox("Denoise")
            self._nr.setToolTip("FFmpeg afftdn on export")
            self._nr.toggled.connect(self._emit_change)
            self._nr_sl = QSlider(Qt.Horizontal)
            self._nr_sl.setRange(0, 100)
            self._nr_sl.setValue(50)
            self._nr_sl.setToolTip("Noise reduction strength")
            self._nr_sl.valueChanged.connect(self._emit_change)
            nr_h = QHBoxLayout()
            nr_h.addWidget(self._nr)
            nr_h.addWidget(self._nr_sl, 1)
            grid.addLayout(nr_h, 3, 0, 1, 4)

            eq = QHBoxLayout()
            for label, w_attr, l_attr, tip in [
                ("Bass 100Hz", "_eq_b", "_eq_b_l", "EQ low shelf"),
                ("Mid 1k", "_eq_m", "_eq_m_l", "EQ mid"),
                ("High 10k", "_eq_t", "_eq_t_l", "EQ high shelf"),
            ]:
                col = QVBoxLayout()
                top = QHBoxLayout()
                lab_t = QLabel(label)
                top.addWidget(lab_t)
                lab_v = QLabel("0.0")
                lab_v.setObjectName("PanelSubtitle")
                setattr(self, l_attr, lab_v)
                top.addWidget(lab_v)
                top.addStretch(1)
                col.addLayout(top)
                sl = QSlider(Qt.Horizontal)
                sl.setRange(-120, 120)
                sl.setValue(0)
                sl.setToolTip(f"{tip} (−12..+12 dB)")
                sl.setSingleStep(5)
                sl.valueChanged.connect(self._make_eq_cb(sl, lab_v))
                sl.valueChanged.connect(self._emit_change)
                setattr(self, w_attr, sl)
                col.addWidget(sl)
                eq.addLayout(col, 1)
            grid.addLayout(eq, 4, 0, 1, 4)

            self._loud = QCheckBox("Loudnorm (EBU R128, −16 LUFS)")
            self._loud.setToolTip("Single-pass loudnorm on export")
            self._loud.toggled.connect(self._emit_change)
            grid.addWidget(self._loud, 5, 0, 1, 4)

        if self._has_duck:
            self._duck = QCheckBox("Duck to video (merge export)")
            self._duck.setToolTip(
                "Sidechain-compress this track when the video bus has sound; "
                "needs at least one clip on the audio track."
            )
            self._duck.toggled.connect(self._emit_change)
            self._duck_att = QSpinBox()
            self._duck_att.setRange(1, 2000)
            self._duck_att.setValue(50)
            self._duck_att.setSuffix(" ms")
            self._duck_att.setToolTip("Attack")
            self._duck_att.valueChanged.connect(self._emit_change)
            self._duck_rel = QSpinBox()
            self._duck_rel.setRange(1, 4000)
            self._duck_rel.setValue(300)
            self._duck_rel.setSuffix(" ms")
            self._duck_rel.setToolTip("Release")
            self._duck_rel.valueChanged.connect(self._emit_change)
            self._duck_thr = QDoubleSpinBox()
            self._duck_thr.setRange(0.001, 0.5)
            self._duck_thr.setDecimals(3)
            self._duck_thr.setSingleStep(0.005)
            self._duck_thr.setValue(0.04)
            self._duck_thr.setToolTip("Sidechain threshold")
            self._duck_thr.valueChanged.connect(self._emit_change)
            self._duck_ratio = QDoubleSpinBox()
            self._duck_ratio.setRange(0.5, 20.0)
            self._duck_ratio.setDecimals(1)
            self._duck_ratio.setValue(4.0)
            self._duck_ratio.setToolTip("Compression ratio")
            self._duck_ratio.valueChanged.connect(self._emit_change)
            dr = QHBoxLayout()
            dr.addWidget(self._duck)
            dr.addWidget(QLabel("Att"))
            dr.addWidget(self._duck_att)
            dr.addWidget(QLabel("Rel"))
            dr.addWidget(self._duck_rel)
            dr.addWidget(QLabel("Thr"))
            dr.addWidget(self._duck_thr)
            dr.addWidget(QLabel("Ratio"))
            dr.addWidget(self._duck_ratio)
            dr.addStretch(1)
            grid.addLayout(dr, 6, 0, 1, 4)

        if track_id == TRACK_SUBS:
            self._vol.setEnabled(False)
            self._pan.setEnabled(False)
            self._mute.setEnabled(False)
            self._solo.setEnabled(False)
            self._db.setText("—")

    def _make_eq_cb(self, sl: QSlider, lab: QLabel):
        def _on(_v: int) -> None:
            _label_for_eq_slider(sl, lab)

        return _on

    def apply_settings(self, ts: TrackSettings) -> None:
        self._loading = True
        try:
            self._vol.setValue(int(round(max(0.0, min(2.0, ts.volume)) * 100)))
            self._pan.setValue(int(round(max(-1.0, min(1.0, ts.pan)) * 100)))
            self._mute.setChecked(ts.muted)
            self._solo.setChecked(ts.solo)
            if self._has_audio_fx and self._nr and self._nr_sl:
                self._nr.setChecked(ts.noise_reduce)
                self._nr_sl.setValue(int(max(0, min(100, round(ts.noise_strength)))))
            if self._has_audio_fx and self._eq_b and self._eq_m and self._eq_t:
                self._eq_b.setValue(
                    int(max(-120, min(120, round(ts.eq_bass_db * 10))))
                )
                self._eq_m.setValue(
                    int(max(-120, min(120, round(ts.eq_mid_db * 10))))
                )
                self._eq_t.setValue(
                    int(max(-120, min(120, round(ts.eq_treble_db * 10))))
                )
                if self._eq_b_l and self._eq_m_l and self._eq_t_l:
                    _label_for_eq_slider(self._eq_b, self._eq_b_l)
                    _label_for_eq_slider(self._eq_m, self._eq_m_l)
                    _label_for_eq_slider(self._eq_t, self._eq_t_l)
            if self._has_audio_fx and self._loud is not None:
                self._loud.setChecked(ts.loudnorm)
            if self._has_duck and self._duck and self._duck_att and self._duck_rel:
                self._duck.setChecked(ts.duck_against_video)
                self._duck_att.setValue(int(max(1, min(2000, ts.duck_attack_ms))))
                self._duck_rel.setValue(int(max(1, min(4000, ts.duck_release_ms))))
                if self._duck_thr is not None:
                    self._duck_thr.setValue(
                        float(max(0.001, min(0.5, ts.duck_threshold)))
                    )
                if self._duck_ratio is not None:
                    self._duck_ratio.setValue(
                        float(max(0.5, min(20.0, ts.duck_ratio)))
                    )
            self._refresh_db_label()
        finally:
            self._loading = False

    def read_settings(self) -> TrackSettings:
        if not self._has_audio_fx:
            return TrackSettings(
                volume=self._vol.value() / 100.0,
                pan=self._pan.value() / 100.0,
                muted=self._mute.isChecked(),
                solo=self._solo.isChecked(),
            )
        assert self._nr is not None and self._nr_sl is not None
        assert self._eq_b is not None and self._eq_m is not None and self._eq_t is not None
        assert self._loud is not None
        if self._track_id in (TRACK_VIDEO, TRACK_OVERLAY):
            return TrackSettings(
                volume=self._vol.value() / 100.0,
                pan=self._pan.value() / 100.0,
                muted=self._mute.isChecked(),
                solo=self._solo.isChecked(),
                noise_reduce=self._nr.isChecked(),
                noise_strength=float(self._nr_sl.value()),
                eq_bass_db=self._eq_b.value() / 10.0,
                eq_mid_db=self._eq_m.value() / 10.0,
                eq_treble_db=self._eq_t.value() / 10.0,
                loudnorm=self._loud.isChecked(),
            )
        assert self._has_duck and self._duck and self._duck_att and self._duck_rel
        assert self._duck_thr is not None and self._duck_ratio is not None
        return TrackSettings(
            volume=self._vol.value() / 100.0,
            pan=self._pan.value() / 100.0,
            muted=self._mute.isChecked(),
            solo=self._solo.isChecked(),
            noise_reduce=self._nr.isChecked(),
            noise_strength=float(self._nr_sl.value()),
            eq_bass_db=self._eq_b.value() / 10.0,
            eq_mid_db=self._eq_m.value() / 10.0,
            eq_treble_db=self._eq_t.value() / 10.0,
            loudnorm=self._loud.isChecked(),
            duck_against_video=self._duck.isChecked(),
            duck_threshold=self._duck_thr.value(),
            duck_ratio=self._duck_ratio.value(),
            duck_attack_ms=self._duck_att.value(),
            duck_release_ms=self._duck_rel.value(),
        )

    def _refresh_db_label(self) -> None:
        if self._track_id == TRACK_SUBS:
            return
        self._db.setText(linear_db_label(self._vol.value() / 100.0))

    def _emit_change(self) -> None:
        if self._loading:
            return
        self._refresh_db_label()
        self._on_change(self._track_id)


class AudioMixerPanel(PanelFrame):
    """Per-track strips: main video, overlay, dedicated audio, subs (FFmpeg on export)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Mixer",
            subtitle="Volume / pan / mute & solo: live preview. Denoise, EQ, loudness: on export (FFmpeg).",
            parent=parent,
        )
        self._project: ProjectModel | None = None
        self._strips: dict[str, _Strip] = {}

        row = QHBoxLayout()
        row.setSpacing(12)
        for tid, label in (
            (TRACK_VIDEO, "Video"),
            (TRACK_OVERLAY, "Overlay"),
            (TRACK_AUDIO, "Audio"),
            (TRACK_SUBS, "Subs"),
        ):
            strip = _Strip(tid, label, self._strip_changed)
            self._strips[tid] = strip
            row.addWidget(strip, stretch=1)
        self.body.addLayout(row)

    def bind_project(self, project: ProjectModel) -> None:
        self._project = project
        project.track_settings_changed.connect(self._on_track_settings_changed)
        self._sync_from_project()

    def _on_track_settings_changed(self, track_id: str) -> None:
        if self._project is None or track_id not in self._strips:
            return
        self._strips[track_id].apply_settings(self._project.get_track_settings(track_id))

    def _strip_changed(self, track_id: str) -> None:
        if self._project is None:
            return
        strip = self._strips.get(track_id)
        if strip is None:
            return
        self._project.set_track_settings(track_id, strip.read_settings())

    def _sync_from_project(self) -> None:
        if self._project is None:
            return
        for tid, strip in self._strips.items():
            strip.apply_settings(self._project.get_track_settings(tid))
