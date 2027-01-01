"""Pixabay API — videos + audio (Phase 8.4). https://pixabay.com/api/docs/"""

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
    key = os.getenv("PIXABAY_API_KEY", "").strip()
    return key or None


def configured() -> bool:
    return bool(_api_key())


def _get_json(url: str) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=45) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        log.warning("Pixabay request failed {}: {}", url[:80], exc)
        return None


def search_videos(query: str, *, per_page: int = 20, page: int = 1) -> list[StockMediaItem]:
    key = _api_key()
    if not key:
        return []
    q = urllib.parse.quote_plus(query.strip() or "nature")
    url = (
        f"https://pixabay.com/api/videos/?key={urllib.parse.quote(key)}"
        f"&q={q}&per_page={min(200, max(3, per_page))}&page={max(1, page)}"
    )
    data = _get_json(url)
    if not data:
        return []

    out: list[StockMediaItem] = []
    for h in data.get("hits") or []:
        if not isinstance(h, dict):
            continue
        vid = str(h.get("id", ""))
        vids = h.get("videos") or {}
        if not isinstance(vids, dict):
            continue
        block = vids.get("large") or vids.get("medium") or vids.get("small")
        if not isinstance(block, dict):
            continue
        link = str(block.get("url", "") or "")
        if not link:
            continue
        preview = str(h.get("userImageURL", "") or h.get("picture_id", "") or "")
        tags = str(h.get("tags", "Pixabay"))[:80]
        title = f"Pixabay {vid} — {tags}"
        dur = h.get("duration")
        try:
            dsec = float(dur) if dur is not None else None
        except (TypeError, ValueError):
            dsec = None
        out.append(
            StockMediaItem(
                stable_id=f"pixabay_v_{vid}",
                title=title,
                preview_url=preview,
                download_url=link,
                provider="pixabay",
                media_kind="video",
                duration_sec=dsec,
            )
        )
    log.info("Pixabay: {} video hits for {!r}", len(out), query)
    return out


def search_audio(
    query: str,
    *,
    media_type: str = "all",
    per_page: int = 20,
    page: int = 1,
) -> list[StockMediaItem]:
    """``media_type``: ``all`` | ``music`` | ``sound_effects`` (per Pixabay docs)."""
    key = _api_key()
    if not key:
        return []
    q = urllib.parse.quote_plus(query.strip() or "ambient")
    mt = media_type.strip().lower().replace("-", "_")
    if mt not in ("all", "music", "sound_effects"):
        mt = "all"
    url = (
        f"https://pixabay.com/api/audio/?key={urllib.parse.quote(key)}"
        f"&q={q}&media_type={mt}&per_page={min(200, max(3, per_page))}&page={max(1, page)}"
    )
    data = _get_json(url)
    if not data:
        return []

    out: list[StockMediaItem] = []
    for h in data.get("hits") or []:
        if not isinstance(h, dict):
            continue
        aid = str(h.get("id", ""))
        dl = str(
            h.get("audioURL")
            or h.get("audio")
            or h.get("url")
            or ""
        )
        if not dl:
            continue
        preview = str(h.get("previewURL", "") or h.get("previewUrl", "") or "")
        tags = str(h.get("tags", "audio"))[:80]
        title = f"Pixabay audio {aid} — {tags}"
        dur = h.get("duration")
        try:
            dsec = float(dur) if dur is not None else None
        except (TypeError, ValueError):
            dsec = None
        out.append(
            StockMediaItem(
                stable_id=f"pixabay_a_{aid}",
                title=title,
                preview_url=preview,
                download_url=dl,
                provider="pixabay",
                media_kind="audio",
                duration_sec=dsec,
            )
        )
    log.info("Pixabay: {} audio hits ({}) for {!r}", len(out), mt, query)
    return out
