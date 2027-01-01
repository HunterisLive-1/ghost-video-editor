"""Phase 14.3 — sample frames, Gemini multi-face boxes, median region, FFmpeg blur+overlay export."""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
import tempfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import FaceBox, detect_all_faces
from engine.face_track import extract_sample_jpegs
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


def _even_px(n: int) -> int:
    n = max(2, int(n))
    return n - (n % 2)


def _median1(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    m = len(s) // 2
    if len(s) % 2:
        return s[m]
    return 0.5 * (s[m - 1] + s[m])


def _union(faces: tuple[FaceBox, ...]) -> FaceBox | None:
    if not faces:
        return None
    ax = min(f.x for f in faces)
    ay = min(f.y for f in faces)
    bx = max(f.x + f.w for f in faces)
    by = max(f.y + f.h for f in faces)
    w, h = max(0.0, bx - ax), max(0.0, by - ay)
    if w < 0.01 or h < 0.01:
        return None
    return FaceBox(ax, ay, w, h, found=True)


def _largest(faces: tuple[FaceBox, ...]) -> FaceBox | None:
    best: FaceBox | None = None
    best_a = 0.0
    for f in faces:
        a = f.w * f.h
        if a > best_a:
            best_a, best = a, f
    return best


def _pad_norm(x: float, y: float, w: float, h: float, pad: float = 0.08) -> tuple[float, float, float, float]:
    x2 = x - pad * w
    y2 = y - pad * h
    w2 = w * (1.0 + 2.0 * pad)
    h2 = h * (1.0 + 2.0 * pad)
    x2 = max(0.0, min(1.0 - w2, x2))
    y2 = max(0.0, min(1.0 - h2, y2))
    w2 = min(w2, 1.0 - x2)
    h2 = min(h2, 1.0 - y2)
    return x2, y2, w2, h2


@dataclass(frozen=True)
class FaceBlurRequest:
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    output_path: Path
    """Largest single face (stable) or union box of all detections (party shots)."""
    mode: str  # "largest" | "union"
    blur_power: int = 14
    sample_fps: float = 2.0
    max_frames: int = 20


@dataclass(frozen=True)
class FaceBlurResult:
    output_path: Path
    frames_sampled: int
    region: tuple[float, float, float, float]  # x,y,w,h norm


class FaceBlurWorker(BaseWorker):
    def __init__(self, request: FaceBlurRequest, parent=None) -> None:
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

    def do_work(self) -> FaceBlurResult:
        r = self._req
        if not r.source_path.is_file():
            raise FileNotFoundError(str(r.source_path))
        mode = (r.mode or "largest").lower()
        if mode not in ("largest", "union"):
            mode = "largest"
        blur = max(3, min(40, int(r.blur_power)))
        ff = get_ffmpeg_path()
        if not ff.is_file():
            raise RuntimeError(f"ffmpeg not found: {ff}")

        info = probe_media(r.source_path)
        iw = int(info.width or 1280)
        ih = int(info.height or 720)
        iw = max(16, iw)
        ih = max(16, ih)
        has_audio = bool(info.has_audio and info.duration_ms and info.duration_ms > 0)

        tmp: str | None = None
        try:
            tmp = tempfile.mkdtemp(prefix="ghost_face_blur_")
            tdir = Path(tmp)
            self.emit_log("Sampling frames for face detection…")
            self.emit_progress(2)
            paths = extract_sample_jpegs(
                r.source_path,
                r.source_in_ms,
                r.source_out_ms,
                tdir,
                ff,
                sample_fps=float(r.sample_fps),
                max_frames=int(r.max_frames),
            )
            n = len(paths)
            if n == 0:
                raise ValueError("Could not extract any frames for face detection.")
            boxes_norm: list[tuple[float, float, float, float]] = []
            for i, p in enumerate(paths):
                if self.is_cancel_requested:
                    raise RuntimeError("Cancelled")
                self.emit_log(f"Detecting faces {i + 1}/{n}…")
                self.emit_progress(4 + int(75 * (i + 1) / max(1, n)))
                raw = detect_all_faces(p)
                if not raw:
                    continue
                if mode == "union":
                    u = _union(raw)
                    face = u
                else:
                    face = _largest(raw)
                if face is None:
                    continue
                x, y, w, h = _pad_norm(face.x, face.y, face.w, face.h, 0.08)
                boxes_norm.append((x, y, w, h))
            if not boxes_norm:
                raise ValueError(
                    "No faces were detected in the sampled frames. "
                    "Try a clearer shot, or a longer trim."
                )
            xn = _median1([b[0] for b in boxes_norm])
            yn = _median1([b[1] for b in boxes_norm])
            wn = _median1([b[2] for b in boxes_norm])
            hn = _median1([b[3] for b in boxes_norm])
            cx = _even_px(int(iw * xn))
            cy = _even_px(int(ih * yn))
            cw = _even_px(int(iw * wn))
            ch = _even_px(int(ih * hn))
            if cw < 8 or ch < 8:
                raise ValueError("Computed blur region is too small.")
            dur = max(0.1, (r.source_out_ms - r.source_in_ms) / 1000.0)
            dur_str = f"{dur:.3f}"
            r.output_path.parent.mkdir(parents=True, exist_ok=True)

            fc = (
                f"[0:v]split=2[main][fb];"
                f"[fb]crop={cw}:{ch}:{cx}:{cy},boxblur={blur}[ble];"
                f"[main][ble]overlay={cx}:{cy}:shortest=1[outv]"
            )
            cmd: list[str] = [
                str(ff),
                "-y",
                "-hide_banner",
                "-loglevel",
                "info",
                "-ss",
                _ms_to_ffmpeg_time(int(r.source_in_ms)),
                "-i",
                str(r.source_path),
                "-t",
                dur_str,
                "-filter_complex",
                fc,
                "-map",
                "[outv]",
            ]
            if has_audio:
                cmd.extend(["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k"])
            else:
                cmd.append("-an")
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
                    "-movflags",
                    "+faststart",
                    "-progress",
                    "pipe:2",
                    str(r.output_path),
                ]
            )
            self.emit_log("Encoding blurred video…")
            self.emit_progress(85)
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
            tail: deque[str] = deque(maxlen=25)
            span_ms = max(1, int(r.source_out_ms - r.source_in_ms))
            assert self._process.stderr is not None
            for line in self._process.stderr:
                line = line.rstrip("\r\n")
                if not line:
                    continue
                m = _PROGRESS_RE.match(line)
                if m:
                    k, v = m.group(1), m.group(2).strip()
                    if k == "out_time_ms":
                        try:
                            out_ms = int(v) // 1000
                            p = 85 + int(15 * out_ms / span_ms)
                            self.emit_progress(min(100, p))
                        except ValueError:
                            pass
                    elif k == "progress" and v == "end":
                        self.emit_progress(100)
                else:
                    tail.append(line)
                if self.is_cancel_requested:
                    try:
                        if self._process.poll() is None:
                            self._process.terminate()
                    except Exception:
                        pass
                    raise RuntimeError("Cancelled")
            code = self._process.wait()
            if code != 0:
                err = "\n".join(tail) or f"exit {code}"
                raise RuntimeError(f"FFmpeg failed:\n{err[:1200]}")
        finally:
            if tmp and Path(tmp).is_dir():
                try:
                    shutil.rmtree(tmp, ignore_errors=True)
                except OSError as exc:
                    log.debug("face_blur rmtree: {}", exc)
        if not r.output_path.is_file() or r.output_path.stat().st_size < 2:
            raise RuntimeError("Output was not created.")
        self.emit_progress(100)
        return FaceBlurResult(
            output_path=r.output_path,
            frames_sampled=n,
            region=(xn, yn, wn, hn),
        )
