"""FFmpeg ``silencedetect`` wrapper.

Invokes ffmpeg with the ``silencedetect`` audio filter and parses the
resulting stderr lines into a list of ``(start_ms, end_ms)`` ranges. Used
by the Smart Cut worker both as the primary signal and as a hint for
Gemini-assisted reasoning.
"""

from __future__ import annotations

import platform
import re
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
class SilenceRange:
    start_ms: int
    end_ms: int

    @property
    def duration_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)


_START_RE = re.compile(r"silence_start:\s*(-?[\d.]+)")
_END_RE = re.compile(r"silence_end:\s*(-?[\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)")


def detect_silences(
    source_path: Path,
    noise_db: float = -30.0,
    min_duration_s: float = 0.5,
    timeout: float = 600.0,
) -> list[SilenceRange]:
    """Return silence ranges for a media file.

    Parameters tuned for typical talking-head videos:
    - ``noise_db`` = ``-30dB`` (room tone threshold)
    - ``min_duration_s`` = 0.5s (drop anything shorter - normal breathing)
    """
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg.exists():
        raise RuntimeError(f"ffmpeg binary missing at {ffmpeg}")
    if not source_path.exists():
        raise FileNotFoundError(f"Source not found: {source_path}")

    cmd = [
        str(ffmpeg),
        "-hide_banner",
        "-nostats",
        "-i", str(source_path),
        "-af", f"silencedetect=noise={noise_db}dB:d={min_duration_s}",
        "-f", "null",
        "-",
    ]

    log.debug("silencedetect cmd: {}", " ".join(cmd))
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=_no_window_flags(),
    )

    stderr = result.stderr or ""
    ranges: list[SilenceRange] = []
    pending_start: float | None = None

    for raw in stderr.splitlines():
        line = raw.strip()
        if "silence_start" in line:
            m = _START_RE.search(line)
            if m:
                try:
                    pending_start = max(0.0, float(m.group(1)))
                except ValueError:
                    pending_start = None
        elif "silence_end" in line:
            m = _END_RE.search(line)
            if m and pending_start is not None:
                try:
                    end_s = float(m.group(1))
                except ValueError:
                    pending_start = None
                    continue
                ranges.append(
                    SilenceRange(
                        start_ms=int(round(pending_start * 1000)),
                        end_ms=int(round(end_s * 1000)),
                    )
                )
                pending_start = None

    log.info(
        "silencedetect: {} produced {} range(s) at noise<={}dB, d>={}s",
        source_path.name,
        len(ranges),
        noise_db,
        min_duration_s,
    )
    return ranges
