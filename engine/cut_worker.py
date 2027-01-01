"""FFmpeg-backed "Trim & Export" worker.

Runs the bundled ``ffmpeg`` with ``-ss`` / ``-to`` and ``-c copy`` to
export a single clip near-instantly. Progress is parsed from ffmpeg's
``-progress pipe:2`` output so the status-bar progress bar can animate in
real time. Honors Rule 3 (QThread) and Rule 4 (all output flows through
``utils.logger``).
"""

from __future__ import annotations

import platform
import re
import subprocess
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from engine.ffmpeg_runner import get_ffmpeg_path
from engine.worker import BaseWorker
from utils.logger import log


@dataclass(frozen=True)
class TrimExportRequest:
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    output_path: Path

    @property
    def duration_ms(self) -> int:
        return max(1, self.source_out_ms - self.source_in_ms)


_PROGRESS_RE = re.compile(r"^([A-Za-z_]+)=(.+)$")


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


class TrimExportWorker(BaseWorker):
    """Export a single trimmed clip via ffmpeg -c copy."""

    def __init__(self, request: TrimExportRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request
        self._process: subprocess.Popen | None = None

    def request_cancel(self) -> None:
        super().request_cancel()
        proc = self._process
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def do_work(self) -> Path:
        req = self._request
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg.exists():
            raise RuntimeError(f"ffmpeg binary missing at {ffmpeg}")
        if not req.source_path.exists():
            raise FileNotFoundError(f"Source file not found: {req.source_path}")

        req.output_path.parent.mkdir(parents=True, exist_ok=True)

        cmd = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel", "info",
            "-ss", _ms_to_ffmpeg_time(req.source_in_ms),
            "-to", _ms_to_ffmpeg_time(req.source_out_ms),
            "-i", str(req.source_path),
            "-c", "copy",
            "-avoid_negative_ts", "make_zero",
            "-progress", "pipe:2",
            str(req.output_path),
        ]

        log.info("TrimExport -> {}", req.output_path)
        log.debug("ffmpeg cmd: {}", " ".join(cmd))
        self.emit_log(f"Starting ffmpeg for {req.source_path.name}")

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
        duration_ms = req.duration_ms

        assert self._process.stderr is not None
        for raw in self._process.stderr:
            line = raw.rstrip("\r\n")
            if not line:
                continue

            match = _PROGRESS_RE.match(line)
            if match:
                key, value = match.group(1), match.group(2).strip()
                if key == "out_time_ms":
                    try:
                        out_us = int(value)
                        pct = int(100 * (out_us / 1000) / duration_ms)
                        self.emit_progress(pct)
                    except ValueError:
                        pass
                elif key == "progress" and value == "end":
                    self.emit_progress(100)
            else:
                tail.append(line)
                log.debug("ffmpeg: {}", line)

            if self.is_cancel_requested:
                try:
                    self._process.terminate()
                except Exception:
                    pass
                raise RuntimeError("Export cancelled")

        return_code = self._process.wait()
        if return_code != 0:
            snippet = "\n".join(list(tail)[-10:]) or "ffmpeg failed with no stderr"
            raise RuntimeError(f"ffmpeg exited with code {return_code}\n{snippet}")

        if not req.output_path.exists() or req.output_path.stat().st_size == 0:
            raise RuntimeError(f"Output file was not created: {req.output_path}")

        self.emit_progress(100)
        self.emit_log(f"Export complete: {req.output_path}")
        log.info("TrimExport done: {}", req.output_path)
        return req.output_path
