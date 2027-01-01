"""Center- or Gemini-biased reframe (crop + scale) for a clip range — Phase 8.3."""

from __future__ import annotations

import os
import platform
import re
import subprocess
import tempfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import suggest_reframe_focal_point
from engine.ffmpeg_runner import get_ffmpeg_path
from engine.media_probe import probe as probe_media
from engine.worker import BaseWorker
from utils.logger import log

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


@dataclass(frozen=True)
class ReframeRequest:
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    output_path: Path
    aspect_w: int
    aspect_h: int
    long_edge_px: int
    mode: str  # "center" | "smart"

    @property
    def source_span_ms(self) -> int:
        return max(1, self.source_out_ms - self.source_in_ms)


def output_dimensions(aspect_w: int, aspect_h: int, long_edge_px: int) -> tuple[int, int]:
    """Even pixel output size; ``long_edge_px`` is the larger output side."""
    le = max(64, int(long_edge_px))
    le -= le % 2
    aw, ah = max(1, int(aspect_w)), max(1, int(aspect_h))
    if aw >= ah:
        w = le
        h = int(round(w * ah / aw))
        h -= h % 2
        h = max(2, h)
        return w, h
    h = le
    w = int(round(h * aw / ah))
    w -= w % 2
    w = max(2, w)
    return w, h


def center_crop_rect(iw: int, ih: int, tw: int, th: int) -> tuple[int, int, int, int]:
    """Crop box ``w:h:x:y`` for aspect tw:th, centered."""
    tr = tw / th
    sr = iw / ih
    if sr > tr:
        h = ih
        w = int(round(h * tr))
        w -= w % 2
        w = min(max(2, w), iw)
        x = max(0, (iw - w) // 2)
        y = 0
        return w, h, x, y
    w = iw
    h = int(round(w / tr))
    h -= h % 2
    h = min(max(2, h), ih)
    x = 0
    y = max(0, (ih - h) // 2)
    return w, h, x, y


def focal_crop_rect(
    iw: int,
    ih: int,
    tw: int,
    th: int,
    focus_x: float,
    focus_y: float,
) -> tuple[int, int, int, int]:
    """Same aspect crop, positioned so (focus_x, focus_y) stays inside the box when possible."""
    w, h, _, _ = center_crop_rect(iw, ih, tw, th)
    fx = max(0.0, min(1.0, focus_x))
    fy = max(0.0, min(1.0, focus_y))
    cx = int(round(fx * iw - w / 2))
    cy = int(round(fy * ih - h / 2))
    cx = max(0, min(cx, iw - w))
    cy = max(0, min(cy, ih - h))
    return w, h, cx, cy


def _extract_jpeg_frame(source: Path, at_ms: int, dest: Path, timeout: float = 120.0) -> None:
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg.exists():
        raise RuntimeError(f"ffmpeg binary missing at {ffmpeg}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        _ms_to_ffmpeg_time(at_ms),
        "-i",
        str(source),
        "-vframes",
        "1",
        "-q:v",
        "3",
        str(dest),
    ]
    r = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=_no_window_flags(),
    )
    if r.returncode != 0 or not dest.is_file():
        err = (r.stderr or "").strip() or "frame extract failed"
        raise RuntimeError(err)


def build_reframe_vf(
    iw: int,
    ih: int,
    aspect_w: int,
    aspect_h: int,
    long_edge_px: int,
    mode: str,
    focal_path: Path | None,
) -> str:
    tw, th = max(1, aspect_w), max(1, aspect_h)
    fx, fy = 0.5, 0.5
    if mode == "smart" and focal_path is not None and focal_path.is_file():
        fx, fy = suggest_reframe_focal_point(focal_path)
        log.info("Reframe smart focal: {:.2f}, {:.2f}", fx, fy)
        cw, ch, cx, cy = focal_crop_rect(iw, ih, tw, th, fx, fy)
    else:
        cw, ch, cx, cy = center_crop_rect(iw, ih, tw, th)
    ow, oh = output_dimensions(tw, th, long_edge_px)
    return f"crop={cw}:{ch}:{cx}:{cy},scale={ow}:{oh}:flags=lanczos"


def _build_cmd(req: ReframeRequest, vf: str) -> tuple[list[str], int]:
    ffmpeg = str(get_ffmpeg_path())
    span = req.source_span_ms
    cmd: list[str] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "info",
        "-ss",
        _ms_to_ffmpeg_time(req.source_in_ms),
        "-to",
        _ms_to_ffmpeg_time(req.source_out_ms),
        "-i",
        str(req.source_path),
        "-vf",
        vf,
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
        str(req.output_path),
    ]
    return cmd, span


class ReframeWorker(BaseWorker):
    """Re-encode clip range to a new aspect (center or Gemini-weighted crop)."""

    def __init__(self, request: ReframeRequest, parent=None) -> None:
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
        ff = get_ffmpeg_path()
        if not ff.exists():
            raise RuntimeError(f"ffmpeg binary missing at {ff}")
        if not req.source_path.exists():
            raise FileNotFoundError(f"Source file not found: {req.source_path}")

        info = probe_media(req.source_path)
        iw, ih = info.width, info.height
        if not iw or not ih:
            raise RuntimeError("Could not read video dimensions for reframe")

        focal_path: Path | None = None
        tmp_jpg: Path | None = None
        try:
            if req.mode == "smart":
                mid = (req.source_in_ms + req.source_out_ms) // 2
                fd, tmp_name = tempfile.mkstemp(prefix="ghost_ref_", suffix=".jpg")
                os.close(fd)
                tmp_jpg = Path(tmp_name)
                self.emit_log("Extracting sample frame for smart crop…")
                self.emit_progress(3)
                _extract_jpeg_frame(req.source_path, mid, tmp_jpg)
                focal_path = tmp_jpg

            vf = build_reframe_vf(
                iw,
                ih,
                req.aspect_w,
                req.aspect_h,
                req.long_edge_px,
                req.mode,
                focal_path,
            )
            req.output_path.parent.mkdir(parents=True, exist_ok=True)
            cmd, est_ms = _build_cmd(req, vf)
            log.info("ReframeWorker -> {} vf={}", req.output_path, vf)
            self.emit_log(f"Reframing → {req.output_path.name}")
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
                            self.emit_progress(min(99, max(3, pct)))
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
                    raise RuntimeError("Reframe cancelled")

            code = self._process.wait()
            if code != 0:
                snippet = "\n".join(list(tail)[-12:]) or "ffmpeg failed"
                raise RuntimeError(f"ffmpeg exited with code {code}\n{snippet}")
            if not req.output_path.exists() or req.output_path.stat().st_size == 0:
                raise RuntimeError(f"Output missing: {req.output_path}")
            out_info = probe_media(req.output_path)
            dur = int(out_info.duration_ms or est_ms)
            self.emit_progress(100)
            log.info("ReframeWorker done: {} ({}ms)", req.output_path, dur)
            return req.output_path, dur
        finally:
            if tmp_jpg is not None:
                try:
                    if tmp_jpg.exists():
                        tmp_jpg.unlink()
                except OSError:
                    pass


def make_temp_reframe_output_path(suffix: str = ".mp4") -> Path:
    fd, name = tempfile.mkstemp(prefix="ghost_reframe_", suffix=suffix)
    os.close(fd)
    return Path(name)
