"""Phase 11.2 — score transcript segments, pick a ~target length montage, export one file."""

from __future__ import annotations

import platform
import re
import subprocess
import tempfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import score_segments_for_highlight, transcribe_audio
from engine.audio_extract import AudioSegmentRequest, extract_audio_segment
from engine.export_presets import ExportPreset
from engine.highlight_reel_ffmpeg import build_highlight_reel_cmd
from engine.subtitles import Segment
from engine.worker import BaseWorker
from utils.logger import log

_PROGRESS_RE = re.compile(r"^([A-Za-z_]+)=(.+)$")


def _no_window_flags() -> int:
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


@dataclass(frozen=True)
class HighlightReelRequest:
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    output_path: Path
    target_duration_ms: int
    style: str
    preset: ExportPreset


def _greedy_ranges(
    segments: list[Segment], scores: list[tuple[int, float]], target_ms: int
) -> list[tuple[int, int]]:
    n = len(segments)
    if n == 0 or target_ms <= 0:
        return []
    budget = int(target_ms * 1.1)
    chosen: set[int] = set()
    use = 0
    for idx, sc in sorted(scores, key=lambda t: -t[1]):
        if idx < 0 or idx >= n or idx in chosen:
            continue
        a, b = segments[idx].start_ms, segments[idx].end_ms
        if b - a < 100:
            continue
        w = b - a
        if use + w > budget and chosen:
            continue
        chosen.add(idx)
        use += w
        if use >= target_ms:
            break
    if not chosen:
        for idx in range(n):
            a, b = segments[idx].start_ms, segments[idx].end_ms
            w = b - a
            if w < 100:
                continue
            if use + w > budget and idx > 0:
                break
            chosen.add(idx)
            use += w
            if use >= min(target_ms, budget):
                break
    out: list[tuple[int, int]] = []
    for idx in sorted(chosen):
        a, b = segments[idx].start_ms, segments[idx].end_ms
        out.append((a, b))
    return _merge_overlaps(out)


def _merge_overlaps(rng: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not rng:
        return []
    s = sorted(rng, key=lambda t: t[0])
    cur = [s[0]]
    for a, b in s[1:]:
        la, lb = cur[-1]
        if a <= lb + 50:
            cur[-1] = (la, max(lb, b))
        else:
            cur.append((a, b))
    return cur


class HighlightReelWorker(BaseWorker):
    def __init__(self, request: HighlightReelRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request
        self._process: subprocess.Popen | None = None

    def request_cancel(self) -> None:
        super().request_cancel()
        if self._process is not None and self._process.poll() is None:
            try:
                self._process.terminate()
            except OSError:
                pass

    def do_work(self) -> Path:
        req = self._req
        p = req.source_path
        if not p.exists():
            raise FileNotFoundError(str(p))
        oi, oo = int(req.source_in_ms), int(req.source_out_ms)
        span = max(0, oo - oi)
        if span < 1500:
            raise ValueError("Clip is too short for a highlight (need at least ~1.5s).")

        self.emit_progress(4)
        self.emit_log("Extracting audio…")
        with tempfile.TemporaryDirectory(prefix="gh_hl_") as td:
            wpath = Path(td) / "a.wav"
            extract_audio_segment(
                AudioSegmentRequest(
                    source_path=p,
                    output_path=wpath,
                    start_ms=oi,
                    end_ms=oo,
                )
            )
            if self.is_cancel_requested:
                raise RuntimeError("Cancelled.")
            self.emit_progress(18)
            self.emit_log("Transcribing (Gemini)…")
            segments = list(transcribe_audio(wpath))
        if not segments:
            raise ValueError("Transcription is empty — nothing to score.")
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled.")

        self.emit_progress(32)
        self.emit_log("Scoring segments (Gemini)…")
        scores = score_segments_for_highlight(segments, req.style)
        ranges = _greedy_ranges(segments, scores, int(req.target_duration_ms))
        if not ranges:
            raise ValueError("Could not pick any highlight range.")
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled.")

        self.emit_log(
            f"Exporting {len(ranges)} segment(s) (~{sum(b - a for a, b in ranges) / 1000:.1f}s)…"
        )
        self.emit_progress(45)
        req.output_path.parent.mkdir(parents=True, exist_ok=True)
        cmd, duration_ms = build_highlight_reel_cmd(
            p, oi, oo, ranges, req.output_path, req.preset
        )
        log.info("Highlight reel ffmpeg: {}", " ".join(cmd))
        self._process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_no_window_flags(),
        )
        tail: deque[str] = deque(maxlen=50)
        assert self._process.stderr is not None
        for raw in self._process.stderr:
            line = raw.rstrip("\r\n")
            if not line:
                continue
            m = _PROGRESS_RE.match(line)
            if m:
                k, v = m.group(1), m.group(2).strip()
                if k == "out_time_ms":
                    try:
                        otm = int(v)
                        pct = 45 + int(54 * (otm / 1000) / (duration_ms / 1000))
                        self.emit_progress(min(99, pct))
                    except ValueError:
                        pass
                elif k == "progress" and v == "end":
                    self.emit_progress(100)
            else:
                tail.append(line)
            if self.is_cancel_requested:
                try:
                    self._process.terminate()
                except OSError:
                    pass
                raise RuntimeError("Export cancelled")
        if self._process.returncode != 0:
            snippet = "\n".join(list(tail)[-8:]) or "ffmpeg error"
            raise RuntimeError(
                f"FFmpeg failed ({self._process.returncode})\n{snippet}"
            )
        if not req.output_path.exists() or req.output_path.stat().st_size < 1:
            raise RuntimeError("Output was not written.")
        self.emit_progress(100)
        return req.output_path
