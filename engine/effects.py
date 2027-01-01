"""Built-in FFmpeg visual effects (Phase 6.2).

Each value is one or more comma-separated filters for ``-vf``. Commas *inside* a
single filter’s options are escaped for FFmpeg’s graph parser.
"""

from __future__ import annotations


def _c(s: str) -> str:
    return s.replace(",", r"\,")


# Human label → stable id for ``Clip.effects``.
EFFECT_LABELS: dict[str, str] = {
    "cinematic_bars": "Cinematic bars (letterbox)",
    "film_grain": "Film grain",
    "subtle_vignette": "Subtle vignette",
    "sharpen": "Sharpen (unsharp)",
}

# id → one FFmpeg filter string, or a tuple of filters (joined with ``,`` in order).
EFFECTS: dict[str, str | tuple[str, ...]] = {
    "cinematic_bars": (
        "drawbox=x=0:y=0:w=iw:h=ih*0.11:color=black@0.94:t=fill",
        "drawbox=x=0:y=ih*0.89:w=iw:h=ih*0.11:color=black@0.94:t=fill",
    ),
    "film_grain": "noise=alls=18:allf=t+u",
    "subtle_vignette": "vignette=angle=PI/5",
    "sharpen": "unsharp=5:5:0.8:3:3:0.0",
}


def effect_ids_ordered() -> tuple[str, ...]:
    return tuple(EFFECTS.keys())


def _fragments_for_effect(effect_id: str) -> list[str]:
    raw = EFFECTS.get(effect_id)
    if raw is None:
        return []
    if isinstance(raw, tuple):
        return [_c(x) for x in raw]
    return [_c(raw)]


def build_effects_vf(ordered_ids: list[str]) -> str | None:
    """Join known effects in order; unknown ids are skipped."""
    parts: list[str] = []
    for eid in ordered_ids:
        parts.extend(_fragments_for_effect(eid))
    return ",".join(parts) if parts else None
