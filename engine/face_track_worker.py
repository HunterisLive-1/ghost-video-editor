"""Phase 13.1 — sample frames, call Gemini for face boxes, return median focus for export crop."""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import detect_face_box
from engine.face_track import extract_sample_jpegs, median2
from engine.ffmpeg_runner import get_ffmpeg_path
from engine.worker import BaseWorker
from utils.logger import log


@dataclass(frozen=True)
class FaceTrackRequest:
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    sample_fps: float = 1.0
    max_frames: int = 16


@dataclass(frozen=True)
class FaceTrackResult:
    focus_x: float
    focus_y: float
    frames_sampled: int
    frames_with_face: int


class FaceTrackWorker(BaseWorker):
    def __init__(self, request: FaceTrackRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request

    def do_work(self) -> FaceTrackResult:
        r = self._req
        if not r.source_path.is_file():
            raise FileNotFoundError(f"Source not found: {r.source_path}")
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg.is_file():
            raise RuntimeError(f"ffmpeg not found: {ffmpeg}")

        tmp: str | None = None
        try:
            tmp = tempfile.mkdtemp(prefix="ghost_face_track_")
            tdir = Path(tmp)
            self.emit_log("Extracting sample frames…")
            self.emit_progress(5)
            paths = extract_sample_jpegs(
                r.source_path,
                r.source_in_ms,
                r.source_out_ms,
                tdir,
                ffmpeg,
                sample_fps=r.sample_fps,
                max_frames=r.max_frames,
            )
            n = len(paths)
            if n == 0:
                log.warning("face_track: no frames extracted, using center")
                return FaceTrackResult(0.5, 0.5, 0, 0)
            xsv: list[float] = []
            ysv: list[float] = []
            n_face = 0
            for i, p in enumerate(paths):
                if self.is_cancel_requested:
                    raise RuntimeError("Cancelled")
                self.emit_log(f"Face detect {i+1}/{n}…")
                self.emit_progress(5 + int(90 * (i + 1) / max(1, n)))
                box = detect_face_box(p)
                if box.found:
                    cx, cy = box.center_norm()
                    xsv.append(cx)
                    ysv.append(cy)
                    n_face += 1
            if not xsv:
                log.warning("face_track: no face in any sample, using center crop")
                return FaceTrackResult(0.5, 0.5, n, 0)
            mx, my = median2(xsv, ysv)
            self.emit_progress(100)
            return FaceTrackResult(mx, my, n, n_face)
        finally:
            if tmp and Path(tmp).is_dir():
                try:
                    shutil.rmtree(tmp, ignore_errors=True)
                except OSError as exc:
                    log.debug("face_track rmtree: {}", exc)
