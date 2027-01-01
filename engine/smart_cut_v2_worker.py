"""Smart Cut v2 — silencedetect + Gemini transcript + ``plan_smart_cut`` (Phase 8.2).

Runs on the active clip's source window: extracts a WAV chunk, finds silences,
transcribes with Gemini, then asks Gemini which ranges to remove (filler,
false starts, dead air). Falls back to silence-only cuts if the model returns
nothing.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import CutSuggestion, plan_smart_cut, transcribe_audio
from engine.audio_extract import AudioSegmentRequest, extract_audio_segment
from engine.silence_detect import SilenceRange, detect_silences
from engine.subtitles import merge_short_segments
from engine.worker import BaseWorker
from utils.logger import log


@dataclass(frozen=True)
class SmartCutV2Request:
    source_path: Path
    clip_id: str
    source_in_ms: int
    source_out_ms: int
    noise_db: float = -30.0
    min_duration_s: float = 0.45
    pad_ms: int = 80


@dataclass(frozen=True)
class SmartCutV2Result:
    request: SmartCutV2Request
    suggestions: list[CutSuggestion]


def _silence_suggestions_from_ranges(
    ranges: list[SilenceRange],
    *,
    pad_ms: int,
    chunk_hi_ms: int,
) -> list[CutSuggestion]:
    pad = max(0, int(pad_ms))
    out: list[CutSuggestion] = []
    for r in ranges:
        start = max(0, r.start_ms + pad)
        end = min(chunk_hi_ms, r.end_ms - pad)
        end = max(end, start + 50)
        if end - start < 150:
            continue
        out.append(
            CutSuggestion(
                start_ms=start,
                end_ms=end,
                reason=f"silence ({(end - start) / 1000:.2f}s)",
                confidence=1.0,
                category="silence",
            )
        )
    return out


def _offset_suggestions(
    cuts: list[CutSuggestion],
    offset_ms: int,
    lo_abs: int,
    hi_abs: int,
) -> list[CutSuggestion]:
    out: list[CutSuggestion] = []
    for c in cuts:
        s = c.start_ms + offset_ms
        e = c.end_ms + offset_ms
        s = max(lo_abs, s)
        e = min(hi_abs, e)
        if e - s < 80:
            continue
        out.append(
            CutSuggestion(
                start_ms=s,
                end_ms=e,
                reason=c.reason,
                confidence=c.confidence,
                category=c.category,
            )
        )
    return out


class SmartCutV2Worker(BaseWorker):
    def __init__(self, request: SmartCutV2Request, parent=None) -> None:
        super().__init__(parent)
        self._request = request

    def do_work(self) -> SmartCutV2Result:
        req = self._request
        if not req.source_path.exists():
            raise FileNotFoundError(f"Source file not found: {req.source_path}")

        lo = max(0, int(req.source_in_ms))
        hi = max(lo + 100, int(req.source_out_ms))
        chunk_ms = hi - lo

        tmp_dir = Path(tempfile.mkdtemp(prefix="ghost_sc2_"))
        wav_path = tmp_dir / f"{req.source_path.stem}_sc2.wav"

        try:
            self.emit_log(f"Extracting audio for Smart Cut v2 ({chunk_ms / 1000:.1f}s)")
            self.emit_progress(5)
            extract_audio_segment(
                AudioSegmentRequest(
                    source_path=req.source_path,
                    output_path=wav_path,
                    start_ms=lo,
                    end_ms=hi,
                )
            )
            if self.is_cancel_requested:
                raise RuntimeError("Smart Cut v2 cancelled")

            self.emit_log("Detecting silences…")
            self.emit_progress(22)
            raw_ranges = detect_silences(
                wav_path,
                noise_db=req.noise_db,
                min_duration_s=req.min_duration_s,
            )
            silence_pairs: list[tuple[int, int]] = []
            pad = max(0, int(req.pad_ms))
            for r in raw_ranges:
                s = max(0, r.start_ms + pad)
                e = min(chunk_ms, r.end_ms - pad)
                e = max(e, s + 50)
                if e - s >= 150:
                    silence_pairs.append((s, e))

            self.emit_log("Transcribing with Gemini…")
            self.emit_progress(40)
            segments = transcribe_audio(wav_path)
            segments = merge_short_segments(segments)

            if self.is_cancel_requested:
                raise RuntimeError("Smart Cut v2 cancelled")

            self.emit_log("Planning cuts with Gemini…")
            self.emit_progress(65)
            gemini_cuts = plan_smart_cut(segments, silence_pairs)
            if not gemini_cuts:
                log.info("SmartCutV2: Gemini returned no cuts; using silence-only")
                gemini_cuts = _silence_suggestions_from_ranges(
                    raw_ranges,
                    pad_ms=req.pad_ms,
                    chunk_hi_ms=chunk_ms,
                )

            self.emit_progress(92)
            absolute = _offset_suggestions(gemini_cuts, lo, lo, hi)
            absolute.sort(key=lambda c: c.start_ms)
            self.emit_progress(100)
            log.info("SmartCutV2Worker: {} suggestion(s) for clip {}", len(absolute), req.clip_id)
            return SmartCutV2Result(request=req, suggestions=absolute)
        finally:
            try:
                if wav_path.exists():
                    wav_path.unlink()
                tmp_dir.rmdir()
            except OSError:
                pass
