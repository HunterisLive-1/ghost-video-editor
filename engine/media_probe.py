"""Synchronous ffprobe wrapper.

Returns a small, typed ``MediaInfo`` record for media imports. ffprobe is
fast enough (~50 ms for local files) that we don't need a QThread here; the
rare stall on a slow network drive is the caller's problem to wrap.
"""

from __future__ import annotations

import json
import platform
import subprocess
from dataclasses import dataclass
from pathlib import Path

from utils.logger import log

from .ffmpeg_runner import get_ffprobe_path


@dataclass(frozen=True)
class MediaInfo:
    path: Path
    duration_ms: int
    width: int | None
    height: int | None
    fps: float | None
    v_codec: str | None
    a_codec: str | None
    has_video: bool
    has_audio: bool

    @property
    def is_image(self) -> bool:
        return self.has_video and self.duration_ms == 0


def _parse_fps(rate: str | None) -> float | None:
    if not rate or rate == "0/0":
        return None
    try:
        if "/" in rate:
            num, den = rate.split("/", 1)
            num_f, den_f = float(num), float(den)
            if den_f == 0:
                return None
            return num_f / den_f
        return float(rate)
    except ValueError:
        return None


def _no_window_flags() -> int:
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def probe(path: Path | str, timeout: float = 10.0) -> MediaInfo:
    """Run ffprobe against ``path`` and return parsed metadata.

    Raises ``FileNotFoundError`` or ``RuntimeError`` on failure.
    """
    src = Path(path)
    if not src.exists():
        raise FileNotFoundError(f"Media file not found: {src}")

    probe_bin = get_ffprobe_path()
    if not probe_bin.exists():
        raise RuntimeError(f"ffprobe binary missing at {probe_bin}")

    cmd = [
        str(probe_bin),
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(src),
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            creationflags=_no_window_flags(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"ffprobe failed to launch: {exc}") from exc

    if result.returncode != 0:
        err = (result.stderr or "").strip() or "ffprobe returned a non-zero exit"
        raise RuntimeError(f"ffprobe error: {err}")

    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ffprobe output was not JSON: {exc}") from exc

    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration_s = 0.0
    try:
        duration_s = float(fmt.get("duration") or 0.0)
    except (TypeError, ValueError):
        pass
    duration_ms = int(duration_s * 1000)

    width = v_stream.get("width") if v_stream else None
    height = v_stream.get("height") if v_stream else None
    fps = _parse_fps(v_stream.get("avg_frame_rate") if v_stream else None)
    v_codec = v_stream.get("codec_name") if v_stream else None
    a_codec = a_stream.get("codec_name") if a_stream else None

    info = MediaInfo(
        path=src,
        duration_ms=duration_ms,
        width=width,
        height=height,
        fps=fps,
        v_codec=v_codec,
        a_codec=a_codec,
        has_video=v_stream is not None,
        has_audio=a_stream is not None,
    )
    log.debug(
        "Probed {}: {}ms, {}x{}@{:.2f}fps, v={}, a={}",
        src.name, info.duration_ms,
        info.width or "?", info.height or "?", info.fps or 0.0,
        info.v_codec, info.a_codec,
    )
    return info
