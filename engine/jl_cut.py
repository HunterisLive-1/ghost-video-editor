"""J-cut / L-cut: offset clip audio on export (Phase 9.2)."""

from __future__ import annotations

from engine.project import Clip


def jl_audio_filter_suffix(clip: Clip | None) -> str | None:
    """
    Return FFmpeg audio filter chain segment for ``clip.audio_offset_ms``, or None.

    Positive ms: L-cut style — delay audio (audio continues over next shot).
    Negative ms: J-cut style — shift audio earlier in the mix (asetpts).
    """
    if clip is None:
        return None
    o = int(clip.audio_offset_ms)
    if o == 0:
        return None
    if o > 0:
        d = o
        return f"adelay={d}|{d}"
    d = -o
    sec = d / 1000.0
    return f"asetpts=expr=PTS-{sec}/TB"


def merge_jl_with_track_audio(base: str | None, clip: Clip | None) -> str | None:
    """Prepend J/L segment before track mixer / volume filter."""
    j = jl_audio_filter_suffix(clip)
    if not j and not base:
        return None
    if not j:
        return base
    if not base:
        return j
    return f"{j},{base}"
