"""Phase 14.2 — burn ASS built by ``caption_animator`` into a video (libass via FFmpeg)."""

from __future__ import annotations

import platform
import re
import subprocess
import tempfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from engine.caption_animator import build_caption_ass
from engine.ffmpeg_runner import get_ffmpeg_path
from engine.subtitles import Segment
from engine.worker import BaseWorker
from utils.logger import log

_PROGRESS_RE = re.compile(r"^([A-Za-z_]+)=(.+)$")


def _no_window_flags() -> int:
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def _ffmpeg_subtitle_path(path: Path) -> str:
    text = str(path).replace("\\", "/")
    if platform.system() == "Windows" and len(text) > 1 and text[1] == ":":
        text = text[0] + r"\:" + text[2:]
    return text


@dataclass(frozen=True)
class CaptionStyleRequest:
    source_path: Path
    output_path: Path
    segments: tuple[Segment, ...]
    style_id: str
    source_duration_ms: int


class CaptionStyleWorker(BaseWorker):
    def __init__(self, request: CaptionStyleRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request
        self._process: subprocess.Popen | None = None

    def request_cancel(self) -> None:
        super().request_cancel()
        p = self._process
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass

    def do_work(self) -> Path:
        req = self._req
        if not req.source_path.is_file():
            raise FileNotFoundError(str(req.source_path))
        ass_body = build_caption_ass(list(req.segments), req.style_id)
        if not (ass_body or "").strip():
            raise ValueError("No caption content — add subtitle text or try another style.")

        ffmpeg = get_ffmpeg_path()
        if not ffmpeg.is_file():
            raise RuntimeError(f"ffmpeg not found: {ffmpeg}")

        req.output_path.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".ass",
            delete=False,
        ) as tf:
            tf.write(ass_body)
            ass_path = Path(tf.name)

        vf = f"subtitles='{_ffmpeg_subtitle_path(ass_path)}'"
        cmd = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel",
            "info",
            "-i",
            str(req.source_path),
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-c:a",
            "copy",
            "-progress",
            "pipe:2",
            str(req.output_path),
        ]
        self.emit_log(f"Styling captions ({req.style_id}) → {req.output_path.name}")
        log.info("CaptionStyle -> {}", " ".join(cmd[:8]))
        tail: deque[str] = deque(maxlen=30)
        duration_ms = max(1, int(req.source_duration_ms))
        try:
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
                        if self._process.poll() is None:
                            self._process.terminate()
                    except Exception:
                        pass
                    raise RuntimeError("Caption style export cancelled")
            return_code = self._process.wait()
            if return_code != 0:
                snip = "\n".join(list(tail)[-8:]) or f"exit {return_code}"
                raise RuntimeError(f"ffmpeg failed:\n{snip}")
            if not req.output_path.is_file() or req.output_path.stat().st_size < 2:
                raise RuntimeError("Output file was not created")
        finally:
            try:
                ass_path.unlink(missing_ok=True)
            except OSError:
                pass
        self.emit_progress(100)
        log.info("CaptionStyle done: {}", req.output_path)
        return req.output_path
