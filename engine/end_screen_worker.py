"""Background render for Phase 12.4 YouTube-style end cards (lavfi + drawtext)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from engine.end_screen_ffmpeg import render_end_screen_mp4
from engine.worker import BaseWorker


@dataclass(frozen=True)
class EndScreenRequest:
    output_path: Path
    layout_id: str
    channel_handle: str
    duration_s: float


class EndScreenWorker(BaseWorker):
    def __init__(self, request: EndScreenRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request

    def do_work(self) -> Path:
        req = self._request
        self.emit_log("Rendering end screen…")
        self.emit_progress(0)
        render_end_screen_mp4(
            req.output_path,
            req.layout_id,
            req.channel_handle,
            req.duration_s,
        )
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled")
        self.emit_progress(100)
        return req.output_path.resolve()
