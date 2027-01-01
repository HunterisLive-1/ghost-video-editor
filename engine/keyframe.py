"""Keyframe tracks for per-clip animated properties (Phase 5.4)."""

from __future__ import annotations

from dataclasses import dataclass


PROP_OPACITY = "opacity"  # 0=invisible, 1=full (multiplies luma in export)
PROP_ZOOM = "zoom"  # 1=identity, >1 zoom in (center crop feel via zoompan)


@dataclass(frozen=True)
class Keyframe:
    """Milliseconds from ``clip.source_in_ms`` along the exported trim (matches FFmpeg ``T`` after ``-ss``)."""

    time_ms: int
    value: float


@dataclass(frozen=True)
class KeyframeTrack:
    keyframes: tuple[Keyframe, ...] = ()

    def sorted(self) -> KeyframeTrack:
        return KeyframeTrack(
            tuple(sorted(self.keyframes, key=lambda k: (k.time_ms, k.value)))
        )

    def value_at(self, time_ms: float, *, default: float) -> float:
        """Piecewise linear interpolation; before first / after last holds endpoint."""
        kfs = self.sorted().keyframes
        if not kfs:
            return default
        t = float(time_ms)
        if t <= kfs[0].time_ms:
            return float(kfs[0].value)
        if t >= kfs[-1].time_ms:
            return float(kfs[-1].value)
        for i in range(len(kfs) - 1):
            k0, k1 = kfs[i], kfs[i + 1]
            if k0.time_ms <= t <= k1.time_ms:
                span = float(k1.time_ms - k0.time_ms)
                if span < 1e-9:
                    return float(k0.value)
                u = (t - float(k0.time_ms)) / span
                return float(k0.value) + u * (float(k1.value) - float(k0.value))
        return float(kfs[-1].value)

    def split_at(self, split_source_offset_ms: int) -> tuple[KeyframeTrack, KeyframeTrack]:
        """Split at source offset ms (``split_source_ms - clip.source_in_ms``)."""
        kfs = self.sorted().keyframes
        left: list[Keyframe] = []
        right: list[Keyframe] = []
        for k in kfs:
            if k.time_ms < split_source_offset_ms:
                left.append(k)
            elif k.time_ms > split_source_offset_ms:
                right.append(
                    Keyframe(
                        time_ms=k.time_ms - split_source_offset_ms,
                        value=k.value,
                    )
                )
            else:
                right.append(Keyframe(time_ms=0, value=k.value))
        return KeyframeTrack(tuple(left)), KeyframeTrack(tuple(right))
