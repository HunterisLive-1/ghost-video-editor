"""Local Whisper transcription via ``faster-whisper`` (Rule 3: QThread workers).

The **Download** worker only instantiates ``WhisperModel`` so weights are
cached under the usual Hugging Face cache path. **Transcribe** extracts a
WAV segment then runs the model — keep ``GEMINI_API_KEY`` out of this path.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from engine.audio_extract import AudioSegmentRequest, extract_audio_segment
from engine.subtitles import Segment
from engine.worker import BaseWorker
from utils.logger import log

DEFAULT_WHISPER_MODEL = "base"


@dataclass(frozen=True)
class WhisperTranscribeRequest:
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    model_size: str = DEFAULT_WHISPER_MODEL
    # ISO 639-1 code (e.g. en, hi) or None = let Whisper auto-detect
    language: str | None = None


class WhisperDownloadWorker(BaseWorker):
    """Pre-download / cache a ``faster-whisper`` model."""

    def __init__(self, model_size: str = DEFAULT_WHISPER_MODEL, parent=None) -> None:
        super().__init__(parent)
        self._model_size = model_size

    def do_work(self) -> str:
        self.emit_log("Loading Whisper model (downloads on first run)...")
        self.emit_progress(5)
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "faster-whisper is not installed. Run: pip install faster-whisper"
            ) from exc

        WhisperModel(self._model_size, device="cpu", compute_type="int8")
        self.emit_progress(100)
        log.info("Whisper model ready: {}", self._model_size)
        return self._model_size


def transcribe_whisper_segments(request: WhisperTranscribeRequest) -> list[Segment]:
    """Transcribe a time range to timestamped ``Segment`` rows (0-based times vs clip start)."""
    req = request
    if not req.source_path.exists():
        raise FileNotFoundError(f"Source not found: {req.source_path}")
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "faster-whisper is not installed. Run: pip install faster-whisper"
        ) from exc

    tmp_dir = Path(tempfile.mkdtemp(prefix="ghost_whisper_"))
    wav = tmp_dir / "segment.wav"
    try:
        extract_audio_segment(
            AudioSegmentRequest(
                source_path=req.source_path,
                output_path=wav,
                start_ms=req.source_in_ms,
                end_ms=req.source_out_ms,
            )
        )
        model = WhisperModel(req.model_size, device="cpu", compute_type="int8")
        lang_kw: dict[str, object] = {
            "beam_size": 5,
            "vad_filter": True,
        }
        if req.language:
            lang_kw["language"] = req.language
        raw_iter, _info = model.transcribe(str(wav), **lang_kw)
        out: list[Segment] = []
        for seg in raw_iter:
            t = (seg.text or "").strip()
            if not t:
                continue
            a = max(0, int(round(float(seg.start) * 1000.0)))
            b = max(a + 100, int(round(float(seg.end) * 1000.0)))
            out.append(Segment(start_ms=a, end_ms=b, text=t))
        log.info(
            "Whisper segment transcribe: {} segments from {}", len(out), req.source_path.name
        )
        return out
    finally:
        try:
            if wav.exists():
                wav.unlink()
            tmp_dir.rmdir()
        except OSError:
            pass


class WhisperTranscribeWorker(BaseWorker):
    """Transcribe a time range from a video/audio file to plain text."""

    def __init__(self, request: WhisperTranscribeRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request

    def do_work(self) -> str:
        req = self._request
        self.emit_log("Preparing audio for Whisper...")
        self.emit_progress(5)
        segs = transcribe_whisper_segments(req)
        self.emit_progress(100)
        text = " ".join((s.text or "").strip() for s in segs if (s.text or "").strip())
        log.info("Whisper transcribe done: {} chars from {}", len(text), req.source_path.name)
        return text.strip()


def whisper_available() -> tuple[bool, str]:
    """Lightweight check without loading torch weights."""
    try:
        import faster_whisper  # noqa: F401

        return True, "faster-whisper installed"
    except ImportError:
        return False, "pip install faster-whisper"
