"""Phase 11.1 — one-clip auto edit: extract audio → Gemini transcript → Gemini keep plan → trim.

Multi-clip timelines are a future extension; the worker trims one clip in place
using the bounding hull of model ``keep_ranges`` in source time.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import plan_auto_edit, transcribe_audio
from engine.audio_extract import AudioSegmentRequest, extract_audio_segment
from engine.subtitles import Segment
from engine.worker import BaseWorker
from utils.logger import log


@dataclass(frozen=True)
class AutoEditRequest:
    clip_id: str
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    timeline_start_ms: int
    style: str  # e.g. vlog, documentary, fast


@dataclass(frozen=True)
class AutoEditResult:
    clip_id: str
    old_in_ms: int
    old_out_ms: int
    old_timeline_start_ms: int
    new_in_ms: int
    new_out_ms: int
    new_timeline_start_ms: int
    summary: str


def _hull_from_ranges(
    ranges: list[tuple[int, int]], span_ms: int
) -> tuple[int, int] | None:
    if not ranges or span_ms <= 0:
        return None
    lo = min(s for s, _ in ranges)
    hi = max(e for _, e in ranges)
    lo = max(0, int(lo))
    hi = min(span_ms, int(hi))
    if hi - lo < 200:
        return None
    return (lo, hi)


def _hull_from_segments(segs: list[Segment]) -> tuple[int, int] | None:
    if not segs:
        return None
    lo = min(s.start_ms for s in segs)
    hi = max(s.end_ms for s in segs)
    if hi - lo < 200:
        return None
    return (lo, hi)


class AutoEditWorker(BaseWorker):
    def __init__(self, request: AutoEditRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request

    def do_work(self) -> AutoEditResult:
        req = self._req
        p = req.source_path
        if not p.exists():
            raise FileNotFoundError(str(p))
        oi, oo = int(req.source_in_ms), int(req.source_out_ms)
        otl = int(req.timeline_start_ms)
        span = max(0, oo - oi)
        if span < 500:
            raise ValueError("Clip is too short for Auto Edit (need at least ~0.5s).")
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled.")

        self.emit_progress(8)
        self.emit_log("Extracting audio for transcription…")
        with tempfile.TemporaryDirectory(prefix="gh_auto_") as td:
            tmp_wav = Path(td) / "chunk.wav"
            extract_audio_segment(
                AudioSegmentRequest(
                    source_path=p,
                    output_path=tmp_wav,
                    start_ms=oi,
                    end_ms=oo,
                )
            )
            if self.is_cancel_requested:
                raise RuntimeError("Cancelled.")
            self.emit_progress(30)
            self.emit_log("Transcribing (Gemini)…")
            segments = transcribe_audio(tmp_wav)
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled.")
        if not segments:
            raise ValueError("Transcription returned no speech — check audio levels.")

        self.emit_progress(55)
        self.emit_log("Planning edit (Gemini)…")
        keep = plan_auto_edit(segments, span, req.style)
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled.")

        ranges = [(k.start_ms, k.end_ms) for k in keep] if keep else []
        hull = _hull_from_ranges(ranges, span) if ranges else _hull_from_segments(
            list(segments)
        )
        if hull is None:
            raise ValueError("Could not derive a keep range from the model.")

        a_rel, b_rel = hull[0], hull[1]
        new_in = oi + a_rel
        new_out = oi + b_rel
        new_in = max(oi, min(new_in, oo - 2))
        new_out = max(new_in + 1, min(new_out, oo))
        new_tl = otl + (new_in - oi)
        if new_in == oi and new_out == oo:
            return AutoEditResult(
                clip_id=req.clip_id,
                old_in_ms=oi,
                old_out_ms=oo,
                old_timeline_start_ms=otl,
                new_in_ms=oi,
                new_out_ms=oo,
                new_timeline_start_ms=otl,
                summary="Model suggested the full current range — no trim applied.",
            )
        self.emit_progress(100)
        return AutoEditResult(
            clip_id=req.clip_id,
            old_in_ms=oi,
            old_out_ms=oo,
            old_timeline_start_ms=otl,
            new_in_ms=new_in,
            new_out_ms=new_out,
            new_timeline_start_ms=new_tl,
            summary=(
                f"Auto Edit ({req.style}): trimmed to "
                f"{(new_out - new_in) / 1000:.1f}s."
            ),
        )
