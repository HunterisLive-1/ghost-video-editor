"""B-Roll suggestion worker.

Re-uses the transcription pipeline so B-roll suggestions are always
anchored to what was actually said. If the UI already has a transcript
for the clip it can pass it in via ``segments`` to skip the (expensive)
transcription step.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from ai.gemini_client import BrollIdea, suggest_broll, transcribe_audio
from engine.audio_extract import AudioExtractRequest, extract_audio
from engine.subtitles import Segment, merge_short_segments
from engine.worker import BaseWorker
from utils.logger import log


@dataclass(frozen=True)
class BrollRequest:
    source_path: Path
    clip_id: str
    segments: list[Segment] | None = None


@dataclass(frozen=True)
class BrollResult:
    request: BrollRequest
    segments: list[Segment]
    ideas: list[BrollIdea]


class BrollWorker(BaseWorker):
    def __init__(self, request: BrollRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request

    def _ensure_segments(self) -> list[Segment]:
        req = self._request
        if req.segments:
            return list(req.segments)

        tmp_dir = Path(tempfile.mkdtemp(prefix="ghost_broll_"))
        wav_path = tmp_dir / f"{req.source_path.stem}.wav"
        try:
            self.emit_log(f"Extracting audio from {req.source_path.name}")
            self.emit_progress(10)
            extract_audio(
                AudioExtractRequest(source_path=req.source_path, output_path=wav_path)
            )
            self.emit_progress(40)

            if self.is_cancel_requested:
                raise RuntimeError("B-roll cancelled")

            self.emit_log("Transcribing audio with Gemini...")
            segments = transcribe_audio(wav_path)
            self.emit_progress(70)
            return merge_short_segments(segments)
        finally:
            try:
                if wav_path.exists():
                    wav_path.unlink()
                tmp_dir.rmdir()
            except OSError:
                pass

    def do_work(self) -> BrollResult:
        req = self._request
        if not req.source_path.exists():
            raise FileNotFoundError(f"Source not found: {req.source_path}")

        segments = self._ensure_segments()
        if not segments:
            raise RuntimeError("No transcript available to base B-roll on")

        if self.is_cancel_requested:
            raise RuntimeError("B-roll cancelled")

        self.emit_log("Asking Gemini for B-roll ideas...")
        self.emit_progress(80)
        ideas = suggest_broll(segments)
        self.emit_progress(100)
        log.info("BrollWorker: {} ideas generated", len(ideas))
        return BrollResult(request=req, segments=segments, ideas=ideas)
