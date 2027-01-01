"""Background beat detection for Phase 10.2 (maps file beats → timeline ms)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from engine.beat_detector import beat_times_ms
from engine.worker import BaseWorker


@dataclass(frozen=True)
class BeatSyncRequest:
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    timeline_start_ms: int


class BeatSyncWorker(BaseWorker):
    """Compute beat times on the timeline from a trimmed source range."""

    def __init__(self, request: BeatSyncRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request

    def do_work(self) -> list[int]:
        req = self._req
        if not req.source_path.exists():
            raise FileNotFoundError(str(req.source_path))
        raw = beat_times_ms(req.source_path)
        lo, hi = req.source_in_ms, req.source_out_ms
        if hi <= lo:
            return []
        out: list[int] = []
        for b in raw:
            if lo <= b < hi:
                out.append(
                    req.timeline_start_ms + (b - lo)
                )
        self.emit_progress(100)
        return sorted(set(out))
