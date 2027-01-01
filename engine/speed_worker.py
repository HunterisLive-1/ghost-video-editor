"""Re-encode a clip segment at a new speed (Phase 5.2).

Uses FFmpeg ``setpts`` / ``atempo`` / optional ``minterpolate``; ``areverse`` /
``reverse`` when speed is negative. Runs on ``BaseWorker`` (Rule 3).
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
import tempfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from engine.ffmpeg_runner import get_ffmpeg_path
from engine.media_probe import probe as probe_media
from engine.worker import BaseWorker
from utils.logger import log


@dataclass(frozen=True)
class SpeedProcessRequest:
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    speed: float  # non-zero; negative = reverse
    output_path: Path

    @property
    def source_span_ms(self) -> int:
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


def _atempo_chain(factor: float) -> str:
    """Chain ``atempo`` filters (each ~0.5–2.0) so the product equals ``factor``."""
    if factor <= 0:
        raise ValueError("atempo factor must be positive")
    parts: list[str] = []
    f = factor
    while f > 2.0 + 1e-6:
        parts.append("atempo=2.0")
        f /= 2.0
    while f < 0.5 - 1e-6:
        parts.append("atempo=0.5")
        f /= 0.5
    if abs(f - 1.0) > 1e-3:
        parts.append(f"atempo={f:.5f}")
    return ",".join(parts) if parts else "atempo=1.0"


def _build_vf_af(speed: float) -> tuple[str, str]:
    """Return (video filter, audio filter) for the trimmed stream."""
    if abs(speed) < 1e-6:
        raise ValueError("speed must be non-zero")

    aps = abs(speed)
    vf_parts: list[str] = []
    # Smooth slow-mo for very slow forward speeds
    if speed > 0 and 0 < aps < 0.5:
        vf_parts.append("minterpolate=fps=60:mi_mode=mci")

    if speed > 0:
        vf_parts.append(f"setpts=PTS/{aps}")
    else:
        vf_parts.append("reverse")
        vf_parts.append(f"setpts=PTS/{aps}")

    vf = ",".join(vf_parts)

    if speed > 0:
        af = _atempo_chain(aps)
    else:
        af = f"areverse,{_atempo_chain(aps)}"

    return vf, af


def _build_cmd(req: SpeedProcessRequest) -> tuple[list[str], int]:
    t = req
    ffmpeg = str(get_ffmpeg_path())
    span = t.source_span_ms
    est_out_ms = max(1, int(span / abs(t.speed)))

    cmd: list[str] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "info",
        "-ss",
        _ms_to_ffmpeg_time(t.source_in_ms),
        "-to",
        _ms_to_ffmpeg_time(t.source_out_ms),
        "-i",
        str(t.source_path),
    ]

    vf, af = _build_vf_af(t.speed)
    cmd.extend(["-vf", vf, "-af", af])
    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-progress",
            "pipe:2",
            str(t.output_path),
        ]
    )
    return cmd, est_out_ms


class SpeedWorker(BaseWorker):
    """Encode trimmed range at ``speed`` to a new file; caller replaces the clip."""

    def __init__(self, request: SpeedProcessRequest, parent=None) -> None:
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

    def do_work(self) -> tuple[Path, int]:
        req = self._request
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg.exists():
            raise RuntimeError(f"ffmpeg binary missing at {ffmpeg}")
        if not req.source_path.exists():
            raise FileNotFoundError(f"Source file not found: {req.source_path}")

        req.output_path.parent.mkdir(parents=True, exist_ok=True)

        cmd, est_ms = _build_cmd(req)
        log.info("SpeedWorker -> {} (speed={})", req.output_path, req.speed)
        log.debug("ffmpeg cmd: {}", " ".join(cmd))
        self.emit_log(f"Re-encoding at {req.speed:.2f}× → {req.output_path.name}")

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
                        pct = int(100 * (out_us / 1000) / est_ms)
                        self.emit_progress(min(99, pct))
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
                raise RuntimeError("Speed encode cancelled")

        return_code = self._process.wait()
        if return_code != 0:
            snippet = "\n".join(list(tail)[-12:]) or "ffmpeg failed with no stderr"
            raise RuntimeError(f"ffmpeg exited with code {return_code}\n{snippet}")

        if not req.output_path.exists() or req.output_path.stat().st_size == 0:
            raise RuntimeError(f"Output file was not created: {req.output_path}")

        info = probe_media(req.output_path)
        dur = int(info.duration_ms or est_ms)
        self.emit_progress(100)
        log.info("SpeedWorker done: {} ({}ms)", req.output_path, dur)
        return req.output_path, dur


def make_temp_speed_output_path(suffix: str = ".mp4") -> Path:
    fd, name = tempfile.mkstemp(prefix="ghost_speed_", suffix=suffix)
    os.close(fd)
    return Path(name)
