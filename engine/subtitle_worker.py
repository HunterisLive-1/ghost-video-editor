"""AI subtitle generation worker.

Pipeline:

1. Extract a 16 kHz mono WAV from the source clip (FFmpeg).
2. Upload the WAV to Gemini via the Files API.
3. Ask Gemini 2.5 Flash for timestamped caption segments.
4. Clean up short segments and emit a final ``list[Segment]``.

Runs entirely inside ``BaseWorker.do_work`` so the GUI stays responsive.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import transcribe_audio
from engine.audio_extract import AudioExtractRequest, extract_audio
from engine.subtitles import Segment, merge_short_segments
from engine.worker import BaseWorker
from utils.logger import log


@dataclass(frozen=True)
class SubtitleRequest:
    source_path: Path
    source_in_ms: int = 0
    source_out_ms: int | None = None
    clip_id: str | None = None


@dataclass(frozen=True)
class SubtitleResult:
    request: SubtitleRequest
    segments: list[Segment]


class SubtitleWorker(BaseWorker):
    """Produce a ``SubtitleResult`` for a source clip."""

    def __init__(self, request: SubtitleRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request

    def do_work(self) -> SubtitleResult:
        req = self._request
        if not req.source_path.exists():
            raise FileNotFoundError(f"Source file not found: {req.source_path}")

        tmp_dir = Path(tempfile.mkdtemp(prefix="ghost_subs_"))
        wav_path = tmp_dir / f"{req.source_path.stem}.wav"

        try:
            self.emit_log(f"Extracting audio from {req.source_path.name}")
            self.emit_progress(5)
            extract_audio(
                AudioExtractRequest(source_path=req.source_path, output_path=wav_path)
            )
            self.emit_progress(35)

            if self.is_cancel_requested:
                raise RuntimeError("Subtitle generation cancelled")

            self.emit_log("Uploading to Gemini and transcribing...")
            segments = transcribe_audio(wav_path)
            self.emit_progress(90)

            if self.is_cancel_requested:
                raise RuntimeError("Subtitle generation cancelled")

            if not segments:
                raise RuntimeError("Gemini returned no transcript segments")

            if req.source_in_ms:
                offset = req.source_in_ms
                segments = [
                    Segment(
                        start_ms=max(0, s.start_ms - offset),
                        end_ms=max(100, s.end_ms - offset),
                        text=s.text,
                    )
                    for s in segments
                ]
            if req.source_out_ms is not None:
                window = req.source_out_ms - req.source_in_ms
                segments = [s for s in segments if s.start_ms < window]

            cleaned = merge_short_segments(segments)
            self.emit_progress(100)
            log.info("SubtitleWorker produced {} segments", len(cleaned))
            return SubtitleResult(request=req, segments=cleaned)
        finally:
            try:
                if wav_path.exists():
                    wav_path.unlink()
                tmp_dir.rmdir()
            except OSError:
                pass
