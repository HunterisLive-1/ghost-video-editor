"""Intro / outro template metadata (Phase 7.3)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class IntroStyle:
    id: str
    label: str
    description: str
    intro_file: str
    outro_file: str
    duration_ms: int
    preview_hex: str
    title_font_color: str = "white"


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def intro_template_dir() -> Path:
    return _repo_root() / "assets" / "templates" / "intros"


def intro_video_path(filename: str) -> Path:
    return intro_template_dir() / filename


@lru_cache(maxsize=1)
def load_intro_styles() -> tuple[IntroStyle, ...]:
    mpath = intro_template_dir() / "manifest.json"
    if not mpath.is_file():
        return ()
    try:
        raw = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ()
    items = raw.get("templates") or []
    out: list[IntroStyle] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        sid = str(it.get("id") or "")
        if not sid:
            continue
        intro_f = str(it.get("intro_file") or "")
        outro_f = str(it.get("outro_file") or "")
        if not intro_f or not outro_f:
            continue
        tcol = str(it.get("title_font_color") or "white")
        out.append(
            IntroStyle(
                id=sid,
                label=str(it.get("label") or sid),
                description=str(it.get("description") or ""),
                intro_file=intro_f,
                outro_file=outro_f,
                duration_ms=max(500, int(it.get("duration_ms") or 4000)),
                preview_hex=str(it.get("preview_hex") or "#202020"),
                title_font_color=tcol,
            )
        )
    return tuple(out)


def style_by_id(sid: str) -> IntroStyle | None:
    for s in load_intro_styles():
        if s.id == sid:
            return s
    return None


def all_intro_assets_exist() -> bool:
    root = intro_template_dir()
    for s in load_intro_styles():
        if not (root / s.intro_file).is_file():
            return False
        if not (root / s.outro_file).is_file():
            return False
    return bool(load_intro_styles())
