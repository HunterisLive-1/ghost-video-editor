"""Pexels API — video search (Phase 8.4). https://www.pexels.com/api/documentation/"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from dotenv import load_dotenv

from engine.stock_types import StockMediaItem
from utils.logger import log
from utils.paths import APP_ROOT


def _api_key() -> str | None:
    load_dotenv(APP_ROOT / ".env")
    key = os.getenv("PEXELS_API_KEY", "").strip()
    return key or None


def configured() -> bool:
    return bool(_api_key())


def search_videos(query: str, *, per_page: int = 20, page: int = 1) -> list[StockMediaItem]:
    key = _api_key()
    if not key:
        log.debug("Pexels: no PEXELS_API_KEY")
        return []
    q = urllib.parse.quote_plus(query.strip() or "nature")
    url = f"https://api.pexels.com/videos/search?query={q}&per_page={min(80, max(1, per_page))}&page={max(1, page)}"
    req = urllib.request.Request(url, headers={"Authorization": key})
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        log.warning("Pexels search failed: {}", exc)
        return []

    out: list[StockMediaItem] = []
    for v in data.get("videos") or []:
        if not isinstance(v, dict):
            continue
        vid = str(v.get("id", ""))
        thumbs = v.get("video_pictures") or []
        preview = ""
        if thumbs and isinstance(thumbs[0], dict):
            preview = str(thumbs[0].get("picture", "") or "")
        files = v.get("video_files") or []
        best_link = ""
        best_w = 0
        for f in files:
            if not isinstance(f, dict):
                continue
            link = str(f.get("link", "") or "")
            if not link:
                continue
            w = int(f.get("width") or 0)
            if w >= best_w:
                best_w = w
                best_link = link
        if not best_link:
            continue
        user = v.get("user") or {}
        uname = str(user.get("name", "")) if isinstance(user, dict) else ""
        title = f"Pexels {vid}" + (f" — {uname}" if uname else "")
        dur = v.get("duration")
        try:
            dsec = float(dur) if dur is not None else None
        except (TypeError, ValueError):
            dsec = None
        out.append(
            StockMediaItem(
                stable_id=f"pexels_v_{vid}",
                title=title,
                preview_url=preview,
                download_url=best_link,
                provider="pexels",
                media_kind="video",
                duration_sec=dsec,
            )
        )
    log.info("Pexels: {} video hits for {!r}", len(out), query)
    return out
