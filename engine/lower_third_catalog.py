"""Lower-third templates under ``assets/templates/lower_thirds`` (Phase 7.2)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from engine.text_clip import TextAnimation


@dataclass(frozen=True)
class LowerThirdTemplate:
    id: str
    label: str
    description: str
    font_size: int
    font_color: str
    box: int
    box_color: str
    x_expr: str
    y_expr: str
    default_duration_ms: int
    animation: TextAnimation


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def lower_third_dir() -> Path:
    return _repo_root() / "assets" / "templates" / "lower_thirds"


@lru_cache(maxsize=1)
def load_lower_third_templates() -> tuple[LowerThirdTemplate, ...]:
    mpath = lower_third_dir() / "manifest.json"
    if not mpath.is_file():
        return ()
    try:
        raw = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ()
    items = raw.get("templates") or []
    out: list[LowerThirdTemplate] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        tid = str(it.get("id") or "")
        lab = str(it.get("label") or tid)
        if not tid:
            continue
        desc = str(it.get("description") or "")
        anim = TextAnimation(
            kind=str(it.get("animation_kind") or "fade_in"),
            fade_in_ms=int(it.get("fade_in_ms") or 400),
            fade_out_ms=int(it.get("fade_out_ms") or 400),
        )
        out.append(
            LowerThirdTemplate(
                id=tid,
                label=lab,
                description=desc,
                font_size=int(it.get("font_size") or 40),
                font_color=str(it.get("font_color") or "white"),
                box=1 if int(it.get("box", 1)) != 0 else 0,
                box_color=str(it.get("box_color") or "black@0.5"),
                x_expr=str(it.get("x_expr") or "(w-text_w)/2"),
                y_expr=str(it.get("y_expr") or "h*0.78-text_h"),
                default_duration_ms=max(500, int(it.get("default_duration_ms") or 5000)),
                animation=anim,
            )
        )
    return tuple(out)


def template_by_id(tid: str) -> LowerThirdTemplate | None:
    for t in load_lower_third_templates():
        if t.id == tid:
            return t
    return None
