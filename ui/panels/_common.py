"""Shared widgets used by multiple panels."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class PanelFrame(QFrame):
    """A rounded card with a header label and a body layout.

    Each panel in the main window wraps its content in one of these so
    the dark theme's panel styling (see ``style.qss``) is applied uniformly.
    """

    def __init__(self, title: str, subtitle: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("panel", True)
        self.setFrameShape(QFrame.NoFrame)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QLabel(title)
        header.setObjectName("PanelHeader")
        outer.addWidget(header)

        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("PanelSubtitle")
            outer.addWidget(sub)

        self._body = QWidget(self)
        self._body_layout = QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(8, 8, 8, 8)
        self._body_layout.setSpacing(6)
        outer.addWidget(self._body, stretch=1)

    @property
    def body(self) -> QVBoxLayout:
        """Layout for panel-specific content."""
        return self._body_layout
