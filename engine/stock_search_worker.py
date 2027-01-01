"""Background stock media search (Pexels + Pixabay) — Phase 8.4."""

from __future__ import annotations

from dataclasses import dataclass

import engine.pexels_client as pexels_client
import engine.pixabay_client as pixabay_client
from engine.stock_types import StockMediaItem
from engine.worker import BaseWorker


@dataclass(frozen=True)
class StockSearchRequest:
    category: str  # "broll" | "music" | "sfx"
    query: str


class StockSearchWorker(BaseWorker):
    def __init__(self, request: StockSearchRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request

    def do_work(self) -> list[StockMediaItem]:
        req = self._request
        q = (req.query or "").strip() or "nature"
        cat = (req.category or "broll").lower()

        if cat == "broll":
            self.emit_log("Searching stock video (Pexels + Pixabay)…")
            self.emit_progress(5)
            items: list[StockMediaItem] = []
            items.extend(pexels_client.search_videos(q))
            self.emit_progress(45)
            items.extend(pixabay_client.search_videos(q))
            self.emit_progress(100)
            return items

        if cat == "music":
            self.emit_log("Searching Pixabay music…")
            self.emit_progress(20)
            out = pixabay_client.search_audio(q, media_type="music")
            self.emit_progress(100)
            return out

        if cat == "sfx":
            self.emit_log("Searching Pixabay sound effects…")
            self.emit_progress(20)
            out = pixabay_client.search_audio(q, media_type="sound_effects")
            self.emit_progress(100)
            return out

        return []
