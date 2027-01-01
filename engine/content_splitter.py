"""Phase 14.1 — transcribe a long clip, Gemini picks Short-worthy ranges, export 9:16 MP4s."""

from __future__ import annotations

import platform
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import find_short_worthy_segments, transcribe_audio
from engine.audio_extract import AudioSegmentRequest, extract_audio_segment
from engine.subtitles import Segment, merge_short_segments
from engine.whisper_worker import (
    DEFAULT_WHISPER_MODEL,
    WhisperTranscribeRequest,
    transcribe_whisper_segments,
    whisper_available,
)
from engine.worker import BaseWorker
from engine.ffmpeg_runner import get_ffmpeg_path
from utils.logger import log

# Vertical 1080×1920, center crop from landscape (same idea as reframe 9:16)
_VF_916 = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"


def _no_window_flags() -> int:
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def _ms_to_ffmpeg_time(ms: int) -> str:
    ms = max(0, int(ms))
    total_s, frac_ms = divmod(ms, 1000)
    m, s = divmod(total_s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{frac_ms:03d}"


def _safe_stem(s: str, max_len: int = 40) -> str:
    t = re.sub(r"[^\w\s\-_.]", "", s, flags=re.U)
    t = re.sub(r"[-\s_.]+", "-", t).strip("-_") or "short"
    if len(t) > max_len:
        t = t[:max_len].rstrip("-_")
    return t or "short"


@dataclass(frozen=True)
class ContentSplitRequest:
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    output_dir: Path
    """``whisper`` = local ``faster-whisper``; ``gemini`` = ``transcribe_audio``."""
    transcriber: str  # "whisper" | "gemini"
    whisper_model: str = DEFAULT_WHISPER_MODEL
    max_shorts: int = 8

    @property
    def span_ms(self) -> int:
        return max(0, int(self.source_out_ms) - int(self.source_in_ms))


@dataclass(frozen=True)
class ContentSplitResult:
    output_paths: tuple[Path, ...]


class ContentSplitWorker(BaseWorker):
    def __init__(self, request: ContentSplitRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request

    def do_work(self) -> ContentSplitResult:
        req = self._req
        p = req.source_path
        if not p.is_file():
            raise FileNotFoundError(str(p))
        if req.span_ms < 60_000:
            raise ValueError("Clip must be at least 60 seconds for “multiple Shorts” (trim a longer range).")
        mode = (req.transcriber or "whisper").lower()
        if mode not in ("whisper", "gemini"):
            raise ValueError("transcriber must be 'whisper' or 'gemini'")

        self.emit_log("Transcribing audio (this can take a while)…")
        self.emit_progress(4)

        if mode == "whisper":
            ok, wmsg = whisper_available()
            if not ok:
                raise RuntimeError(wmsg)
            wreq = WhisperTranscribeRequest(
                source_path=p,
                source_in_ms=req.source_in_ms,
                source_out_ms=req.source_out_ms,
                model_size=req.whisper_model,
            )
            raw_segs = transcribe_whisper_segments(wreq)
        else:
            with tempfile.TemporaryDirectory(prefix="gh_cs_") as td:
                wpath = Path(td) / "a.wav"
                extract_audio_segment(
                    AudioSegmentRequest(
                        source_path=p,
                        output_path=wpath,
                        start_ms=req.source_in_ms,
                        end_ms=req.source_out_ms,
                    )
                )
                self.emit_progress(12)
                if self.is_cancel_requested:
                    raise RuntimeError("Cancelled")
                raw_segs = list(transcribe_audio(wpath))
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled")
        if not raw_segs:
            raise ValueError("Transcription is empty — check audio or try Gemini.")

        self.emit_log("Merging caption lines…")
        self.emit_progress(20)
        merged = merge_short_segments(raw_segs, min_duration_ms=400, max_gap_ms=350)
        if not merged:
            raise ValueError("No usable merged transcript lines.")

        self.emit_log("Asking Gemini for Short ideas…")
        self.emit_progress(28)
        ideas = find_short_worthy_segments(
            merged,
            max_shorts=max(1, min(int(req.max_shorts), 10)),
        )
        if not ideas:
            raise ValueError("No Short segments were suggested — try a longer or more varied clip.")
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled")

        req.output_dir.mkdir(parents=True, exist_ok=True)
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg.is_file():
            raise RuntimeError(f"FFmpeg not found: {ffmpeg}")

        abs_in = int(req.source_in_ms)
        n_out = len(ideas)
        paths: list[Path] = []
        for k, sw in enumerate(ideas):
            t0 = abs_in + int(sw.start_ms)
            t1 = abs_in + int(sw.end_ms)
            if t1 <= t0:
                continue
            dur = t1 - t0
            stem = f"short_{k + 1:02d}-{_safe_stem(sw.hook_title)}"
            outp = (req.output_dir / f"{stem}.mp4").resolve()
            if outp in paths:
                outp = req.output_dir / f"{stem}-{k}.mp4"
            cmd = [
                str(ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                _ms_to_ffmpeg_time(t0),
                "-i",
                str(p),
                "-t",
                _ms_to_ffmpeg_time(dur),
                "-vf",
                _VF_916,
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "22",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-movflags",
                "+faststart",
                str(outp),
            ]
            self.emit_log(f"Encoding {k + 1}/{n_out}: {outp.name}…")
            if self.is_cancel_requested:
                raise RuntimeError("Cancelled")
            r = subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=_no_window_flags(),
            )
            if r.returncode != 0:
                err = (r.stderr or "").strip() or f"exit {r.returncode}"
                raise RuntimeError(f"FFmpeg failed on {outp.name}: {err[:800]}")
            if outp.is_file() and outp.stat().st_size > 100:
                paths.append(outp)
                log.info("Content split wrote {}", outp)
            frac = 30 + int(70 * (k + 1) / max(1, n_out))
            self.emit_progress(min(100, frac))

        if not paths:
            raise ValueError("No output files were written.")
        self.emit_progress(100)
        return ContentSplitResult(output_paths=tuple(paths))
