"""Generate license-free tiny 3D LUTs under ``assets/luts/`` for Ghost Editor.

Run from repo root: ``python scripts/generate_placeholder_luts.py``
"""

from __future__ import annotations

import json
from pathlib import Path


def write_identityish_cube(
    path: Path,
    *,
    title: str,
    r_gain: float = 1.0,
    g_gain: float = 1.0,
    b_gain: float = 1.0,
    n: int = 2,
) -> None:
    lines = [
        f'TITLE "{title}"',
        f"LUT_3D_SIZE {n}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
    ]
    denom = max(1, n - 1)
    for ib in range(n):
        for ig in range(n):
            for ir in range(n):
                r, g, b = ir / denom, ig / denom, ib / denom
                ro = max(0.0, min(1.0, r * r_gain))
                go = max(0.0, min(1.0, g * g_gain))
                bo = max(0.0, min(1.0, b * b_gain))
                lines.append(f"{ro:.6f} {go:.6f} {bo:.6f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    root = Path(__file__).resolve().parent.parent / "assets" / "luts"
    root.mkdir(parents=True, exist_ok=True)

    specs: list[tuple[str, str, float, float, float]] = [
        ("neutral", "Neutral / identity", 1.0, 1.0, 1.0),
        ("warm_shadows", "Warm shadows", 1.08, 1.02, 0.92),
        ("cool_highlights", "Cool highlights", 0.95, 1.0, 1.06),
        ("boost_red", "Teal-orange (red lift)", 1.12, 0.98, 0.92),
        ("boost_cyan", "Cyan push", 0.92, 1.05, 1.08),
        ("desaturate", "Muted / desaturate", 0.92, 0.92, 0.92),
        ("punchy", "Punchy contrast chip", 1.06, 1.04, 1.02),
        ("vintage_wash", "Vintage wash", 1.03, 0.97, 0.88),
        ("night_blue", "Night blue", 0.88, 0.92, 1.1),
        ("sunset", "Sunset warmth", 1.15, 1.0, 0.85),
        ("chromatic_soft", "Soft chroma", 1.02, 1.0, 1.03),
        ("mono_tint", "Mono green tint", 0.95, 1.05, 0.95),
    ]

    items = []
    for lid, label, rg, gg, bg in specs:
        fn = f"{lid}.cube"
        write_identityish_cube(root / fn, title=label, r_gain=rg, g_gain=gg, b_gain=bg)
        items.append({"id": lid, "label": label, "file": fn})

    manifest = {"version": 1, "items": items}
    (root / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote {len(items)} cubes + manifest under {root}")


if __name__ == "__main__":
    main()
