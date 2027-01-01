"""User-facing export presets for re-encoded timeline / clip exports.

Phase 2 only used stream copy (``-c copy``). Phase 4 adds controlled
re-encodes: MP4 (H.264 / HEVC) and WebM (VP9), optional downscale to
1080p or 4K, and CRF-style quality steps.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ContainerFormat(str, Enum):
    MP4 = "mp4"
    WEBM = "webm"


class ResolutionMode(str, Enum):
    SOURCE = "source"
    P1080 = "1080"
    P2160 = "2160"
    # Platform targets (Phase 8.1)
    P1080x1920 = "1080x1920"
    P720x1280 = "720x1280"
    P1920x1080 = "1920x1080"
    P1080x1080 = "1080x1080"


class VideoCodec(str, Enum):
    H264 = "h264"
    HEVC = "hevc"
    VP9 = "vp9"


class QualityPreset(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    FAST = "fast"


# CRF-ish values per codec (lower = better quality, larger files)
_CRF: dict[tuple[VideoCodec, QualityPreset], int] = {
    (VideoCodec.H264, QualityPreset.HIGH): 18,
    (VideoCodec.H264, QualityPreset.MEDIUM): 20,
    (VideoCodec.H264, QualityPreset.FAST): 23,
    (VideoCodec.HEVC, QualityPreset.HIGH): 22,
    (VideoCodec.HEVC, QualityPreset.MEDIUM): 24,
    (VideoCodec.HEVC, QualityPreset.FAST): 28,
    (VideoCodec.VP9, QualityPreset.HIGH): 28,
    (VideoCodec.VP9, QualityPreset.MEDIUM): 32,
    (VideoCodec.VP9, QualityPreset.FAST): 35,
}


@dataclass(frozen=True)
class ExportPreset:
    """FFmpeg-oriented export configuration."""

    stream_copy: bool
    container: ContainerFormat
    resolution: ResolutionMode
    video_codec: VideoCodec
    quality: QualityPreset

    def suggested_extension(self) -> str:
        if self.stream_copy:
            return ".mp4"
        return ".webm" if self.container == ContainerFormat.WEBM else ".mp4"

    def crf(self) -> int:
        return _CRF[(self.video_codec, self.quality)]

    def video_filter(self) -> str | None:
        if self.resolution == ResolutionMode.SOURCE:
            return None
        if self.resolution == ResolutionMode.P1080:
            return "scale=-2:1080:force_original_aspect_ratio=decrease"
        if self.resolution == ResolutionMode.P2160:
            return "scale=-2:2160:force_original_aspect_ratio=decrease"
        if self.resolution == ResolutionMode.P1080x1920:
            return (
                "scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920:(iw-1080)/2:(ih-1920)/2"
            )
        if self.resolution == ResolutionMode.P720x1280:
            return (
                "scale=720:1280:force_original_aspect_ratio=increase,"
                "crop=720:1280:(iw-720)/2:(ih-1280)/2"
            )
        if self.resolution == ResolutionMode.P1920x1080:
            return (
                "scale=1920:1080:force_original_aspect_ratio=decrease,"
                "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:black"
            )
        if self.resolution == ResolutionMode.P1080x1080:
            return (
                "scale=1080:1080:force_original_aspect_ratio=increase,"
                "crop=1080:1080:(iw-1080)/2:(ih-1080)/2"
            )
        return None


def vertical_short_face_center_crop(
    mode: ResolutionMode,
    focus_x: float,
    focus_y: float,
) -> str:
    """9:16 / vertical crop with subject bias (``focus_*`` in 0..1). Phase 13.1."""
    fx = max(0.0, min(1.0, float(focus_x)))
    fy = max(0.0, min(1.0, float(focus_y)))
    if mode == ResolutionMode.P1080x1920:
        tw, th = 1080, 1920
    elif mode == ResolutionMode.P720x1280:
        tw, th = 720, 1280
    else:
        raise ValueError(f"vertical_short_face_center_crop: unsupported mode {mode!r}")
    hx, hy = tw // 2, th // 2
    xs = f"max(0\\,min(iw-{tw}\\,iw*{fx:.8f}-{hx}))"
    ys = f"max(0\\,min(ih-{th}\\,ih*{fy:.8f}-{hy}))"
    return (
        f"scale={tw}:{th}:force_original_aspect_ratio=increase,"
        f"crop={tw}:{th}:{xs}:{ys}"
    )


def preset_nominal_frame_size(preset: ExportPreset) -> tuple[int, int] | None:
    """Approximate output frame for aspect-ratio hints (re-encode only)."""
    if preset.stream_copy or preset.resolution == ResolutionMode.SOURCE:
        return None
    r = preset.resolution
    if r == ResolutionMode.P1080:
        return (1920, 1080)
    if r == ResolutionMode.P2160:
        return (3840, 2160)
    if r == ResolutionMode.P1080x1920:
        return (1080, 1920)
    if r == ResolutionMode.P720x1280:
        return (720, 1280)
    if r == ResolutionMode.P1920x1080:
        return (1920, 1080)
    if r == ResolutionMode.P1080x1080:
        return (1080, 1080)
    return None


def preset_targets_vertical_short(preset: ExportPreset) -> bool:
    """True for common short-form vertical targets (Shorts / TikTok class)."""
    if preset.stream_copy:
        return False
    return preset.resolution in (
        ResolutionMode.P1080x1920,
        ResolutionMode.P720x1280,
    )


def describe_preset_vs_source_aspect(
    preset: ExportPreset,
    source_wh: tuple[int, int] | None,
) -> str | None:
    if source_wh is None or preset.stream_copy:
        return None
    tgt = preset_nominal_frame_size(preset)
    if tgt is None:
        return None
    sw, sh = source_wh
    tw, th = tgt
    if sw <= 0 or sh <= 0 or tw <= 0 or th <= 0:
        return None
    src_asp = sw / sh
    tgt_asp = tw / th
    if abs(src_asp - tgt_asp) < 0.08:
        return None
    if tgt_asp < 1.0 and src_asp > 1.2:
        return (
            f"Source is landscape (~{sw}×{sh}); export is portrait ({tw}×{th}). "
            "Expect heavy side cropping."
        )
    if tgt_asp > 1.2 and src_asp < 1.0:
        return (
            f"Source is portrait (~{sw}×{sh}); export is landscape ({tw}×{th}). "
            "Expect top/bottom padding or cropping."
        )
    return (
        f"Aspect ratio changes from source (~{sw}×{sh}) to export ({tw}×{th}). "
        "Verify framing in the output."
    )


def describe_shorts_duration_notice(
    preset: ExportPreset,
    timeline_duration_ms: int | None,
) -> str | None:
    if timeline_duration_ms is None or timeline_duration_ms <= 60_000:
        return None
    if not preset_targets_vertical_short(preset):
        return None
    sec = timeline_duration_ms / 1000.0
    return (
        f"Timeline is about {sec:.0f}s. YouTube Shorts must be ≤60s; "
        "check limits for other vertical platforms."
    )


@dataclass(frozen=True)
class PlatformExportRecipe:
    """Named preset for a hosting platform (Phase 8.1)."""

    id: str
    label: str
    description: str
    preset: ExportPreset


PLATFORM_PRESETS: tuple[PlatformExportRecipe, ...] = (
    PlatformExportRecipe(
        "youtube_1080",
        "YouTube — 1080p",
        "H.264 MP4, fit inside 1080p height (typical 16:9 uploads).",
        ExportPreset(
            False,
            ContainerFormat.MP4,
            ResolutionMode.P1080,
            VideoCodec.H264,
            QualityPreset.MEDIUM,
        ),
    ),
    PlatformExportRecipe(
        "youtube_4k",
        "YouTube — 4K",
        "H.264 MP4, fit inside 2160p height.",
        ExportPreset(
            False,
            ContainerFormat.MP4,
            ResolutionMode.P2160,
            VideoCodec.H264,
            QualityPreset.HIGH,
        ),
    ),
    PlatformExportRecipe(
        "youtube_shorts",
        "YouTube Shorts / TikTok / Reels",
        "1080×1920 vertical H.264 — center crop to fill frame.",
        ExportPreset(
            False,
            ContainerFormat.MP4,
            ResolutionMode.P1080x1920,
            VideoCodec.H264,
            QualityPreset.MEDIUM,
        ),
    ),
    PlatformExportRecipe(
        "tiktok_720",
        "TikTok (720×1280)",
        "Lighter vertical encode for slower devices.",
        ExportPreset(
            False,
            ContainerFormat.MP4,
            ResolutionMode.P720x1280,
            VideoCodec.H264,
            QualityPreset.MEDIUM,
        ),
    ),
    PlatformExportRecipe(
        "twitter_1080",
        "X (Twitter) — 1080p",
        "H.264 MP4 landscape-friendly 1080p.",
        ExportPreset(
            False,
            ContainerFormat.MP4,
            ResolutionMode.P1080,
            VideoCodec.H264,
            QualityPreset.MEDIUM,
        ),
    ),
    PlatformExportRecipe(
        "instagram_square",
        "Instagram — 1:1 (1080×1080)",
        "H.264 MP4 square center crop (feed / posts).",
        ExportPreset(
            False,
            ContainerFormat.MP4,
            ResolutionMode.P1080x1080,
            VideoCodec.H264,
            QualityPreset.MEDIUM,
        ),
    ),
    PlatformExportRecipe(
        "web_vp9",
        "Web preview (VP9)",
        "WebM VP9 + Opus at 1080p height.",
        ExportPreset(
            False,
            ContainerFormat.WEBM,
            ResolutionMode.P1080,
            VideoCodec.VP9,
            QualityPreset.MEDIUM,
        ),
    ),
)


def default_preset() -> ExportPreset:
    return ExportPreset(
        stream_copy=False,
        container=ContainerFormat.MP4,
        resolution=ResolutionMode.P1080,
        video_codec=VideoCodec.H264,
        quality=QualityPreset.MEDIUM,
    )


def preset_for_webm(vp9_quality: QualityPreset = QualityPreset.MEDIUM) -> ExportPreset:
    return ExportPreset(
        stream_copy=False,
        container=ContainerFormat.WEBM,
        resolution=ResolutionMode.P1080,
        video_codec=VideoCodec.VP9,
        quality=vp9_quality,
    )
