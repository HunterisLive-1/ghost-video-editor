"""FFmpeg path resolution and version probe.

All FFmpeg invocations in the project should go through this module so the
bundled ``ffmpeg/ffmpeg.exe`` is always preferred over any system install.
"""

from __future__ import annotations

import platform
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from utils.logger import log
from utils.paths import FFMPEG_DIR


def _exe_name(base: str) -> str:
    return f"{base}.exe" if platform.system() == "Windows" else base


def get_ffmpeg_path() -> Path:
    """Return the path to the bundled ffmpeg binary."""
    return FFMPEG_DIR / _exe_name("ffmpeg")


def get_ffprobe_path() -> Path:
    """Return the path to the bundled ffprobe binary."""
    return FFMPEG_DIR / _exe_name("ffprobe")


@dataclass(frozen=True)
class FFmpegStatus:
    available: bool
    version: str | None
    path: Path
    error: str | None = None

    @property
    def label(self) -> str:
        if self.available and self.version:
            return f"FFmpeg {self.version} ready"
        return "FFmpeg NOT FOUND"


_VERSION_RE = re.compile(r"ffmpeg version (\S+)", re.IGNORECASE)


def probe_version(timeout: float = 5.0) -> FFmpegStatus:
    """Run ``ffmpeg -version`` against the bundled binary and parse the output."""
    ffmpeg_path = get_ffmpeg_path()

    if not ffmpeg_path.exists():
        msg = f"ffmpeg binary missing at {ffmpeg_path}"
        log.error(msg)
        return FFmpegStatus(available=False, version=None, path=ffmpeg_path, error=msg)

    try:
        result = subprocess.run(
            [str(ffmpeg_path), "-version"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            creationflags=_no_window_flags(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.exception("Failed to invoke ffmpeg: {}", exc)
        return FFmpegStatus(
            available=False, version=None, path=ffmpeg_path, error=str(exc)
        )

    stdout = result.stdout or ""
    match = _VERSION_RE.search(stdout)
    version = match.group(1) if match else None

    if result.returncode != 0 or not version:
        err = (result.stderr or "").strip() or "ffmpeg returned a non-zero exit"
        log.error("ffmpeg probe failed: {}", err)
        return FFmpegStatus(
            available=False, version=version, path=ffmpeg_path, error=err
        )

    log.info("FFmpeg detected: {} at {}", version, ffmpeg_path)
    return FFmpegStatus(available=True, version=version, path=ffmpeg_path)


def _no_window_flags() -> int:
    """Avoid popping a console window on Windows when running ffmpeg."""
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0
