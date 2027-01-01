"""Reframe clip to a target aspect — center crop or Gemini focal hint (Phase 8.3)."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ai.gemini_client import status as gemini_status


@dataclass(frozen=True)
class ReframeOptions:
    aspect_w: int
    aspect_h: int
    long_edge_px: int
    mode: str  # "center" | "smart"


_PRESETS: list[tuple[str, int, int, int]] = [
    ("Vertical 9:16 (Shorts / TikTok)", 9, 16, 1920),
    ("Landscape 16:9", 16, 9, 1080),
    ("Square 1:1", 1, 1, 1080),
    ("Portrait 4:5", 4, 5, 1350),
]


class ReframeDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Reframe clip")
        self.resize(440, 320)

        root = QVBoxLayout(self)
        intro = QLabel(
            "Crops and scales the **trimmed** part of this clip to a target frame. "
            "Center uses a geometric crop; Smart samples one frame and asks Gemini "
            "where the subject sits."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color:#8A8A96;")
        root.addWidget(intro)

        form = QFormLayout()
        self._preset = QComboBox()
        for label, aw, ah, le in _PRESETS:
            self._preset.addItem(label, (aw, ah, le))
        self._preset.currentIndexChanged.connect(self._on_preset_changed)
        form.addRow("Target:", self._preset)

        self._long_edge = QSpinBox()
        self._long_edge.setRange(480, 3840)
        self._long_edge.setSingleStep(2)
        form.addRow("Long edge (px):", self._long_edge)

        root.addLayout(form)

        crop_box = QGroupBox("Crop")
        cv = QVBoxLayout(crop_box)
        self._radio_center = QRadioButton("Center crop")
        self._radio_center.setChecked(True)
        self._radio_smart = QRadioButton("Smart (Gemini — subject-aware)")
        st = gemini_status()
        if not st.configured:
            self._radio_smart.setEnabled(False)
            self._radio_smart.setToolTip(
                "Add GEMINI_API_KEY to .env to enable smart crop."
            )
        self._grp = QButtonGroup(self)
        self._grp.addButton(self._radio_center)
        self._grp.addButton(self._radio_smart)
        cv.addWidget(self._radio_center)
        cv.addWidget(self._radio_smart)
        root.addWidget(crop_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._on_preset_changed()

    def _on_preset_changed(self, *_i: int) -> None:
        data = self._preset.currentData()
        if isinstance(data, tuple) and len(data) == 3:
            _aw, _ah, le = data
            self._long_edge.setValue(int(le))

    def options(self) -> ReframeOptions:
        data = self._preset.currentData()
        if isinstance(data, tuple) and len(data) == 3:
            aw, ah = int(data[0]), int(data[1])
        else:
            aw, ah = 9, 16
        mode = "smart" if self._radio_smart.isChecked() else "center"
        le = int(self._long_edge.value())
        le -= le % 2
        return ReframeOptions(
            aspect_w=aw,
            aspect_h=ah,
            long_edge_px=max(64, le),
            mode=mode,
        )
