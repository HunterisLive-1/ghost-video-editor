"""Extract audio from any media file for AI transcription / analysis.

The Gemini Files API accepts many audio formats but a 16 kHz mono WAV is
universal and the smallest payload that still keeps speech intelligible.
This module is a synchronous helper; callers run it from inside a
``BaseWorker`` on its own QThread so the GUI never blocks.
"""

from __future__ import annotations

import platform
import subprocess
from dataclasses import dataclass
from pathlib import Path

from engine.ffmpeg_runner import get_ffmpeg_path
from utils.logger import log


def _no_window_flags() -> int:
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


@dataclass(frozen=True)
class AudioExtractRequest:
    source_path: Path
    output_path: Path
    sample_rate: int = 16000
    channels: int = 1


def _ms_to_ffmpeg_time(ms: int) -> str:
    ms = max(0, int(ms))
    total_s, frac_ms = divmod(ms, 1000)
    m, s = divmod(total_s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{frac_ms:03d}"


@dataclass(frozen=True)
class AudioSegmentRequest:
    """Extract ``[start_ms, end_ms)`` from a media file to WAV."""

    source_path: Path
    output_path: Path
    start_ms: int
    end_ms: int
    sample_rate: int = 16000


def extract_audio_segment(request: AudioSegmentRequest, timeout: float = 3600.0) -> Path:
    """Extract a time range (typical use: Whisper / Maya chat on a timeline clip)."""
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg.exists():
        raise RuntimeError(f"ffmpeg binary missing at {ffmpeg}")
    if not request.source_path.exists():
        raise FileNotFoundError(f"Source not found: {request.source_path}")

    dur_ms = max(100, request.end_ms - request.start_ms)
    dur_s = dur_ms / 1000.0

    request.output_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-ss",
        _ms_to_ffmpeg_time(request.start_ms),
        "-i",
        str(request.source_path),
        "-t",
        f"{dur_s:.3f}",
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(request.sample_rate),
        "-acodec",
        "pcm_s16le",
        str(request.output_path),
    ]

    log.debug("audio_segment cmd: {}", " ".join(cmd))
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=_no_window_flags(),
    )
    if result.returncode != 0:
        err = (result.stderr or "").strip() or "ffmpeg returned non-zero"
        raise RuntimeError(f"Audio segment extract failed: {err}")
    if not request.output_path.exists() or request.output_path.stat().st_size == 0:
        raise RuntimeError(f"No audio output: {request.output_path}")
    log.info("Audio segment -> {} ({} ms)", request.output_path, dur_ms)
    return request.output_path


def extract_audio(request: AudioExtractRequest, timeout: float = 600.0) -> Path:
    """Run ffmpeg to produce a PCM16 WAV and return its path.

    Raises ``RuntimeError`` on ffmpeg failure so the parent worker can
    forward the message through ``failed``.
    """
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg.exists():
        raise RuntimeError(f"ffmpeg binary missing at {ffmpeg}")
    if not request.source_path.exists():
        raise FileNotFoundError(f"Source not found: {request.source_path}")

    request.output_path.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(request.source_path),
        "-vn",
        "-ac", str(request.channels),
        "-ar", str(request.sample_rate),
        "-acodec", "pcm_s16le",
        str(request.output_path),
    ]

    log.debug("audio_extract cmd: {}", " ".join(cmd))
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=_no_window_flags(),
    )
    if result.returncode != 0:
        err = (result.stderr or "").strip() or "ffmpeg returned non-zero"
        raise RuntimeError(f"Audio extraction failed: {err}")
    if not request.output_path.exists() or request.output_path.stat().st_size == 0:
        raise RuntimeError(f"Audio extraction produced no output: {request.output_path}")

    log.info(
        "Extracted audio: {} -> {} ({} bytes)",
        request.source_path.name,
        request.output_path,
        request.output_path.stat().st_size,
    )
    return request.output_path
