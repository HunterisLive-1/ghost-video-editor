"""Picture-in-picture layout for clips on the OVERLAY track (Phase 6.4)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from engine.project import PipSettings


class PipDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        clip_name: str = "",
        initial: PipSettings | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Picture in Picture")
        self.resize(420, 260)

        ps = initial or PipSettings()

        title = QLabel(f"PiP layout — {clip_name}" if clip_name else "PiP layout")
        title.setStyleSheet("font-weight: bold;")

        hint = QLabel(
            "Applies when this overlay clip overlaps a VIDEO-track clip during export "
            "(single-clip encode or single-clip merged timeline)."
        )
        hint.setWordWrap(True)
        hint.setObjectName("PanelSubtitle")

        form = QFormLayout()
        self._anchor = QComboBox()
        for val, lab in (
            ("tl", "Top left"),
            ("tr", "Top right"),
            ("bl", "Bottom left"),
            ("br", "Bottom right"),
        ):
            self._anchor.addItem(lab, val)
        idx = self._anchor.findData(ps.anchor)
        self._anchor.setCurrentIndex(max(0, idx))

        self._scale = QDoubleSpinBox()
        self._scale.setRange(0.08, 0.85)
        self._scale.setSingleStep(0.02)
        self._scale.setDecimals(3)
        self._scale.setValue(float(ps.scale))

        self._margin = QSpinBox()
        self._margin.setRange(0, 200)
        self._margin.setValue(int(ps.margin))

        self._ken = QCheckBox("Ken Burns (stored for future export; not applied yet)")
        self._ken.setChecked(bool(ps.ken_burns))

        form.addRow("Corner", self._anchor)
        form.addRow("Width (× main)", self._scale)
        form.addRow("Margin (px)", self._margin)
        form.addRow(self._ken)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addWidget(title)
        root.addWidget(hint)
        root.addLayout(form)
        root.addWidget(buttons)

    def settings(self) -> PipSettings:
        anchor = self._anchor.currentData()
        if not isinstance(anchor, str):
            anchor = "br"
        return PipSettings(
            anchor=anchor,
            scale=float(self._scale.value()),
            margin=int(self._margin.value()),
            ken_burns=bool(self._ken.isChecked()),
        )
