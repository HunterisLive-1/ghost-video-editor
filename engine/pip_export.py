"""Picture-in-picture overlap for single-main export (Phase 6.4)."""

from __future__ import annotations

from dataclasses import dataclass

from engine.project import TRACK_OVERLAY, TRACK_VIDEO, Clip, ProjectModel


@dataclass
class PipExportBundle:
    """Second-input trim + overlay window on the exported main clip timeline."""

    overlay_clip: Clip
    overlay_source_in_ms: int
    overlay_source_out_ms: int
    enable_start_s: float
    enable_end_s: float


def _timeline_to_output_seconds(main: Clip, tl_ms: int) -> float:
    span_ms = max(1, main.source_out_ms - main.source_in_ms)
    dur_ms = max(1, main.duration_ms)
    rel = (tl_ms - main.timeline_start_ms) / dur_ms
    t = rel * (span_ms / 1000.0)
    return max(0.0, min(span_ms / 1000.0, t))


def pip_bundle_for_main_video_clip(
    model: ProjectModel,
    main: Clip,
) -> PipExportBundle | None:
    """First overlapping OVERLAY clip, if any, with trims and enable window in output seconds."""
    if main.track_id != TRACK_VIDEO:
        return None
    overlays = sorted(
        model.clips_on_track(TRACK_OVERLAY),
        key=lambda c: c.timeline_start_ms,
    )
    for ovl in overlays:
        ov_tl_start = max(main.timeline_start_ms, ovl.timeline_start_ms)
        ov_tl_end = min(main.timeline_end_ms, ovl.timeline_end_ms)
        if ov_tl_end <= ov_tl_start:
            continue
        enable_start = _timeline_to_output_seconds(main, ov_tl_start)
        enable_end = _timeline_to_output_seconds(main, ov_tl_end)
        if enable_end - enable_start < 0.05:
            continue
        o_in = ovl.source_ms_at_timeline(ov_tl_start)
        last_tl = max(ov_tl_start, ov_tl_end - 1)
        o_out = min(ovl.source_out_ms, ovl.source_ms_at_timeline(last_tl) + 1)
        o_out = max(o_out, o_in + 1)
        return PipExportBundle(
            overlay_clip=ovl,
            overlay_source_in_ms=o_in,
            overlay_source_out_ms=o_out,
            enable_start_s=enable_start,
            enable_end_s=enable_end,
        )
    return None


def project_has_overlay_clips(model: ProjectModel) -> bool:
    return bool(model.clips_on_track(TRACK_OVERLAY))
