"""Per-clip color grading and LUT (Phase 6.1)."""

from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QWidget,
)

from engine.command_history import CommandHistory, SetColorSettingsCommand
from engine.lut_catalog import load_lut_manifest
from engine.project import TRACK_VIDEO, Clip, ColorSettings, ProjectModel

from ._common import PanelFrame


class ColorPanel(PanelFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Color",
            subtitle="EQ, hue, LUT — applied on single-clip export (and single-clip merged).",
            parent=parent,
        )
        self._project: ProjectModel | None = None
        self._history: CommandHistory | None = None
        self._clip_id: str | None = None
        self._loading = False

        form = QFormLayout()
        self._brightness = self._make_slider(-100, 100, 0)
        self._brightness.valueChanged.connect(self._on_ctrl_changed)
        form.addRow("Brightness", self._row_with_value(self._brightness, "br"))

        self._contrast = self._make_slider(25, 400, 100)
        self._contrast.valueChanged.connect(self._on_ctrl_changed)
        form.addRow("Contrast", self._row_with_value(self._contrast, "ratio"))

        self._saturation = self._make_slider(0, 400, 100)
        self._saturation.valueChanged.connect(self._on_ctrl_changed)
        form.addRow("Saturation", self._row_with_value(self._saturation, "ratio"))

        self._hue = self._make_slider(-180, 180, 0)
        self._hue.valueChanged.connect(self._on_ctrl_changed)
        form.addRow("Hue °", self._row_with_value(self._hue, "hue"))

        self._lut = QComboBox()
        self._lut.addItem("— None —", None)
        for info in load_lut_manifest():
            self._lut.addItem(info.label, info.id)
        self._lut.currentIndexChanged.connect(self._on_lut_changed)
        form.addRow("LUT", self._lut)

        self.body.addLayout(form)

        btn_row = QHBoxLayout()
        reset = QPushButton("Reset")
        reset.clicked.connect(self._on_reset)
        btn_row.addWidget(reset)
        btn_row.addStretch(1)
        self.body.addLayout(btn_row)

        self.setEnabled(False)

    def _make_slider(self, lo: int, hi: int, default: int) -> QSlider:
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setValue(default)
        return s

    def _row_with_value(self, slider: QSlider, kind: str) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(slider, stretch=1)
        lab = QLabel("")
        lab.setMinimumWidth(52)
        lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._sync_slider_label(slider, lab, kind)
        slider.valueChanged.connect(
            lambda _v, sl=slider, lb=lab, k=kind: self._sync_slider_label(sl, lb, k)
        )
        lay.addWidget(lab)
        return w

    def _sync_slider_label(self, slider: QSlider, lab: QLabel, kind: str) -> None:
        v = slider.value()
        if kind == "br":
            lab.setText(f"{v / 100.0:.2f}")
        elif kind == "ratio":
            lab.setText(f"{v / 100.0:.2f}")
        else:
            lab.setText(f"{v}°")

    def bind_project(self, project: ProjectModel) -> None:
        self._project = project
        project.clip_updated.connect(self._on_clip_updated)
        project.clip_removed.connect(self._on_clip_removed)

    def set_command_history(self, history: CommandHistory | None) -> None:
        self._history = history

    def set_clip_id(self, clip_id: str | None) -> None:
        self._clip_id = clip_id
        self._reload()

    def _clip(self) -> Clip | None:
        if self._project is None or self._clip_id is None:
            return None
        return self._project.get_clip(self._clip_id)

    def _on_clip_updated(self, clip: Clip) -> None:
        if clip.id == self._clip_id:
            self._reload()

    def _on_clip_removed(self, clip_id: str) -> None:
        if clip_id == self._clip_id:
            self.set_clip_id(None)

    def _reload(self) -> None:
        clip = self._clip()
        if clip is None:
            self.setEnabled(False)
            return
        if clip.track_id != TRACK_VIDEO:
            self.setEnabled(False)
            return

        self.setEnabled(True)
        self._loading = True
        try:
            cs = clip.color_settings
            self._brightness.setValue(int(round(cs.brightness * 100)))
            self._contrast.setValue(int(round(cs.contrast * 100)))
            self._saturation.setValue(int(round(cs.saturation * 100)))
            self._hue.setValue(int(round(cs.hue_degrees)))

            idx = 0
            for i in range(self._lut.count()):
                if self._lut.itemData(i) == cs.lut_id:
                    idx = i
                    break
            self._lut.setCurrentIndex(idx)
        finally:
            self._loading = False

    def _read_settings(self) -> ColorSettings:
        return ColorSettings(
            brightness=self._brightness.value() / 100.0,
            contrast=self._contrast.value() / 100.0,
            saturation=self._saturation.value() / 100.0,
            hue_degrees=float(self._hue.value()),
            lut_id=self._lut.currentData(),
        )

    def _commit(self) -> None:
        if self._loading or self._project is None or self._clip_id is None:
            return
        clip = self._clip()
        if clip is None:
            return
        after = self._read_settings()
        if clip.color_settings == after:
            return
        before = copy.deepcopy(clip.color_settings)
        self._project.set_clip_color_settings(self._clip_id, after)
        if self._history is not None:
            self._history.push(
                SetColorSettingsCommand(self._clip_id, before, after)
            )

    def _on_ctrl_changed(self, _v: int) -> None:
        self._commit()

    def _on_lut_changed(self, _i: int) -> None:
        self._commit()

    def _on_reset(self) -> None:
        if self._project is None or self._clip_id is None:
            return
        self._project.set_clip_color_settings(self._clip_id, ColorSettings())
