"""Phase 12.1 — title template catalog + FFmpeg drawtext chains for motion presets.

Simple presets only set :class:`TextClip` fields (standard ``_single_drawtext``).
``template_id`` selects a custom multi-filter chain (slide, typewriter, neon, …).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from utils.paths import APP_ROOT

from engine import text_clip as _text_clip_mod
from engine.text_clip import (
    TextAnimation,
    TextClip,
    default_font_file,
    escape_drawtext_value,
    _fontfile_param,
)

_MANIFEST_PATH = APP_ROOT / "assets" / "templates" / "titles" / "manifest.json"
_manifest_cache: dict[str, Any] | None = None


def manifest_path() -> Path:
    return _MANIFEST_PATH


def load_manifest() -> dict[str, Any]:
    global _manifest_cache
    if _manifest_cache is not None:
        return _manifest_cache
    if not _MANIFEST_PATH.is_file():
        _manifest_cache = {"version": 1, "presets": []}
        return _manifest_cache
    with open(_MANIFEST_PATH, encoding="utf-8") as f:
        _manifest_cache = json.load(f)
    return _manifest_cache


def list_preset_meta() -> list[dict[str, Any]]:
    """id, name, category, description for UI."""
    m = load_manifest()
    out: list[dict[str, Any]] = []
    for p in m.get("presets", []):
        if not isinstance(p, dict) or "id" not in p:
            continue
        out.append(
            {
                "id": p["id"],
                "name": p.get("name", p["id"]),
                "category": p.get("category", "General"),
                "description": p.get("description", ""),
            }
        )
    return out


def _animation_from_dict(d: object) -> TextAnimation:
    if not isinstance(d, dict):
        return TextAnimation()
    return TextAnimation(
        kind=str(d.get("kind", "none")),
        fade_in_ms=int(d.get("fade_in_ms", 500)),
        fade_out_ms=int(d.get("fade_out_ms", 500)),
    )


def build_text_clip_from_preset(
    preset_id: str,
    text: str,
    timeline_start_ms: int,
    duration_ms: int,
) -> TextClip:
    """Create a :class:`TextClip` (with new id) from the manifest entry."""
    m = load_manifest()
    preset: dict[str, Any] | None = None
    for p in m.get("presets", []):
        if isinstance(p, dict) and p.get("id") == preset_id:
            preset = p
            break
    if preset is None:
        raise KeyError(f"Unknown title preset: {preset_id!r}")
    c = preset.get("clip", {})
    if not isinstance(c, dict):
        c = {}
    tid = c.get("template_id")
    template_id = str(tid).strip() if isinstance(tid, str) and tid.strip() else None
    return TextClip(
        id=uuid.uuid4().hex,
        text=text.strip() or "Title",
        timeline_start_ms=max(0, int(timeline_start_ms)),
        duration_ms=max(200, int(duration_ms)),
        font_family=str(c.get("font_family", "Arial")),
        font_file=None,
        font_size=int(c.get("font_size", 52)),
        font_color=str(c.get("font_color", "white")),
        box=1 if int(c.get("box", 1)) != 0 else 0,
        box_color=str(c.get("box_color", "black@0.45")),
        x_expr=str(c.get("x_expr", "(w-text_w)/2")),
        y_expr=str(c.get("y_expr", "(h-text_h)/2")),
        animation=_animation_from_dict(c.get("animation")),
        template_id=template_id,
        kinetic_words=None,
        kinetic_style="fade",
    )


@dataclass(frozen=True)
class _Font:
    part: str


def _font_part(tc: TextClip) -> _Font:
    ff = tc.font_file or default_font_file()
    if ff:
        return _Font(_fontfile_param(ff))
    return _Font(f"font={escape_drawtext_value(tc.font_family)}")


def _base_drawtext(
    text: str,
    tc: TextClip,
    es: float,
    ee: float,
    *,
    font_color: str | None = None,
    x_expr: str | None = None,
    y_expr: str | None = None,
    box: int | None = None,
    boxcolor: str | None = None,
    fontsize: int | str | None = None,
) -> str:
    txt = escape_drawtext_value(text or " ")
    fp = _font_part(tc)
    en = f"between(t\\,{es:.4f}\\,{max(es + 0.04, ee):.4f})"
    seg = f"drawtext=text='{txt}':{fp.part}"
    if isinstance(fontsize, str):
        seg += f":fontsize={fontsize}"
    else:
        seg += f":fontsize={int(max(8, fontsize if fontsize is not None else tc.font_size))}"
    seg += f":fontcolor={font_color or tc.font_color}"
    seg += f":x={x_expr or tc.x_expr}:y={y_expr or tc.y_expr}"
    bx = int(tc.box) if box is None else int(box)
    seg += f":box={'1' if bx else '0'}"
    if bx:
        seg += f":boxcolor={boxcolor or tc.box_color}"
    seg += f":enable='{en}'"
    return seg


def try_template_drawtext_chain(tc: TextClip, es: float, ee: float) -> str | None:
    """Return a custom filter chain, or ``None`` to use standard single drawtext."""
    tid = (tc.template_id or "").strip()
    if not tid:
        return None
    span = max(0.01, ee - es)
    d = (tc.animation.fade_in_ms or 500) / 1000.0
    d = max(0.12, min(d, span * 0.5))

    if tid == "slide_in_left":
        x = (
            f"if(between(t\\,{es:.4f}\\,{es + d:.4f})"
            f"\\,(-text_w)+((w+text_w)/2)*min(1\\,(t-{es:.4f})/{d:.4f})"
            f"\\,(w-text_w)/2)"
        )
        t2 = TextClip(
            id=tc.id,
            text=tc.text,
            timeline_start_ms=tc.timeline_start_ms,
            duration_ms=tc.duration_ms,
            font_family=tc.font_family,
            font_file=tc.font_file,
            font_size=tc.font_size,
            font_color=tc.font_color,
            box=tc.box,
            box_color=tc.box_color,
            x_expr=x,
            y_expr=tc.y_expr,
            animation=TextAnimation(kind="fade_in", fade_in_ms=tc.animation.fade_in_ms, fade_out_ms=tc.animation.fade_out_ms),
            template_id=None,
        )
        alpha = _text_clip_mod._alpha_expr(t2, es, ee)
        s = _base_drawtext(tc.text, t2, es, ee, x_expr=x)
        if alpha:
            s += f":alpha='{alpha}'"
        return s

    if tid == "slide_in_right":
        # Lerp: x from w (right) to (w-text_w)/2
        x = (
            f"if(between(t\\,{es:.4f}\\,{es + d:.4f})"
            f"\\,w-((w+text_w)/2)*min(1\\,(t-{es:.4f})/{d:.4f})"
            f"\\,(w-text_w)/2)"
        )
        t2 = TextClip(
            id=tc.id,
            text=tc.text,
            timeline_start_ms=tc.timeline_start_ms,
            duration_ms=tc.duration_ms,
            font_family=tc.font_family,
            font_file=tc.font_file,
            font_size=tc.font_size,
            font_color=tc.font_color,
            box=tc.box,
            box_color=tc.box_color,
            x_expr=x,
            y_expr=tc.y_expr,
            animation=TextAnimation(
                kind="fade_in",
                fade_in_ms=tc.animation.fade_in_ms,
                fade_out_ms=tc.animation.fade_out_ms,
            ),
            template_id=None,
        )
        a = _text_clip_mod._alpha_expr(t2, es, ee)
        s = _base_drawtext(tc.text, t2, es, ee, x_expr=x)
        if a:
            s += f":alpha='{a}'"
        return s

    if tid == "slide_in_bottom":
        # Move from below center upward: lerp with (1-m) offset from bottom third
        y = (
            f"(h-text_h)/2+h*0.35*max(0\\,1-min(1\\,(t-{es:.4f})/{d:.4f}))"
        )
        t2 = TextClip(
            id=tc.id,
            text=tc.text,
            timeline_start_ms=tc.timeline_start_ms,
            duration_ms=tc.duration_ms,
            font_family=tc.font_family,
            font_file=tc.font_file,
            font_size=tc.font_size,
            font_color=tc.font_color,
            box=tc.box,
            box_color=tc.box_color,
            x_expr=tc.x_expr,
            y_expr=y,
            animation=TextAnimation(kind="none", fade_in_ms=0, fade_out_ms=0),
            template_id=None,
        )
        a = _text_clip_mod._alpha_expr(
            TextClip(
                id=tc.id,
                text=tc.text,
                timeline_start_ms=tc.timeline_start_ms,
                duration_ms=tc.duration_ms,
                font_family=tc.font_family,
                font_file=tc.font_file,
                font_size=tc.font_size,
                font_color=tc.font_color,
                box=tc.box,
                box_color=tc.box_color,
                x_expr=tc.x_expr,
                y_expr=y,
                animation=TextAnimation(
                    kind="fade_in_out",
                    fade_in_ms=tc.animation.fade_in_ms,
                    fade_out_ms=tc.animation.fade_out_ms,
                ),
                template_id=None,
            ),
            es,
            ee,
        )
        s = _base_drawtext(tc.text, t2, es, ee, y_expr=y)
        if a:
            s += f":alpha='{a}'"
        return s

    if tid == "typewriter":
        raw = (tc.text or " ")[:32]
        n = max(1, min(len(raw), 24))
        tw = min(1.2, span * 0.7)
        segs: list[str] = []
        for i in range(n):
            sub = raw[: i + 1]
            t0 = es + (i / max(1, n - 1)) * (tw * (n / max(2, n))) if n > 1 else es
            t0 = es + (i * tw / n)
            t1 = ee
            en = f"between(t\\,{t0:.4f}\\,{t1:.4f})"
            fp = _font_part(tc)
            txt = escape_drawtext_value(sub)
            segs.append(
                f"drawtext=text='{txt}':{fp.part}"
                f":fontsize={int(max(8, tc.font_size))}"
                f":fontcolor={tc.font_color}"
                f":x={tc.x_expr}:y={tc.y_expr}"
                f":box={'1' if tc.box else '0'}"
                + (f":boxcolor={tc.box_color}" if tc.box else "")
                + f":enable='{en}'"
            )
        return ",".join(segs) if segs else None

    if tid == "zoom_punch":
        fs = (
            f"if(between(t\\,{es:.4f}\\,{es + d:.4f})"
            f"\\,({int(max(8, tc.font_size * 0.6))})+"
            f"({int(tc.font_size)}-{int(max(8, tc.font_size * 0.6))})*min(1\\,(t-{es:.4f})/{d:.4f})"
            f"\\,{int(tc.font_size)})"
        )
        t2 = TextClip(
            id=tc.id,
            text=tc.text,
            timeline_start_ms=tc.timeline_start_ms,
            duration_ms=tc.duration_ms,
            font_family=tc.font_family,
            font_file=tc.font_file,
            font_size=tc.font_size,
            font_color=tc.font_color,
            box=tc.box,
            box_color=tc.box_color,
            x_expr=tc.x_expr,
            y_expr=tc.y_expr,
            animation=TextAnimation(kind="none", fade_in_ms=0, fade_out_ms=0),
            template_id=None,
        )
        txt = escape_drawtext_value(tc.text or " ")
        fp = _font_part(t2)
        en = f"between(t\\,{es:.4f}\\,{max(es + 0.04, ee):.4f})"
        s = f"drawtext=text='{txt}':{fp.part}:fontsize='{fs}':fontcolor={tc.font_color}"
        s += f":x={tc.x_expr}:y={tc.y_expr}"
        s += f":box={'1' if t2.box else '0'}"
        if t2.box:
            s += f":boxcolor={t2.box_color}"
        s += f":enable='{en}'"
        a2 = TextClip(
            id=tc.id,
            text=tc.text,
            timeline_start_ms=tc.timeline_start_ms,
            duration_ms=tc.duration_ms,
            font_family=tc.font_family,
            font_file=tc.font_file,
            font_size=tc.font_size,
            font_color=tc.font_color,
            box=tc.box,
            box_color=tc.box_color,
            x_expr=tc.x_expr,
            y_expr=tc.y_expr,
            animation=TextAnimation(
                kind="fade_in_out",
                fade_in_ms=tc.animation.fade_in_ms,
                fade_out_ms=tc.animation.fade_out_ms,
            ),
            template_id=None,
        )
        a = _text_clip_mod._alpha_expr(a2, es, ee)
        if a:
            s += f":alpha='{a}'"
        return s

    if tid == "neon_glow":
        g = _base_drawtext(
            tc.text,
            tc,
            es,
            ee,
            font_color="cyan",
            x_expr=f"{tc.x_expr}+3",
            y_expr=f"{tc.y_expr}+3",
            box=0,
        )
        m = _base_drawtext(tc.text, tc, es, ee, font_color=tc.font_color, box=tc.box, boxcolor=tc.box_color)
        return f"{g},{m}"

    if tid == "cinematic_lower_third":
        bar = _base_drawtext(
            "NOW PLAYING",
            tc,
            es,
            ee,
            fontsize=22,
            font_color="white@0.9",
            x_expr="80",
            y_expr="h*0.78",
            box=1,
            boxcolor="black@0.55",
        )
        main = _base_drawtext(
            tc.text,
            tc,
            es,
            ee,
            x_expr="80",
            y_expr="h*0.80",
            fontsize=tc.font_size,
        )
        return f"{bar},{main}"

    if tid == "gaming_killfeed":
        s = _base_drawtext(
            tc.text,
            tc,
            es,
            ee,
            x_expr="w-text_w-40",
            y_expr="50",
            font_color="white",
            box=1,
            boxcolor="red@0.75",
        )
        a2 = TextClip(
            id=tc.id,
            text=tc.text,
            timeline_start_ms=tc.timeline_start_ms,
            duration_ms=tc.duration_ms,
            font_family=tc.font_family,
            font_file=tc.font_file,
            font_size=tc.font_size,
            font_color=tc.font_color,
            box=1,
            box_color="red@0.75",
            x_expr="w-text_w-40",
            y_expr="50",
            animation=TextAnimation(kind="fade_in", fade_in_ms=200, fade_out_ms=200),
            template_id=None,
        )
        a = _text_clip_mod._alpha_expr(a2, es, ee)
        if a:
            s += f":alpha='{a}'"
        return s

    if tid == "glitch_flash":
        c1 = _base_drawtext(
            tc.text,
            tc,
            es,
            ee,
            x_expr=f"{tc.x_expr}-2",
            font_color="red",
        )
        c2 = _base_drawtext(
            tc.text,
            tc,
            es,
            ee,
            x_expr=f"{tc.x_expr}+2",
            font_color="cyan",
        )
        c3 = _base_drawtext(
            tc.text,
            tc,
            es,
            ee,
            font_color=tc.font_color,
        )
        return f"{c1},{c2},{c3}"

    if tid == "minimal_dot":
        dot = "●"
        dseg = _base_drawtext(
            dot,
            tc,
            es,
            ee,
            x_expr="(w-text_w)/2-40",
            y_expr=tc.y_expr,
            fontsize=int(tc.font_size) + 8,
        )
        m = _base_drawtext(
            tc.text,
            tc,
            es,
            ee,
            x_expr="(w-text_w)/2+20",
            y_expr=tc.y_expr,
        )
        return f"{dseg},{m}"

    return None
