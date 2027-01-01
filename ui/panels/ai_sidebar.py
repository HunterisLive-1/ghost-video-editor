"""Right-side AI Control Center panel.

Three big action buttons broadcast an ``action_requested(id, title)``
signal. The main window subscribes and kicks off the matching worker
on a QThread. While the worker runs, ``set_busy(action_id, True)``
disables the button and shows a "Working..." label so the user can't
re-fire the same action twice.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from ai.gemini_client import status as gemini_status

from ._common import PanelFrame


ACTIONS: list[tuple[str, str, str]] = [
    ("auto_cut", "AI Auto-Cut", "Remove silences (FFmpeg silencedetect)"),
    (
        "auto_edit",
        "AI Auto Edit",
        "Gemini: plan + trim one clip to highlights",
    ),
    (
        "smart_cut_v2",
        "Smart Cut v2",
        "Gemini: filler, false starts + silences on clip",
    ),
    (
        "highlight_reel",
        "AI Highlight Reel",
        "Gemini-scored best bits to a new file (no timeline change)",
    ),
    (
        "music_suggest",
        "AI Music Suggest",
        "Transcript → moods → import from local library at playhead",
    ),
    ("subtitles", "Generate Subtitles", "Gemini 2.5 Flash timestamped captions"),
    ("broll", "AI B-Roll Suggester", "Gemini-picked shots for your script"),
]


class AISidebar(PanelFrame):
    action_requested = Signal(str, str)
    whisper_download_requested = Signal()
    maya_chat_toggle = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="AI Control Center",
            subtitle="Pick a clip on the timeline, then click an automation.",
            parent=parent,
        )
        self.body.setSpacing(10)

        local = QLabel("MAYA & WHISPER")
        local.setObjectName("GhostHeading")
        self.body.addWidget(local)

        btn_w = QPushButton(
            "Download Whisper model\n   Local speech-to-text (cached offline)"
        )
        btn_w.setObjectName("AIActionButton")
        btn_w.setCursor(Qt.PointingHandCursor)
        btn_w.setMinimumHeight(52)
        btn_w.clicked.connect(self.whisper_download_requested.emit)
        self.body.addWidget(btn_w)

        btn_maya = QPushButton(
            "Chat with Maya\n   Transcript (Whisper) + Gemini Q&A"
        )
        btn_maya.setObjectName("AIActionButton")
        btn_maya.setCursor(Qt.PointingHandCursor)
        btn_maya.setMinimumHeight(52)
        btn_maya.clicked.connect(self.maya_chat_toggle.emit)
        self._btn_maya = btn_maya
        self.body.addWidget(btn_maya)

        heading = QLabel("AUTOMATIONS")
        heading.setObjectName("GhostHeading")
        self.body.addWidget(heading)

        self._buttons: dict[str, QPushButton] = {}
        self._original_labels: dict[str, str] = {}
        for action_id, title, subtitle in ACTIONS:
            btn = self._build_action_button(action_id, title, subtitle)
            self._buttons[action_id] = btn
            self._original_labels[action_id] = f"{title}\n   {subtitle}"
            self.body.addWidget(btn)

        self.body.addStretch(1)

        status = gemini_status()
        state = "connected" if status.configured else "offline"
        self._status_label = QLabel(f"Gemini: {state}")
        self._status_label.setAlignment(Qt.AlignCenter)
        color = "#5EE6D0" if status.configured else "#FF5E7A"
        self._status_label.setStyleSheet(f"color: {color}; font-size: 11px;")
        self._status_label.setToolTip(status.reason)
        self.body.addWidget(self._status_label)

    def _build_action_button(
        self, action_id: str, title: str, subtitle: str
    ) -> QPushButton:
        btn = QPushButton(f"{title}\n   {subtitle}")
        btn.setObjectName("AIActionButton")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(58)
        btn.clicked.connect(lambda: self.action_requested.emit(action_id, title))
        return btn

    def set_busy(self, action_id: str, busy: bool) -> None:
        btn = self._buttons.get(action_id)
        if btn is None:
            return
        if busy:
            btn.setEnabled(False)
            btn.setText(f"{action_id.replace('_', ' ').title()}\n   Working...")
        else:
            btn.setEnabled(True)
            btn.setText(self._original_labels.get(action_id, btn.text()))

    def refresh_gemini_status(self) -> None:
        status = gemini_status()
        state = "connected" if status.configured else "offline"
        color = "#5EE6D0" if status.configured else "#FF5E7A"
        self._status_label.setText(f"Gemini: {state}")
        self._status_label.setStyleSheet(f"color: {color}; font-size: 11px;")
        self._status_label.setToolTip(status.reason)
