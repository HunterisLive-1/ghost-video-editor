"""Phase 13.4 — background Gemini call for `SEOMetadata`."""

from __future__ import annotations

from dataclasses import dataclass

from ai.gemini_client import SEOMetadata, generate_seo_metadata
from engine.worker import BaseWorker


@dataclass(frozen=True)
class SeoMetadataRequest:
    transcript: str
    platform: str


class SeoMetadataWorker(BaseWorker):
    def __init__(self, request: SeoMetadataRequest, parent=None) -> None:
        super().__init__(parent)
        self._req = request

    def do_work(self) -> SEOMetadata:
        self.emit_log("Generating SEO metadata…")
        self.emit_progress(0)
        out = generate_seo_metadata(
            self._req.transcript,
            platform=self._req.platform,
        )
        if self.is_cancel_requested:
            raise RuntimeError("Cancelled")
        self.emit_progress(100)
        return out
