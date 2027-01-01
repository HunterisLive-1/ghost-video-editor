"""Burn an .srt file onto a video using FFmpeg's ``subtitles`` filter.

Re-encodes with libx264 (CRF 20) because the subtitles filter requires a
raw video stream. Uses ``-progress pipe:2`` just like ``TrimExportWorker``
so the status bar animates.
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


def _no_window_flags() -> int:
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def _ffmpeg_subtitle_path(path: Path) -> str:
    """The ``subtitles=`` filter on Windows needs forward slashes and an
    escaped drive colon. See FFmpeg ticket #1718."""
    text = str(path).replace("\\", "/")
    if platform.system() == "Windows" and len(text) > 1 and text[1] == ":":
        text = text[0] + r"\:" + text[2:]
    return text


_PROGRESS_RE = re.compile(r"^([A-Za-z_]+)=(.+)$")


@dataclass(frozen=True)
class BurnInRequest:
    source_path: Path
    subtitle_path: Path
    output_path: Path
    source_duration_ms: int


class BurnInWorker(BaseWorker):
    def __init__(self, request: BurnInRequest, parent=None) -> None:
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
            raise FileNotFoundError(f"Source not found: {req.source_path}")
        if not req.subtitle_path.exists():
            raise FileNotFoundError(f"Subtitle file not found: {req.subtitle_path}")

        req.output_path.parent.mkdir(parents=True, exist_ok=True)

        vf = f"subtitles='{_ffmpeg_subtitle_path(req.subtitle_path)}'"
        cmd = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel", "info",
            "-i", str(req.source_path),
            "-vf", vf,
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-c:a", "copy",
            "-progress", "pipe:2",
            str(req.output_path),
        ]

        log.info("BurnIn -> {}", req.output_path)
        log.debug("ffmpeg cmd: {}", " ".join(cmd))
        self.emit_log(f"Burning subtitles into {req.source_path.name}")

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
        duration_ms = max(1, int(req.source_duration_ms))

        assert self._process.stderr is not None
        for raw in self._process.stderr:
            line = raw.rstrip("\r\n")
            if not line:
                continue
            m = _PROGRESS_RE.match(line)
            if m:
                key, value = m.group(1), m.group(2).strip()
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
                raise RuntimeError("Burn-in cancelled")

        return_code = self._process.wait()
        if return_code != 0:
            snippet = "\n".join(list(tail)[-10:]) or "ffmpeg failed with no stderr"
            raise RuntimeError(f"ffmpeg exited with code {return_code}\n{snippet}")

        if not req.output_path.exists() or req.output_path.stat().st_size == 0:
            raise RuntimeError(f"Output not created: {req.output_path}")

        self.emit_progress(100)
        log.info("BurnIn done: {}", req.output_path)
        return req.output_path
