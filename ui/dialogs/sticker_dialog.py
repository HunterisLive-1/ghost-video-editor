"""GIF/WebP loop toggle for OVERLAY clips (Phase 7.4)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from engine.project import StickerSettings


class StickerDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        clip_name: str = "",
        initial: StickerSettings | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Sticker / GIF")
        self.resize(400, 160)

        st = initial or StickerSettings()

        title = QLabel(f"Sticker — {clip_name}" if clip_name else "Sticker / GIF")
        title.setStyleSheet("font-weight: bold;")

        hint = QLabel(
            "When enabled, the animation loops for the full time this clip overlaps "
            "the main video during export (single-clip or single-clip merged timeline)."
        )
        hint.setWordWrap(True)
        hint.setObjectName("PanelSubtitle")

        self._loop = QCheckBox("Loop animation for full overlap on export")
        self._loop.setChecked(bool(st.loop))

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addWidget(title)
        root.addWidget(hint)
        root.addWidget(self._loop)
        root.addWidget(buttons)

    def settings(self) -> StickerSettings:
        return StickerSettings(loop=bool(self._loop.isChecked()))
