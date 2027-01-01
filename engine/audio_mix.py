"""FFmpeg audio filter helpers for per-track volume / pan / mute / solo (Phase 5.3).

Phase 10 — export chain can also apply afftdn (noise reduction), 3-band EQ, and
EBU R128 loudnorm before the final volume/pan stage.
"""

from __future__ import annotations

import math

from engine.project import TrackSettings


def any_solo_active(
    video: TrackSettings, audio: TrackSettings, overlay: TrackSettings | None = None
) -> bool:
    o = bool(overlay and overlay.solo) if overlay is not None else False
    return bool(video.solo or audio.solo or o)


def effective_muted(ts: TrackSettings, any_solo: bool) -> bool:
    if ts.muted:
        return True
    if any_solo and not ts.solo:
        return True
    return False


def _eq_chain(ts: TrackSettings) -> str | None:
    b, m, t = ts.eq_bass_db, ts.eq_mid_db, ts.eq_treble_db
    if abs(b) < 0.05 and abs(m) < 0.05 and abs(t) < 0.05:
        return None
    return (
        f"equalizer=f=100:width_type=o:width=2:g={b:.2f},"
        f"equalizer=f=1000:width_type=o:width=2:g={m:.2f},"
        f"equalizer=f=10000:width_type=o:width=2:g={t:.2f}"
    )


def _noise_afftdn(ts: TrackSettings) -> str | None:
    if not ts.noise_reduce:
        return None
    s = max(0.0, min(100.0, ts.noise_strength))
    # Stronger strength → lower (more negative) noise floor = more reduction
    nf = -12.0 - (s * 0.28)
    return f"afftdn=nf={nf:.1f}"


def _loudnorm_segment(ts: TrackSettings) -> str | None:
    if not ts.loudnorm:
        return None
    return "loudnorm=I=-16:TP=-1.5:LRA=11:linear=true"


def _vol_pan_tail(ts: TrackSettings) -> str:
    """Stereo volume + pan (after aformat / FX)."""
    v = max(0.0, min(2.0, ts.volume))
    p = max(-1.0, min(1.0, ts.pan))
    if p <= 0:
        lm, rm = 1.0, 1.0 + p
    else:
        lm, rm = 1.0 - p, 1.0
    return (
        f"volume={v:.5f},"
        f"pan=stereo|c0={lm:.5f}*c0|c1={rm:.5f}*c1"
    )


def _has_fx(ts: TrackSettings) -> bool:
    if ts.noise_reduce or ts.loudnorm:
        return True
    if abs(ts.eq_bass_db) >= 0.05:
        return True
    if abs(ts.eq_mid_db) >= 0.05:
        return True
    if abs(ts.eq_treble_db) >= 0.05:
        return True
    return False


def _neutral_volume_pan(ts: TrackSettings) -> bool:
    return abs(ts.volume - 1.0) < 1e-3 and abs(ts.pan) < 1e-3


def volume_pan_filter(ts: TrackSettings) -> str:
    """Stereo in → stereo out: per-channel gain from pan, then global volume."""
    return f"aformat=channel_layouts=stereo,{_vol_pan_tail(ts)}"


def track_audio_filter(ts: TrackSettings, any_solo: bool) -> str | None:
    """Return FFmpeg ``filter`` chain for this track, or ``None`` if pass-through."""
    if effective_muted(ts, any_solo):
        return "volume=0"
    if not _has_fx(ts) and _neutral_volume_pan(ts):
        return None
    parts: list[str] = ["aformat=channel_layouts=stereo"]
    nr = _noise_afftdn(ts)
    if nr:
        parts.append(nr)
    eq = _eq_chain(ts)
    if eq:
        parts.append(eq)
    ln = _loudnorm_segment(ts)
    if ln:
        parts.append(ln)
    parts.append(_vol_pan_tail(ts))
    return ",".join(parts)


def linear_db_label(vol: float) -> str:
    """dBFS-style label for UI (0..2 → −∞ .. +6 dB approx)."""
    v = max(1e-6, min(2.0, vol))
    return f"{20.0 * math.log10(v):.1f} dB"
