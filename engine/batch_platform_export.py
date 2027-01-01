"""Phase 13.2 — build multiple ``TimelineMergeExportRequest`` jobs for platform batch export.

Execution: enqueue each job on :class:`engine.render_queue.SequentialRenderRunner` with
:class:`engine.encode_export_worker.TimelineMergeExportWorker` (one encode at a time).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from engine.encode_export_worker import TimelineMergeExportRequest
from engine.export_presets import (
    ContainerFormat,
    ExportPreset,
    QualityPreset,
    ResolutionMode,
    VideoCodec,
)
from engine.project import TRACK_AUDIO, TRACK_VIDEO, ProjectModel

_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class BatchPlatformTarget:
    """One row in the batch dialog (YouTube, Shorts, …)."""

    id: str
    label: str
    subdir: str
    file_stem_suffix: str  # appended to base stem, e.g. "_youtube"
    preset: ExportPreset


# Presets aligned with ``PLATFORM_PRESETS`` / common upload sizes.
BATCH_PLATFORM_TARGETS: tuple[BatchPlatformTarget, ...] = (
    BatchPlatformTarget(
        "youtube",
        "YouTube — 1080p landscape (16:9)",
        "youtube",
        "_youtube_1080",
        ExportPreset(
            False,
            ContainerFormat.MP4,
            ResolutionMode.P1080,
            VideoCodec.H264,
            QualityPreset.MEDIUM,
        ),
    ),
    BatchPlatformTarget(
        "shorts",
        "YouTube Shorts / Reels / TikTok (9:16)",
        "shorts",
        "_vertical_1080x1920",
        ExportPreset(
            False,
            ContainerFormat.MP4,
            ResolutionMode.P1080x1920,
            VideoCodec.H264,
            QualityPreset.MEDIUM,
        ),
    ),
    BatchPlatformTarget(
        "instagram",
        "Instagram — 1:1 square (1080×1080)",
        "instagram",
        "_instagram_1080sq",
        ExportPreset(
            False,
            ContainerFormat.MP4,
            ResolutionMode.P1080x1080,
            VideoCodec.H264,
            QualityPreset.MEDIUM,
        ),
    ),
    BatchPlatformTarget(
        "twitter",
        "X (Twitter) — 1080p landscape",
        "x_twitter",
        "_x_1080",
        ExportPreset(
            False,
            ContainerFormat.MP4,
            ResolutionMode.P1080,
            VideoCodec.H264,
            QualityPreset.MEDIUM,
        ),
    ),
)


def _timeline_base_stem(project: ProjectModel) -> str:
    clips = sorted(
        (c for c in project.iter_clips() if c.track_id == TRACK_VIDEO),
        key=lambda c: c.timeline_start_ms,
    )
    if not clips:
        return "timeline"
    raw = Path(clips[0].source_path).stem
    s = _SLUG_RE.sub("_", raw).strip("._-") or "timeline"
    return s[:80]


def build_timeline_merge_batch_jobs(
    project: ProjectModel,
    base_out_dir: Path,
    selected_ids: frozenset[str],
) -> list[tuple[str, Path, TimelineMergeExportRequest]]:
    """Return ``(progress label, output path, request)`` for each selected platform."""
    from engine.pip_export import pip_bundle_for_main_video_clip
    from engine.text_clip import text_clips_for_video_export

    clips = sorted(
        [c for c in project.iter_clips() if c.track_id == TRACK_VIDEO],
        key=lambda c: c.timeline_start_ms,
    )
    if not clips:
        return []
    stem = _timeline_base_stem(project)
    audio_clips = tuple(
        sorted(
            [c for c in project.iter_clips() if c.track_id == TRACK_AUDIO],
            key=lambda c: c.timeline_start_ms,
        )
    )
    timeline_duration_ms = project.duration_ms
    pip_single = (
        pip_bundle_for_main_video_clip(project, clips[0]) if len(clips) == 1 else None
    )
    text_single = (
        tuple(text_clips_for_video_export(project, clips[0]))
        if len(clips) == 1
        else ()
    )
    track_settings = project.track_settings_snapshot()

    out: list[tuple[str, Path, TimelineMergeExportRequest]] = []
    for t in BATCH_PLATFORM_TARGETS:
        if t.id not in selected_ids:
            continue
        sub = base_out_dir / t.subdir
        out_path = sub / f"{stem}{t.file_stem_suffix}.mp4"
        pre = t.preset
        if pre.stream_copy:
            pre = ExportPreset(
                False,
                pre.container,
                pre.resolution,
                pre.video_codec,
                pre.quality,
            )
        req = TimelineMergeExportRequest(
            clips=tuple(clips),
            preset=pre,
            output_path=out_path,
            audio_clips=audio_clips,
            timeline_duration_ms=timeline_duration_ms,
            track_settings=track_settings,
            pip=pip_single,
            text_clips=text_single,
        )
        out.append((t.label, out_path, req))
    return out
