"""Top-right Video Preview panel.

Hosts a native-window ``QFrame`` that VLC renders into, plus a transport
bar (Play / Pause / Stop / Seek / timecode). If libvlc is unavailable the
stage is replaced with a friendly fallback card. All playback logic lives
in :mod:`engine.preview_engine`; this widget only wires UI to the engine.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from engine.preview_engine import VlcPreviewEngine, vlc_import_error

from ._common import PanelFrame


def _format_timecode(ms: int) -> str:
    ms = max(0, int(ms))
    total_s, frac_ms = divmod(ms, 1000)
    m, s = divmod(total_s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{frac_ms // 10:02d}"


class VideoSurface(QFrame):
    """Native-window surface that VLC draws into."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_NativeWindow, True)
        self.setAttribute(Qt.WA_DontCreateNativeAncestors, True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setAutoFillBackground(True)
        self.setStyleSheet(
            "background-color: #000000; border: 1px solid #262631; border-radius: 6px;"
        )
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(320, 180)


class PreviewPanel(PanelFrame):
    seek_requested = Signal(int)
    play_toggled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Preview",
            subtitle="VLC-powered playback. Drop media on the timeline to start.",
            parent=parent,
        )
        self.body.setContentsMargins(12, 12, 12, 12)
        self.body.setSpacing(10)

        self._engine: VlcPreviewEngine | None = None
        self._duration_ms: int = 0
        self._scrubbing: bool = False

        self._stage_stack = QStackedWidget(self)
        self._surface = VideoSurface(self._stage_stack)
        self._fallback = self._build_fallback()

        self._stage_stack.addWidget(self._surface)
        self._stage_stack.addWidget(self._fallback)

        self.body.addWidget(self._stage_stack, stretch=1)
        self.body.addLayout(self._build_transport())

        self._update_timecode()

    def _build_fallback(self) -> QWidget:
        card = QFrame()
        card.setStyleSheet(
            "background-color: #000000; border: 1px solid #262631; border-radius: 6px;"
        )
        layout = QVBoxLayout(card)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(8)

        title = QLabel("VLC 64-bit required")
        title.setObjectName("GhostHeading")
        title.setAlignment(Qt.AlignCenter)

        err = vlc_import_error() or "libvlc is not available"
        body = QLabel(
            "Install VLC media player (64-bit) from videolan.org\n"
            "so the Preview panel can play media.\n\n"
            f"Details: {err}"
        )
        body.setAlignment(Qt.AlignCenter)
        body.setStyleSheet("color: #8A8A96;")
        body.setWordWrap(True)

        layout.addWidget(title)
        layout.addWidget(body)
        return card

    def _build_transport(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)

        self._btn_play = QPushButton("Play")
        self._btn_pause = QPushButton("Pause")
        self._btn_stop = QPushButton("Stop")
        for btn in (self._btn_play, self._btn_pause, self._btn_stop):
            btn.setEnabled(False)
            btn.setFixedWidth(72)

        self._btn_play.clicked.connect(self._on_play_clicked)
        self._btn_pause.clicked.connect(self._on_pause_clicked)
        self._btn_stop.clicked.connect(self._on_stop_clicked)

        self._seek = QSlider(Qt.Horizontal)
        self._seek.setEnabled(False)
        self._seek.setRange(0, 0)
        self._seek.sliderPressed.connect(self._on_scrub_start)
        self._seek.sliderReleased.connect(self._on_scrub_end)
        self._seek.sliderMoved.connect(self._on_scrub_moved)

        self._timecode = QLabel()
        tc_font = QFont()
        tc_font.setStyleHint(QFont.Monospace)
        tc_font.setFamily("Consolas")
        self._timecode.setFont(tc_font)
        self._timecode.setStyleSheet("color: #8A8A96;")

        row.addWidget(self._btn_play)
        row.addWidget(self._btn_pause)
        row.addWidget(self._btn_stop)
        row.addWidget(self._seek, stretch=1)
        row.addWidget(self._timecode)
        return row

    def surface_winid(self) -> int:
        return int(self._surface.winId())

    def bind_engine(self, engine: VlcPreviewEngine) -> None:
        """Attach the preview engine. Called after the widget is shown."""
        self._engine = engine
        if engine.is_available:
            self._stage_stack.setCurrentWidget(self._surface)
            engine.attach_to_hwnd(self.surface_winid())
            engine.position_changed.connect(self._on_engine_position)
            engine.duration_changed.connect(self._on_engine_duration)
            engine.state_changed.connect(self._on_engine_state)
            for btn in (self._btn_play, self._btn_pause, self._btn_stop):
                btn.setEnabled(True)
            self._seek.setEnabled(True)
        else:
            self._stage_stack.setCurrentWidget(self._fallback)

    def load_source(self, path: Path | str, duration_ms: int, autoplay: bool = True) -> None:
        if self._engine is None or not self._engine.is_available:
            return
        self._duration_ms = max(0, int(duration_ms))
        self._seek.setRange(0, self._duration_ms)
        self._engine.load(path, autoplay=autoplay)
        self._update_timecode(0)

    def set_position(self, ms: int) -> None:
        if self._engine is None or not self._engine.is_available:
            return
        if self._scrubbing:
            return
        self._engine.seek(ms)

    def _on_play_clicked(self) -> None:
        if self._engine and self._engine.is_available:
            self._engine.play()
            self.play_toggled.emit()

    def _on_pause_clicked(self) -> None:
        if self._engine and self._engine.is_available:
            self._engine.pause()
            self.play_toggled.emit()

    def _on_stop_clicked(self) -> None:
        if self._engine and self._engine.is_available:
            self._engine.stop()

    def _on_scrub_start(self) -> None:
        self._scrubbing = True

    def _on_scrub_end(self) -> None:
        self._scrubbing = False
        self.seek_requested.emit(self._seek.value())

    def _on_scrub_moved(self, value: int) -> None:
        self._update_timecode(value)
        self.seek_requested.emit(value)

    def _on_engine_position(self, ms: int) -> None:
        if not self._scrubbing:
            self._seek.blockSignals(True)
            self._seek.setValue(ms)
            self._seek.blockSignals(False)
        self._update_timecode(ms)

    def _on_engine_duration(self, ms: int) -> None:
        self._duration_ms = max(0, int(ms))
        self._seek.setRange(0, self._duration_ms)
        self._update_timecode()

    def _on_engine_state(self, state: str) -> None:
        self._btn_play.setEnabled(state != "playing" and self._engine is not None)
        self._btn_pause.setEnabled(state == "playing")

    def _update_timecode(self, pos_ms: int | None = None) -> None:
        pos = self._seek.value() if pos_ms is None else int(pos_ms)
        self._timecode.setText(
            f"{_format_timecode(pos)} / {_format_timecode(self._duration_ms)}"
        )
