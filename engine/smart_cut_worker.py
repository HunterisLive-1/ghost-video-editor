"""Smart Cut worker.

Runs FFmpeg ``silencedetect`` on the source file and converts each
detected silence into a ``CutSuggestion``. The result is handed to the
UI which lets the user review each suggestion (checkboxes) before
applying splits + deletes to the project model.

Phase 3 keeps this purely deterministic (silencedetect only). A future
pass can layer Gemini on top using ``ai.gemini_client.plan_smart_cut``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ai.gemini_client import CutSuggestion
from engine.silence_detect import detect_silences
from engine.worker import BaseWorker
from utils.logger import log


@dataclass(frozen=True)
class SmartCutRequest:
    source_path: Path
    clip_id: str
    noise_db: float = -30.0
    min_duration_s: float = 0.5
    pad_ms: int = 80


@dataclass(frozen=True)
class SmartCutResult:
    request: SmartCutRequest
    suggestions: list[CutSuggestion]


class SmartCutWorker(BaseWorker):
    def __init__(self, request: SmartCutRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request

    def do_work(self) -> SmartCutResult:
        req = self._request
        if not req.source_path.exists():
            raise FileNotFoundError(f"Source file not found: {req.source_path}")

        self.emit_progress(5)
        self.emit_log(f"Scanning {req.source_path.name} for silence...")

        ranges = detect_silences(
            req.source_path,
            noise_db=req.noise_db,
            min_duration_s=req.min_duration_s,
        )
        self.emit_progress(80)

        suggestions: list[CutSuggestion] = []
        pad = max(0, int(req.pad_ms))
        for r in ranges:
            start = max(0, r.start_ms + pad)
            end = max(start + 50, r.end_ms - pad)
            if end - start < 150:
                continue
            suggestions.append(
                CutSuggestion(
                    start_ms=start,
                    end_ms=end,
                    reason=f"silence ({(end - start) / 1000:.2f}s)",
                    confidence=1.0,
                    category="silence",
                )
            )

        log.info(
            "SmartCutWorker: {} raw silences -> {} suggestions",
            len(ranges),
            len(suggestions),
        )
        self.emit_progress(100)
        return SmartCutResult(request=req, suggestions=suggestions)
