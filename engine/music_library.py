"""Local royalty-free music catalog (Phase 11.4)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from utils.logger import log
from utils.paths import APP_ROOT

MUSIC_DIR = APP_ROOT / "assets" / "music"
_CATALOG_FILE = MUSIC_DIR / "catalog.json"


@dataclass(frozen=True)
class MusicTrackEntry:
    file: str
    moods: frozenset[str]
    bpm: int | None
    title: str

    def key(self) -> str:
        return f"{self.title}\t{self.file}"


def _normalize_mood(s: str) -> str:
    return s.strip().lower()


def load_catalog() -> list[MusicTrackEntry]:
    if not _CATALOG_FILE.is_file():
        log.warning("Music catalog missing: {}", _CATALOG_FILE)
        return []
    try:
        data = json.loads(_CATALOG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.error("Failed to read music catalog: {}", exc)
        return []
    items = data.get("tracks", data) if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    out: list[MusicTrackEntry] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        fn = it.get("file")
        if not isinstance(fn, str) or not fn.strip():
            continue
        raw_m = it.get("moods", [])
        moods: set[str] = set()
        if isinstance(raw_m, list):
            for m in raw_m:
                if isinstance(m, str) and m.strip():
                    moods.add(_normalize_mood(m))
        title = it.get("title")
        if not isinstance(title, str) or not title.strip():
            title = Path(fn).stem
        bpm = it.get("bpm")
        bi: int | None
        if isinstance(bpm, int):
            bi = bpm
        elif isinstance(bpm, float):
            bi = int(round(bpm))
        else:
            bi = None
        out.append(
            MusicTrackEntry(
                file=fn.strip(),
                moods=frozenset(moods) if moods else frozenset({"ambient"}),
                bpm=bi,
                title=title.strip(),
            )
        )
    return out


def path_for_track(entry: MusicTrackEntry) -> Path | None:
    p = (MUSIC_DIR / entry.file).resolve()
    if p.is_file():
        return p
    log.debug("Music file not on disk (skipped): {}", p)
    return None


def list_tracks_for_moods(tags: set[str]) -> tuple[MusicTrackEntry, ...]:
    """Tracks that share at least one mood with ``tags`` (case-insensitive)."""
    if not tags:
        return ()
    want = {_normalize_mood(t) for t in tags if isinstance(t, str) and t.strip()}
    if not want:
        return ()
    catalog = load_catalog()
    matched: list[MusicTrackEntry] = []
    for e in catalog:
        em = {_normalize_mood(m) for m in e.moods}
        if em & want:
            if path_for_track(e) is not None:
                matched.append(e)
    return tuple(matched)
