"""Phase 13.3 — extract a frame, optional Gemini layout, PIL → 1280×720 JPEG."""

from __future__ import annotations

import os
import platform
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from ai.gemini_client import ThumbnailLayout, suggest_thumbnail_layout
from engine.ffmpeg_runner import get_ffmpeg_path
from engine.thumbnail_compose import render_thumbnail_1280x720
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


def _extract_jpeg_frame(source: Path, at_ms: int, dest: Path, timeout: float = 120.0) -> None:
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg.is_file():
        raise RuntimeError(f"ffmpeg not found: {ffmpeg}")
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
        err = (r.stderr or r.stdout or "").strip() or "frame extract failed"
        raise RuntimeError(err[:500])


@dataclass(frozen=True)
class ThumbnailRequest:
    source_path: Path
    source_at_ms: int
    title: str
    output_path: Path
    use_gemini_layout: bool = True


class ThumbnailWorker(BaseWorker):
    def __init__(self, request: ThumbnailRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request

    def do_work(self) -> Path:
        req = self._req
        if not req.source_path.is_file():
            raise FileNotFoundError(str(req.source_path))
        t = (req.title or "Video").strip() or "Video"
        self.emit_log("Extracting frame…")
        self.emit_progress(5)
        fd, tmp_s = tempfile.mkstemp(suffix="_thumb_in.jpg", prefix="ghost_")
        os.close(fd)
        tmp = Path(tmp_s)
        try:
            _extract_jpeg_frame(req.source_path, int(req.source_at_ms), tmp)
            if self.is_cancel_requested:
                raise RuntimeError("Cancelled")
            self.emit_progress(25)
            self.emit_log("Loading image…")
            frame = Image.open(tmp)
            self.emit_progress(40)
            if req.use_gemini_layout:
                self.emit_log("Asking Gemini for layout…")
                layout: ThumbnailLayout = suggest_thumbnail_layout(tmp, t)
            else:
                layout = ThumbnailLayout(
                    text_color="#FFFFFF",
                    use_shadow=True,
                    anchor="bottom",
                    hook=None,
                )
            if self.is_cancel_requested:
                raise RuntimeError("Cancelled")
            self.emit_progress(60)
            self.emit_log("Compositing 1280×720…")
            out = render_thumbnail_1280x720(frame, t, layout)
            if self.is_cancel_requested:
                raise RuntimeError("Cancelled")
            self.emit_progress(88)
            outp = req.output_path
            outp.parent.mkdir(parents=True, exist_ok=True)
            if outp.suffix.lower() not in (".jpg", ".jpeg"):
                outp = outp.with_suffix(".jpg")
            out.save(str(outp), format="JPEG", quality=90, subsampling=2, optimize=True)
            log.info("Thumbnail saved: {}", outp)
            self.emit_progress(100)
            return outp.resolve()
        finally:
            try:
                if tmp.is_file():
                    os.unlink(tmp)
            except OSError as e:
                log.debug("temp thumb: {}", e)
