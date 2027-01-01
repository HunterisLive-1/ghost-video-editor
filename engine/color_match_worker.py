"""Phase 11.3 — extract mid-frame stills, Gemini color match, apply ``ColorSettings``."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import suggest_color_match_settings
from engine.project import ColorSettings
from engine.reframe_worker import _extract_jpeg_frame
from engine.worker import BaseWorker
from utils.logger import log


def _mid_ms(source_in_ms: int, source_out_ms: int) -> int:
    lo = max(0, int(source_in_ms))
    hi = max(lo + 1, int(source_out_ms))
    return (lo + hi) // 2


def _clamp_color_settings(
    raw: dict[str, float], before: ColorSettings
) -> ColorSettings:
    b = max(-1.0, min(1.0, float(raw.get("brightness", 0.0))))
    c = max(0.1, min(2.0, float(raw.get("contrast", 1.0))))
    s = max(0.0, min(3.0, float(raw.get("saturation", 1.0))))
    h = max(-180.0, min(180.0, float(raw.get("hue_degrees", 0.0))))
    return ColorSettings(
        brightness=b,
        contrast=c,
        saturation=s,
        hue_degrees=h,
        lut_id=before.lut_id,
    )


@dataclass(frozen=True)
class ColorMatchRequest:
    target_clip_id: str
    ref_source_path: Path
    ref_in_ms: int
    ref_out_ms: int
    target_source_path: Path
    target_in_ms: int
    target_out_ms: int
    before_settings: ColorSettings


@dataclass(frozen=True)
class ColorMatchResult:
    target_clip_id: str
    settings: ColorSettings


class ColorMatchWorker(BaseWorker):
    def __init__(self, request: ColorMatchRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request

    def do_work(self) -> ColorMatchResult:
        req = self._req
        if not req.ref_source_path.is_file() or not req.target_source_path.is_file():
            raise FileNotFoundError("Color match: source media missing")
        r_mid = _mid_ms(req.ref_in_ms, req.ref_out_ms)
        t_mid = _mid_ms(req.target_in_ms, req.target_out_ms)
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled.")

        self.emit_progress(5)
        self.emit_log("Extracting reference frame…")
        with tempfile.TemporaryDirectory(prefix="gh_colormatch_") as td:
            tdir = Path(td)
            ref_jpg = tdir / "ref.jpg"
            tgt_jpg = tdir / "target.jpg"
            _extract_jpeg_frame(req.ref_source_path, r_mid, ref_jpg)
            if self.is_cancel_requested:
                raise RuntimeError("Cancelled.")
            self.emit_progress(30)
            self.emit_log("Extracting target frame…")
            _extract_jpeg_frame(req.target_source_path, t_mid, tgt_jpg)
            if self.is_cancel_requested:
                raise RuntimeError("Cancelled.")
            self.emit_progress(45)
            self.emit_log("Analyzing color match (Gemini)…")
            raw = suggest_color_match_settings(ref_jpg, tgt_jpg)
            settings = _clamp_color_settings(raw, req.before_settings)
            log.info("Color match result for {}: {}", req.target_clip_id, settings)
            self.emit_progress(100)
            return ColorMatchResult(target_clip_id=req.target_clip_id, settings=settings)
