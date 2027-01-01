"""Sample video frames for Gemini face detection (Phase 13.1)."""

from __future__ import annotations

import platform
import subprocess
from pathlib import Path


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


def extract_sample_jpegs(
    source: Path,
    source_in_ms: int,
    source_out_ms: int,
    dest_dir: Path,
    ffmpeg: Path,
    *,
    sample_fps: float = 1.0,
    max_frames: int = 16,
    scale_w: int = 960,
) -> list[Path]:
    """Decode ``[source_in, source_out)`` at ``sample_fps`` and write ``*.jpg``; return sorted paths."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    for old in dest_dir.glob("ft_*.jpg"):
        try:
            old.unlink()
        except OSError:
            pass
    span_ms = max(1, int(source_out_ms) - int(source_in_ms))
    dur_s = max(0.1, span_ms / 1000.0)
    fps = max(0.25, min(2.0, float(sample_fps)))
    pattern = str(dest_dir / "ft_%04d.jpg")
    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        _ms_to_ffmpeg_time(int(source_in_ms)),
        "-i",
        str(source),
        "-t",
        f"{dur_s:.4f}",
        "-vf",
        f"fps={fps:.3f},scale={int(scale_w)}:-2",
        "-q:v",
        "3",
        pattern,
    ]
    p = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
        creationflags=_no_window_flags(),
    )
    if p.returncode != 0:
        err = (p.stderr or p.stdout or "").strip() or "ffmpeg failed"
        raise RuntimeError(err[:600])
    paths = sorted(dest_dir.glob("ft_*.jpg"))
    if len(paths) > max_frames and max_frames > 0:
        step = (len(paths) - 1) / float(max(1, max_frames - 1))
        out: list[Path] = []
        for i in range(max_frames):
            out.append(paths[int(round(i * step))])
        return out
    return paths


def median2(xs: list[float], ys: list[float]) -> tuple[float, float]:
    if not xs or not ys or len(xs) != len(ys):
        return 0.5, 0.5
    sx = sorted(xs)
    sy = sorted(ys)
    n = len(sx)
    m = n // 2
    if n % 2:
        return sx[m], sy[m]
    return 0.5 * (sx[m - 1] + sx[m]), 0.5 * (sy[m - 1] + sy[m])
