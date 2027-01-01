"""Background waveform peak extraction for timeline clips (Phase 9.4)."""

from __future__ import annotations

import array
import platform
import subprocess
from pathlib import Path

from engine.ffmpeg_runner import get_ffmpeg_path
from engine.worker import BaseWorker
from utils.logger import log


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


class WaveformWorker(BaseWorker):
    """Decode mono s16le audio for a source span; downsample to peak list [0,1]."""

    def __init__(
        self,
        clip_id: str,
        source_path: Path,
        source_in_ms: int,
        source_out_ms: int,
        n_peaks: int = 180,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._clip_id = clip_id
        self._source_path = source_path
        self._in_ms = int(source_in_ms)
        self._out_ms = int(source_out_ms)
        self._n_peaks = max(32, min(512, int(n_peaks)))

    def do_work(self) -> tuple[str, list[float]]:
        if self._out_ms - self._in_ms < 50:
            return self._clip_id, []
        ff = get_ffmpeg_path()
        cmd = [
            str(ff),
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            _ms_to_ffmpeg_time(self._in_ms),
            "-to",
            _ms_to_ffmpeg_time(self._out_ms),
            "-i",
            str(self._source_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "8000",
            "-f",
            "s16le",
            "pipe:1",
        ]
        r = subprocess.run(
            cmd,
            capture_output=True,
            creationflags=_no_window_flags(),
            timeout=120,
        )
        if r.returncode != 0 or not r.stdout:
            log.debug(
                "WaveformWorker: no audio or decode failed: {}",
                (r.stderr or b"")[:200].decode(errors="replace"),
            )
            return self._clip_id, []
        raw = r.stdout
        n = len(raw) // 2
        if n < 1:
            return self._clip_id, []
        samples = array.array("h")
        samples.frombytes(raw[: n * 2])
        n_chunks = self._n_peaks
        chunk = max(1, len(samples) // n_chunks)
        peaks: list[float] = []
        for i in range(n_chunks):
            a = i * chunk
            b = min(len(samples), a + chunk)
            if a >= b:
                break
            m = 0.0
            for j in range(a, b):
                m = max(m, abs(samples[j]) / 32768.0)
            peaks.append(min(1.0, m))
        if not peaks:
            return self._clip_id, []
        return self._clip_id, peaks
