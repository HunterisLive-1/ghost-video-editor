"""Phase 14.4 — background Gemini call for YouTube-style ``Chapter`` rows."""

from __future__ import annotations

from dataclasses import dataclass

from ai.gemini_client import Chapter, generate_chapters
from engine.worker import BaseWorker


@dataclass(frozen=True)
class ChaptersRequest:
    transcript: str


class ChaptersWorker(BaseWorker):
    def __init__(self, request: ChaptersRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request

    def do_work(self) -> tuple[Chapter, ...]:
        self.emit_log("Generating chapter timestamps…")
        self.emit_progress(0)
        out = generate_chapters(self._req.transcript)
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled")
        self.emit_progress(100)
        return out
