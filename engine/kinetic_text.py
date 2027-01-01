"""Phase 12.2 — map words to beat times (timeline ms) for kinetic drawtext export."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from engine.beat_detector import beat_times_ms

if TYPE_CHECKING:
    from engine.project import Clip


def split_words(text: str) -> list[str]:
    return [w for w in re.split(r"\s+", (text or "").strip()) if w]


def _audio_beat_to_timeline_ms(clip: Clip, source_beat_ms: int) -> int:
    """Map a time in the source file (ms) to an absolute timeline ms on the audio clip."""
    t_rel = source_beat_ms - clip.source_in_ms
    s = clip.speed
    if abs(s) < 1e-9:
        s = 1.0
    if s > 0:
        return int(clip.timeline_start_ms + t_rel / s)
    abs_s = abs(s)
    return int(clip.timeline_start_ms - t_rel / abs_s)


def beats_on_timeline_from_audio(clip: Clip) -> list[int]:
    """Beat times (absolute timeline ms) that fall within the audio clip, sorted."""
    raw = beat_times_ms(clip.source_path)
    out: list[int] = []
    for b in raw:
        if clip.source_in_ms <= b < clip.source_out_ms:
            out.append(_audio_beat_to_timeline_ms(clip, b))
    return sorted({x for x in out})


@dataclass(frozen=True)
class KineticLayout:
    """Word timings relative to the text clip start (0..duration)."""

    words: tuple[tuple[str, int, int], ...]
    used_source: str  # "markers" | "file" | "even"


def compute_kinetic_layout(
    text: str,
    text_start_ms: int,
    text_duration_ms: int,
    *,
    audio_clip: Clip | None = None,
    use_timeline_beat_markers: bool = False,
    project_beat_markers_ms: list[int] | None = None,
) -> KineticLayout:
    """Build per-word (start, end) offsets in ms relative to the kinetic text clip."""
    words = split_words(text)
    if not words:
        return KineticLayout(words=tuple(), used_source="even")

    t0 = int(text_start_ms)
    d = max(1, int(text_duration_ms))
    t1 = t0 + d

    beat_times_tl: list[int] = []
    used = "even"

    if use_timeline_beat_markers:
        bsrc = list(project_beat_markers_ms or [])
        beat_times_tl = sorted(b for b in bsrc if t0 <= b < t1)
        if beat_times_tl:
            used = "markers"

    if not beat_times_tl and audio_clip is not None and audio_clip.source_path.is_file():
        beat_times_tl = [
            b for b in beats_on_timeline_from_audio(audio_clip) if t0 <= b < t1
        ]
        if len(beat_times_tl) >= 1:
            used = "file"

    n = len(words)
    cuts: list[int] = _build_time_cuts(t0, t1, n, beat_times_tl)
    out: list[tuple[str, int, int]] = []
    for i, w in enumerate(words):
        a, b = cuts[i], cuts[i + 1]
        rel0 = max(0, a - t0)
        rel1 = max(rel0 + 1, b - t0)
        rel1 = min(d, rel1)
        out.append((w, rel0, rel1))
    return KineticLayout(words=tuple(out), used_source=used)


def _build_time_cuts(
    t0: int, t1: int, n_words: int, beat_timeline_ms: list[int],
) -> list[int]:
    """Return n_words+1 monotonic cut points in [t0, t1] (absolute timeline)."""
    d = t1 - t0
    n = max(1, n_words)
    b = sorted({x for x in beat_timeline_ms if t0 < x < t1})
    inner_needed = n - 1
    if inner_needed <= 0:
        return [t0, t1]
    if len(b) >= inner_needed:
        inner = b[:inner_needed]
    else:
        return [t0 + (d * i) // n for i in range(n + 1)]

    cuts = [t0] + inner + [t1]
    for i in range(1, len(cuts)):
        if cuts[i] <= cuts[i - 1]:
            cuts[i] = cuts[i - 1] + 1
    cuts[-1] = t1
    return cuts
