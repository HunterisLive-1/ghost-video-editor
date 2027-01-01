"""Timeline text titles for FFmpeg ``drawtext`` (Phase 7.1)."""

from __future__ import annotations

import copy
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from utils.paths import APP_ROOT

if TYPE_CHECKING:
    from engine.project import Clip, ProjectModel


@dataclass
class TextAnimation:
    """Opacity envelope vs export timeline ``t`` (seconds)."""

    kind: str = "fade_in"  # none | fade_in | fade_out | fade_in_out
    fade_in_ms: int = 500
    fade_out_ms: int = 500


@dataclass
class TextClip:
    id: str
    text: str
    timeline_start_ms: int
    duration_ms: int
    font_family: str = "Arial"
    font_file: str | None = None
    font_size: int = 52
    font_color: str = "white"
    box: int = 1
    box_color: str = "black@0.45"
    x_expr: str = "(w-text_w)/2"
    y_expr: str = "(h-text_h)/2"
    animation: TextAnimation = field(default_factory=TextAnimation)
    #: When set, export may use ``engine.title_animator`` multi-layer / motion drawtext.
    template_id: str | None = None
    #: Phase 12.2 — per-word (text, start_offset_ms, end_offset_ms) relative to this clip.
    kinetic_words: list[tuple[str, int, int]] | None = None
    #: ``fade`` (per-word fade-in) or ``none`` for hard cuts.
    kinetic_style: str = "fade"

    @property
    def timeline_end_ms(self) -> int:
        return self.timeline_start_ms + max(0, self.duration_ms)


def default_font_file() -> str | None:
    root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR")
    if root:
        p = os.path.join(root, "Fonts", "arial.ttf")
        if os.path.isfile(p):
            return p
    for p in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/Library/Fonts/Arial.ttf",
    ):
        if os.path.isfile(p):
            return p
    return None


def _main_tl_to_output_seconds(main: Clip, tl_ms: int) -> float:
    span_ms = max(1, main.source_out_ms - main.source_in_ms)
    dur_ms = max(1, main.duration_ms)
    rel = (tl_ms - main.timeline_start_ms) / dur_ms
    t = rel * (span_ms / 1000.0)
    return max(0.0, min(span_ms / 1000.0, t))


def escape_drawtext_value(s: str) -> str:
    """Escape ``text=`` payload for FFmpeg filter syntax."""
    out: list[str] = []
    for c in s:
        if c in "\\':%[]":
            out.append("\\" + c)
        elif c == "\n":
            out.append("\\n")
        elif c == "\r":
            continue
        else:
            out.append(c)
    return "".join(out)


def _fontfile_param(path: str) -> str:
    """``fontfile=`` (or ``font=``) for drawtext. FFmpeg on Windows cannot parse ``-filter_complex`` values
    that contain a drive letter before ``:text=``; use ``font=Arial`` for system fonts, project-relative
    paths (with process ``cwd=APP_ROOT``) for bundled assets, and bare filenames for ``cwd=`` parent."""
    p = Path(path)
    p = p.resolve() if p.exists() else p
    if not p.is_file():
        return "font=Arial"
    s_norm = str(p).replace("/", "\\")
    if os.name == "nt" and "\\windows\\fonts\\" in s_norm.lower() + "\\":
        return "font=Arial"
    try:
        rel = p.resolve().relative_to(Path(APP_ROOT).resolve())
    except ValueError:
        pass
    else:
        return f"fontfile={rel.as_posix()}"
    if os.name == "nt" and p.drive:
        return "font=Arial"
    s = p.as_posix().replace("'", r"\'")
    return f"fontfile='{s}'"


def _alpha_expr(tc: TextClip, es: float, ee: float) -> str | None:
    anim = tc.animation
    kind = (anim.kind or "none").lower()
    if kind == "none":
        return None
    fi = max(0.001, anim.fade_in_ms / 1000.0)
    fo = max(0.001, anim.fade_out_ms / 1000.0)
    es_ = f"{es:.4f}"
    ee_ = f"{ee:.4f}"
    if kind == "fade_in":
        return (
            f"if(between(t\\,{es_}\\,{ee_}),"
            f"clip(0\\,1\\,(t-{es_})/{fi:.4f})\\,0)"
        )
    if kind == "fade_out":
        return (
            f"if(between(t\\,{es_}\\,{ee_}),"
            f"if(gt(t\\,{ee_}-{fo:.4f}),clip(0\\,1\\,({ee_}-t)/{fo:.4f})\\,1)\\,0)"
        )
    if kind == "fade_in_out":
        return (
            f"if(between(t\\,{es_}\\,{ee_}),"
            f"if(lt(t\\,{es_}+{fi:.4f}),clip(0\\,1\\,(t-{es_})/{fi:.4f}),"
            f"if(gt(t\\,{ee_}-{fo:.4f}),clip(0\\,1\\,({ee_}-t)/{fo:.4f})\\,1))\\,0)"
        )
    return None


def _single_drawtext(tc: TextClip, enable_start_s: float, enable_end_s: float) -> str:
    txt = escape_drawtext_value(tc.text or " ")
    ff = tc.font_file or default_font_file()
    if ff:
        font_part = _fontfile_param(ff)
    else:
        font_part = f"font={escape_drawtext_value(tc.font_family)}"
    es = enable_start_s
    ee = max(es + 0.04, enable_end_s)
    en = f"between(t\\,{es:.4f}\\,{ee:.4f})"
    seg = f"drawtext=text='{txt}':{font_part}"
    seg += f":fontsize={int(max(8, tc.font_size))}"
    seg += f":fontcolor={tc.font_color}"
    seg += f":x={tc.x_expr}:y={tc.y_expr}"
    seg += f":box={'1' if tc.box else '0'}"
    if tc.box:
        seg += f":boxcolor={tc.box_color}"
    seg += f":enable='{en}'"
    alpha = _alpha_expr(tc, es, ee)
    if alpha:
        seg += f":alpha='{alpha}'"
    return seg


def build_text_draw_vf_chain(main: Clip | None, text_clips: tuple[TextClip, ...]) -> str | None:
    """Comma-separated ``drawtext`` filters in export output time (single main video clip)."""
    if main is None or not text_clips:
        return None
    from engine.project import TRACK_VIDEO

    if main.track_id != TRACK_VIDEO:
        return None
    segs: list[str] = []
    for tc in sorted(text_clips, key=lambda x: x.timeline_start_ms):
        ov_tl0 = max(main.timeline_start_ms, tc.timeline_start_ms)
        ov_tl1 = min(main.timeline_end_ms, tc.timeline_end_ms)
        if ov_tl1 <= ov_tl0:
            continue
        es = _main_tl_to_output_seconds(main, ov_tl0)
        ee = _main_tl_to_output_seconds(main, ov_tl1)
        if ee - es < 0.03:
            continue
        segs.append(_drawtext_for_clip(main, tc, es, ee))
    return ",".join(segs) if segs else None


def _kinetic_drawtext_chain(main: Clip, tc: TextClip, _es: float, _ee: float) -> str:
    """One drawtext per word with sub-windows (``_es``/``_ee`` are full-clip overlap hint)."""
    kw = tc.kinetic_words
    if not kw:
        return _single_drawtext(tc, _es, _ee)
    parts: list[str] = []
    st = (tc.kinetic_style or "fade").lower()
    for word, rel0, rel1 in kw:
        tl0 = tc.timeline_start_ms + int(rel0)
        tl1 = tc.timeline_start_ms + int(rel1)
        ov0 = max(main.timeline_start_ms, tl0, tc.timeline_start_ms)
        ov1 = min(main.timeline_end_ms, tl1, tc.timeline_end_ms)
        if ov1 <= ov0:
            continue
        es_i = _main_tl_to_output_seconds(main, ov0)
        ee_i = _main_tl_to_output_seconds(main, ov1)
        if ee_i - es_i < 0.02:
            continue
        mini = copy.deepcopy(tc)
        mini.text = word
        mini.template_id = None
        mini.kinetic_words = None
        if st == "none":
            mini.animation = TextAnimation(kind="none", fade_in_ms=0, fade_out_ms=0)
        else:
            span_s = max(0.04, ee_i - es_i)
            fi = min(120, int(span_s * 1000 * 0.25))
            mini.animation = TextAnimation(kind="fade_in", fade_in_ms=fi, fade_out_ms=50)
        parts.append(_single_drawtext(mini, es_i, ee_i))
    return ",".join(parts) if parts else _single_drawtext(tc, _es, _ee)


def _drawtext_for_clip(main: Clip, tc: TextClip, es: float, ee: float) -> str:
    if tc.kinetic_words:
        return _kinetic_drawtext_chain(main, tc, es, ee)
    tid = (tc.template_id or "").strip()
    if tid:
        from engine import title_animator

        custom = title_animator.try_template_drawtext_chain(tc, es, ee)
        if custom:
            return custom
    return _single_drawtext(tc, es, ee)


def text_clips_for_video_export(model: ProjectModel, main: Clip) -> list[TextClip]:
    from engine.project import TRACK_VIDEO

    if main.track_id != TRACK_VIDEO:
        return []
    out: list[TextClip] = []
    for tc in sorted(model.iter_text_clips(), key=lambda t: t.timeline_start_ms):
        ov_tl0 = max(main.timeline_start_ms, tc.timeline_start_ms)
        ov_tl1 = min(main.timeline_end_ms, tc.timeline_end_ms)
        if ov_tl1 > ov_tl0:
            out.append(tc)
    return out


def project_has_text_clips(model: ProjectModel) -> bool:
    return bool(model.text_clips_snapshot())


_RE_SAFE_COLOR = re.compile(r"^[a-zA-Z0-9#@._+-]+$")


def sanitize_text_clip_for_preview(tc: TextClip) -> TextClip:
    """Best-effort guard for odd fontcolor / boxcolor strings."""
    fc = tc.font_color.strip() or "white"
    if not _RE_SAFE_COLOR.match(fc):
        fc = "white"
    bc = tc.box_color.strip() or "black@0.5"
    if not _RE_SAFE_COLOR.match(bc):
        bc = "black@0.5"
    return TextClip(
        id=tc.id,
        text=tc.text,
        timeline_start_ms=tc.timeline_start_ms,
        duration_ms=tc.duration_ms,
        font_family=tc.font_family,
        font_file=tc.font_file,
        font_size=tc.font_size,
        font_color=fc,
        box=tc.box,
        box_color=bc,
        x_expr=tc.x_expr,
        y_expr=tc.y_expr,
        animation=TextAnimation(
            kind=tc.animation.kind,
            fade_in_ms=tc.animation.fade_in_ms,
            fade_out_ms=tc.animation.fade_out_ms,
        ),
        template_id=tc.template_id,
        kinetic_words=list(tc.kinetic_words) if tc.kinetic_words else None,
        kinetic_style=tc.kinetic_style,
    )
