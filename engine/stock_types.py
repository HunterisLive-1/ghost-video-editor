"""Shared records for stock / royalty-free media (Phase 8.4)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StockMediaItem:
    """One row from Pexels or Pixabay search (video or audio)."""

    stable_id: str
    title: str
    preview_url: str
    download_url: str
    provider: str  # "pexels" | "pixabay"
    media_kind: str  # "video" | "audio"
    duration_sec: float | None = None
