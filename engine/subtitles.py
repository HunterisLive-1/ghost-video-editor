"""Subtitle data model + SubRip (.srt) writer.

Phase 3 feeds subtitles from Gemini back through this module as
``Segment`` objects. They can be exported verbatim or handed to the
burn-in worker which renders them onto a video with FFmpeg's
``subtitles`` filter.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence


@dataclass(frozen=True)
class Segment:
    """A single subtitle cue, timestamps in milliseconds."""

    start_ms: int
    end_ms: int
    text: str

    @property
    def duration_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)


def _format_srt_timestamp(ms: int) -> str:
    ms = max(0, int(ms))
    total_s, frac_ms = divmod(ms, 1000)
    m, s = divmod(total_s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{frac_ms:03d}"


def write_srt(segments: Sequence[Segment], output_path: Path) -> Path:
    """Write segments to ``output_path`` in SubRip (.srt) format."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for idx, seg in enumerate(segments, start=1):
        text = (seg.text or "").strip()
        if not text:
            continue
        lines.append(str(idx))
        lines.append(
            f"{_format_srt_timestamp(seg.start_ms)} --> {_format_srt_timestamp(seg.end_ms)}"
        )
        lines.append(text)
        lines.append("")
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path


def merge_short_segments(
    segments: Iterable[Segment],
    min_duration_ms: int = 300,
    max_gap_ms: int = 200,
) -> list[Segment]:
    """Stitch tiny Gemini segments so subtitles feel natural to read."""
    merged: list[Segment] = []
    for seg in segments:
        if not merged:
            merged.append(seg)
            continue
        last = merged[-1]
        gap = seg.start_ms - last.end_ms
        short = last.duration_ms < min_duration_ms
        if short and gap <= max_gap_ms:
            merged[-1] = Segment(
                start_ms=last.start_ms,
                end_ms=seg.end_ms,
                text=f"{last.text} {seg.text}".strip(),
            )
        else:
            merged.append(seg)
    return merged
