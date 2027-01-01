"""Phase 11.4 — extract audio, transcribe, Gemini moods, filter local music catalog."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import suggest_music_moods_from_text, transcribe_audio
from engine.audio_extract import AudioSegmentRequest, extract_audio_segment
from engine.music_library import MusicTrackEntry, list_tracks_for_moods
from engine.subtitles import Segment
from engine.worker import BaseWorker
from utils.logger import log


@dataclass(frozen=True)
class MusicSuggestRequest:
    clip_id: str
    source_path: Path
    source_in_ms: int
    source_out_ms: int


@dataclass(frozen=True)
class MusicSuggestResult:
    clip_id: str
    transcript: str
    moods: tuple[str, ...]
    tracks: tuple[MusicTrackEntry, ...]


def _segments_to_text(segments: list[Segment]) -> str:
    parts = [s.text.strip() for s in segments if s.text and s.text.strip()]
    return " ".join(parts)


class MusicSuggestWorker(BaseWorker):
    def __init__(self, request: MusicSuggestRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request

    def do_work(self) -> MusicSuggestResult:
        req = self._req
        p = req.source_path
        if not p.is_file():
            raise FileNotFoundError(str(p))
        oi, oo = int(req.source_in_ms), int(req.source_out_ms)
        if oo - oi < 500:
            raise ValueError("Clip is too short for music suggest (need at least ~0.5s).")
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled.")

        self.emit_progress(6)
        self.emit_log("Extracting audio for transcription…")
        with tempfile.TemporaryDirectory(prefix="gh_music_") as td:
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
            self.emit_progress(40)
            self.emit_log("Transcribing (Gemini)…")
            segments = transcribe_audio(tmp_wav)
            text = _segments_to_text(segments)
            if self.is_cancel_requested:
                raise RuntimeError("Cancelled.")
            self.emit_progress(65)
            self.emit_log("Suggesting music moods…")
            moods = suggest_music_moods_from_text(text)
            mset = set(moods)
            tracks = list_tracks_for_moods(mset)
            if not tracks and mset:
                log.info("No catalog hits for {}; widening with ambient", mset)
                tracks = list_tracks_for_moods({"ambient"})

            self.emit_progress(100)
            return MusicSuggestResult(
                clip_id=req.clip_id,
                transcript=text or "(no speech detected)",
                moods=tuple(moods),
                tracks=tracks,
            )
