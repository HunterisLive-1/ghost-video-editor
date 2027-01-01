"""Preview engine backed by libVLC.

Wraps ``python-vlc`` behind a small Qt-friendly facade. If libvlc isn't
available (not installed, or arch mismatch between Python and VLC), the
class still constructs safely and exposes ``is_available == False`` so the
UI can show a fallback card. Nothing in the rest of the project imports
``vlc`` directly.
"""

from __future__ import annotations

import platform
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal

from utils.logger import log


_VLC_IMPORT_ERROR: str | None = None
_vlc: Any = None
try:
    import vlc as _vlc_module  # type: ignore
    _vlc = _vlc_module
except Exception as exc:  # pragma: no cover - env-dependent
    _VLC_IMPORT_ERROR = str(exc)
    log.warning("python-vlc import failed: {}", exc)


def vlc_import_error() -> str | None:
    """Return the error string if the SDK could not be imported."""
    return _VLC_IMPORT_ERROR


class VlcPreviewEngine(QObject):
    """Thin QObject wrapper over a ``vlc.MediaPlayer``.

    Emits ``position_changed(ms)`` at ~30 Hz while playing so the timeline
    playhead can stay locked to playback. The engine owns a ``vlc.Instance``
    and a ``MediaPlayer``; host the video surface via ``attach_to_hwnd``
    once the target widget has a native window id.
    """

    position_changed = Signal(int)
    duration_changed = Signal(int)
    state_changed = Signal(str)
    error_occurred = Signal(str)

    POLL_INTERVAL_MS = 33

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._instance: Any = None
        self._player: Any = None
        self._init_error: str | None = _VLC_IMPORT_ERROR
        self._last_state: str = "stopped"
        self._current_source: Path | None = None

        if _vlc is not None:
            try:
                self._instance = _vlc.Instance("--quiet", "--no-xlib")
                self._player = self._instance.media_player_new()
            except Exception as exc:  # pragma: no cover - env-dependent
                self._init_error = str(exc)
                log.error("Failed to initialize libvlc: {}", exc)
                self._instance = None
                self._player = None

        self._timer = QTimer(self)
        self._timer.setInterval(self.POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._on_tick)

    @property
    def is_available(self) -> bool:
        return self._player is not None

    @property
    def init_error(self) -> str | None:
        return self._init_error

    def attach_to_hwnd(self, win_id: int) -> None:
        """Bind the VLC video output to a native window handle."""
        if not self.is_available:
            return
        try:
            sysname = platform.system()
            if sysname == "Windows":
                self._player.set_hwnd(int(win_id))
            elif sysname == "Darwin":
                self._player.set_nsobject(int(win_id))
            else:
                self._player.set_xwindow(int(win_id))
            log.debug("VLC surface bound to winId={}", int(win_id))
        except Exception as exc:
            log.exception("Failed to bind VLC surface: {}", exc)
            self.error_occurred.emit(f"Could not bind video surface: {exc}")

    def load(self, path: Path | str, autoplay: bool = False) -> None:
        if not self.is_available:
            return
        try:
            p = Path(path)
            media = self._instance.media_new(str(p))
            self._player.set_media(media)
            self._current_source = p
            log.info("Preview loaded: {}", p.name)
            if autoplay:
                self.play()
            else:
                self._player.play()
                QTimer.singleShot(80, self._pause_after_frame)
        except Exception as exc:
            log.exception("VLC load failed: {}", exc)
            self.error_occurred.emit(str(exc))

    def _pause_after_frame(self) -> None:
        if self.is_available and self._player.is_playing():
            self._player.pause()
            self._emit_state()

    def play(self) -> None:
        if not self.is_available:
            return
        self._player.play()
        self._timer.start()
        self._emit_state()

    def pause(self) -> None:
        if not self.is_available:
            return
        if self._player.is_playing():
            self._player.pause()
        self._emit_state()

    def toggle_play_pause(self) -> None:
        if not self.is_available:
            return
        if self._player.is_playing():
            self.pause()
        else:
            self.play()

    def stop(self) -> None:
        if not self.is_available:
            return
        self._player.stop()
        self._timer.stop()
        self._emit_state()

    def seek(self, ms: int) -> None:
        if not self.is_available:
            return
        ms = max(0, int(ms))
        try:
            self._player.set_time(ms)
            self.position_changed.emit(ms)
        except Exception as exc:  # pragma: no cover
            log.warning("Seek to {}ms failed: {}", ms, exc)

    def get_position_ms(self) -> int:
        if not self.is_available:
            return 0
        try:
            t = self._player.get_time()
            return max(0, int(t))
        except Exception:
            return 0

    def set_playback_volume_percent(self, percent: int) -> None:
        """Set output level for preview (0–200, where ~100 = unity / 1.0 linear).

        Matches mixer ``TrackSettings.volume`` 0.0–2.0 as ``int(vol * 100)``.
        On Windows, libVLC often accepts 0–200; values above 100 = boost. Mute = 0.
        """
        if not self.is_available:
            return
        p = int(max(0, min(200, percent)))
        try:
            self._player.audio_set_volume(p)
        except Exception as exc:  # pragma: no cover
            log.debug("VLC volume set failed: {}", exc)

    def _on_tick(self) -> None:
        if not self.is_available:
            self._timer.stop()
            return
        self.position_changed.emit(self.get_position_ms())
        self._emit_state()
        if not self._player.is_playing() and self._last_state != "paused":
            self._timer.stop()

    def _emit_state(self) -> None:
        if not self.is_available:
            return
        try:
            state = self._player.get_state()
        except Exception:
            return
        name = str(state).rsplit(".", 1)[-1].lower()
        mapping = {
            "playing": "playing",
            "paused": "paused",
            "ended": "stopped",
            "stopped": "stopped",
            "nothingspecial": "stopped",
            "opening": "playing",
            "buffering": "playing",
            "error": "stopped",
        }
        mapped = mapping.get(name, "stopped")
        if mapped != self._last_state:
            self._last_state = mapped
            self.state_changed.emit(mapped)

    def shutdown(self) -> None:
        self._timer.stop()
        if self._player is not None:
            try:
                self._player.stop()
                self._player.release()
            except Exception:
                pass
            self._player = None
        if self._instance is not None:
            try:
                self._instance.release()
            except Exception:
                pass
            self._instance = None
