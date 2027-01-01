"""GIF / WebP sticker helpers for overlay track import and export (Phase 7.4)."""

from __future__ import annotations

from pathlib import Path

from engine.project import TRACK_OVERLAY, Clip

STICKER_SUFFIXES = frozenset({".gif", ".webp"})


def path_looks_like_sticker(path: Path | str) -> bool:
    return Path(path).suffix.lower() in STICKER_SUFFIXES


def overlay_clip_should_loop_for_export(clip: Clip) -> bool:
    if clip.track_id != TRACK_OVERLAY:
        return False
    if not path_looks_like_sticker(clip.source_path):
        return False
    return bool(clip.sticker_settings.loop)
