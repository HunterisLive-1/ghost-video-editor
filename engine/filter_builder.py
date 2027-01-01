"""Compose FFmpeg ``-vf`` fragments from clip keyframes (Phase 5.4)."""

from __future__ import annotations

import math
from pathlib import Path

from engine.effects import build_effects_vf
from engine.export_presets import (
    ExportPreset,
    ResolutionMode,
    vertical_short_face_center_crop,
)
from engine.keyframe import PROP_OPACITY, PROP_ZOOM
from engine.lut_catalog import resolve_lut_path
from engine.project import ChromaKeySettings, Clip
from utils.logger import log


def _vf_commas(fragment: str) -> str:
    """Escape commas inside a single ``-vf`` graph node (before joining nodes with ``,``)."""
    return fragment.replace(",", r"\,")


def _piecewise_linear_expr(var: str, knots: list[float], vals: list[float]) -> str:
    """Nested ``if`` chain for piecewise linear interpolation, flat past ends."""
    if not knots or not vals or len(knots) != len(vals):
        return "1"
    if len(vals) == 1:
        return f"{float(vals[0]):.10f}"

    def lerp_expr(t0: float, t1: float, v0: float, v1: float) -> str:
        dt = t1 - t0
        if abs(dt) < 1e-12:
            return f"{float(v0):.10f}"
        return (
            f"({float(v0):.10f})+(({float(v1):.10f})-({float(v0):.10f}))*"
            f"(({var}-({t0:.10f}))/({dt:.10f}))"
        )

    expr: str = f"{float(vals[-1]):.10f}"
    for k in range(len(knots) - 2, -1, -1):
        le = lerp_expr(knots[k], knots[k + 1], vals[k], vals[k + 1])
        expr = f"if(lt({var},{knots[k + 1]:.10f}),{le},{expr})"
    expr = f"if(lt({var},{knots[0]:.10f}),{float(vals[0]):.10f},{expr})"
    return expr


def build_opacity_geq_chain(clip: Clip) -> str | None:
    """Fade via luma/chroma multiply (clip-relative ``T`` in seconds)."""
    tr = clip.keyframe_tracks.get(PROP_OPACITY)
    if tr is None or not tr.keyframes:
        return None
    s = tr.sorted()
    knots = [float(k.time_ms) / 1000.0 for k in s.keyframes]
    vals = [float(k.value) for k in s.keyframes]
    e = _piecewise_linear_expr("T", knots, vals)
    e = f"clip(0,1,{e})"
    chain = (
        f"geq=lum=clip(0,255,lum(X,Y)*({e})):cb=clip(0,255,cb(X,Y)*({e}))"
        f":cr=clip(0,255,cr(X,Y)*({e}))"
    )
    return _vf_commas(chain)


def build_zoompan_expr(clip: Clip, *, fps: float = 30.0) -> str | None:
    """``zoompan`` ``z=`` expression in terms of output frame index ``on``."""
    tr = clip.keyframe_tracks.get(PROP_ZOOM)
    if tr is None or not tr.keyframes:
        return None
    s = tr.sorted()
    knots_on = [float(k.time_ms) / 1000.0 * fps for k in s.keyframes]
    vals = [max(1.0, float(k.value)) for k in s.keyframes]
    return f"max(1,{_piecewise_linear_expr('on', knots_on, vals)})"


def _ffmpeg_file_uri(path: Path) -> str:
    """Path as ``lut3d=file=`` value: escape ``C:`` and wrap if spaces."""
    s = path.resolve().as_posix()
    if len(s) > 1 and s[1] == ":":
        s = s[0] + r"\:" + s[2:]
    if " " in s:
        return "'" + s + "'"
    return s


def _lut3d_filter_for_clip(clip: Clip) -> str | None:
    cs = clip.color_settings
    if not cs.lut_id:
        return None
    path = resolve_lut_path(cs.lut_id)
    if path is None:
        log.warning("LUT id {!r} not found on disk; skipping lut3d", cs.lut_id)
        return None
    fpath = _ffmpeg_file_uri(path)
    seg = f"lut3d=file={fpath}:interp=tetrahedral"
    return _vf_commas(seg)


def build_color_grading_filters(clip: Clip | None) -> str | None:
    """``eq`` → ``hue`` → ``lut3d`` when clip has non-default color or a LUT."""
    if clip is None:
        return None
    cs = clip.color_settings
    parts: list[str] = []
    if (
        abs(cs.brightness) > 1e-6
        or abs(cs.contrast - 1.0) > 1e-6
        or abs(cs.saturation - 1.0) > 1e-6
    ):
        seg = (
            f"eq=brightness={cs.brightness:.6f}:contrast={cs.contrast:.6f}"
            f":saturation={cs.saturation:.6f}"
        )
        parts.append(seg)
    if abs(cs.hue_degrees) > 1e-3:
        rad = cs.hue_degrees * math.pi / 180.0
        parts.append(f"hue=h={rad:.8f}")
    l = _lut3d_filter_for_clip(clip)
    if l:
        parts.append(l)
    return ",".join(parts) if parts else None


def build_chromakey_from_settings(ck: ChromaKeySettings) -> str | None:
    """Key out a color (after scale, before color grade)."""
    if not ck.enabled:
        return None
    hx = "".join(c for c in ck.key_hex.lower() if c in "0123456789abcdef")
    if len(hx) != 6:
        log.warning("Invalid chroma key_hex {!r}; expected 6 hex digits", ck.key_hex)
        return None
    sim = max(1e-5, min(1.0, float(ck.similarity)))
    blend = max(0.0, min(1.0, float(ck.blend)))
    seg = f"chromakey=0x{hx}:{sim:.6f}:{blend:.6f}"
    return _vf_commas(seg)


def build_chromakey_filter(clip: Clip | None) -> str | None:
    if clip is None:
        return None
    return build_chromakey_from_settings(clip.chroma_key_settings)


def build_zoompan_filter(clip: Clip, *, fps: float = 30.0) -> str | None:
    """Full ``zoompan`` filter, or ``None`` if no zoom keyframes."""
    zexpr = build_zoompan_expr(clip, fps=fps)
    if not zexpr:
        return None
    dur_s = max(0.001, (clip.source_out_ms - clip.source_in_ms) / 1000.0)
    d_frames = max(1, int(round(dur_s * fps)) + 2)
    seg = (
        f"zoompan=z='{zexpr}':x='in_w/2-(in_w/zoom/2)':y='in_h/2-(in_h/zoom/2)'"
        f":d={d_frames}:fps={fps}"
    )
    return _vf_commas(seg)


def build_keyframe_video_filters(
    clip: Clip | None,
    preset: ExportPreset,
    *,
    apply_preset_resolution: bool = True,
) -> str | None:
    """Order: zoompan → scale → chromakey → color → effects → opacity (geq)."""
    if clip is None:
        return preset.video_filter() if apply_preset_resolution else None
    parts: list[str] = []
    zf = build_zoompan_filter(clip)
    if zf:
        parts.append(zf)
    sc: str | None = None
    if apply_preset_resolution:
        if (
            clip.face_focus_x is not None
            and clip.face_focus_y is not None
            and preset.resolution
            in (ResolutionMode.P1080x1920, ResolutionMode.P720x1280)
        ):
            try:
                sc = vertical_short_face_center_crop(
                    preset.resolution,
                    clip.face_focus_x,
                    clip.face_focus_y,
                )
            except ValueError:
                sc = preset.video_filter()
        else:
            sc = preset.video_filter()
    if sc:
        parts.append(sc)
    ck = build_chromakey_filter(clip)
    if ck:
        parts.append(ck)
    cg = build_color_grading_filters(clip)
    if cg:
        parts.append(cg)
    ef = build_effects_vf(clip.effects)
    if ef:
        parts.append(ef)
    op = build_opacity_geq_chain(clip)
    if op:
        parts.append(op)
    return ",".join(parts) if parts else None


def any_clip_has_keyframes(clips: list[Clip]) -> bool:
    return bool(clips) and any(c.keyframe_tracks for c in clips)


def any_clip_has_color_grade(clips: list[Clip]) -> bool:
    return bool(clips) and any(
        not c.color_settings.is_default() for c in clips
    )


def any_clip_has_effects(clips: list[Clip]) -> bool:
    return bool(clips) and any(c.effects for c in clips)


def any_clip_has_chroma_key(clips: list[Clip]) -> bool:
    return bool(clips) and any(
        c.chroma_key_settings.enabled for c in clips
    )


def clip_has_export_look_warnings(clips: list[Clip]) -> bool:
    return (
        any_clip_has_keyframes(clips)
        or any_clip_has_color_grade(clips)
        or any_clip_has_effects(clips)
        or any_clip_has_chroma_key(clips)
    )
