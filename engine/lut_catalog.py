"""LUT list under ``assets/luts`` (Phase 6.1)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class LutInfo:
    id: str
    label: str
    filename: str

    def path(self, root: Path) -> Path:
        return root / self.filename


def _repo_root() -> Path:
    """``engine/`` -> project root."""
    return Path(__file__).resolve().parent.parent


def lut_dir() -> Path:
    return _repo_root() / "assets" / "luts"


@lru_cache(maxsize=1)
def load_lut_manifest() -> tuple[LutInfo, ...]:
    mpath = lut_dir() / "manifest.json"
    if not mpath.is_file():
        return ()
    try:
        raw = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ()
    items = raw.get("items") or raw.get("luts") or []
    out: list[LutInfo] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        iid = it.get("id") or it.get("file", "").removesuffix(".cube")
        fn = it.get("file") or f"{iid}.cube"
        lab = it.get("label") or it.get("name") or iid
        if iid and fn:
            out.append(LutInfo(id=str(iid), label=str(lab), filename=str(fn)))
    return tuple(out)


def resolve_lut_path(lut_id: str | None) -> Path | None:
    """Return absolute ``.cube`` path if manifest entry exists and file is present."""
    if not lut_id:
        return None
    root = lut_dir()
    for info in load_lut_manifest():
        if info.id == lut_id:
            p = info.path(root)
            return p if p.is_file() else None
    p = root / f"{lut_id}.cube"
    return p if p.is_file() else None
