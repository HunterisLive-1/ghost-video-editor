"""Phase 12.2 — background layout of beat-synced words (librosa may run in thread)."""

from __future__ import annotations

from dataclasses import dataclass

from engine.kinetic_text import KineticLayout, compute_kinetic_layout
from engine.project import Clip
from engine.worker import BaseWorker


@dataclass(frozen=True)
class KineticTextRequest:
    text: str
    text_start_ms: int
    text_duration_ms: int
    audio_clip: Clip | None
    use_timeline_beat_markers: bool
    project_beat_markers_ms: tuple[int, ...]


@dataclass(frozen=True)
class KineticTextResult:
    layout: KineticLayout
    display_text: str


class KineticTextWorker(BaseWorker):
    def __init__(self, request: KineticTextRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request

    def do_work(self) -> KineticTextResult:
        self.emit_progress(5)
        self.emit_log("Mapping words to beats…")
        lay = compute_kinetic_layout(
            self._req.text,
            self._req.text_start_ms,
            self._req.text_duration_ms,
            audio_clip=self._req.audio_clip,
            use_timeline_beat_markers=self._req.use_timeline_beat_markers,
            project_beat_markers_ms=list(self._req.project_beat_markers_ms),
        )
        self.emit_progress(100)
        disp = " ".join(w for w, _, _ in lay.words) or (self._req.text.strip() or "Title")
        return KineticTextResult(layout=lay, display_text=disp)
