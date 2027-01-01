"""GitHub Releases latest-version check (Phase 8.6). Uses stdlib HTTP only."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

from PySide6.QtCore import QThread, Signal

from utils import version as app_version
from utils.logger import log


@dataclass(frozen=True)
class ReleaseInfo:
    tag_name: str
    name: str
    body: str
    html_url: str


def _version_tuple(tag: str) -> tuple[int, ...]:
    s = tag.strip().lstrip("vV")
    if not s:
        return (0,)
    parts: list[int] = []
    for segment in s.split("."):
        n = 0
        for c in segment:
            if c.isdigit():
                n = n * 10 + int(c)
            else:
                break
        parts.append(n)
    return tuple(parts) if parts else (0,)


def is_newer_than(tag: str, current: str) -> bool:
    a = _version_tuple(tag)
    b = _version_tuple(current)
    n = max(len(a), len(b))
    a_pad = a + (0,) * (n - len(a))
    b_pad = b + (0,) * (n - len(b))
    return a_pad > b_pad


def fetch_latest_release(repo: str, timeout_s: float = 12.0) -> ReleaseInfo | None:
    owner, slash, name = repo.partition("/")
    if not slash or not owner.strip() or not name.strip():
        return None
    owner = owner.strip()
    name = name.strip()
    url = f"https://api.github.com/repos/{owner}/{name}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"GhostEditor/{app_version.CURRENT_VERSION}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        if e.code != 404:
            log.warning("Update check HTTP {} for {}: {}", e.code, repo, e.reason)
        return None
    except Exception as e:
        log.warning("Update check failed for {}: {}", repo, e)
        return None

    tag = str(payload.get("tag_name") or "")
    if not tag:
        return None
    page = str(payload.get("html_url") or "")
    return ReleaseInfo(
        tag_name=tag,
        name=str(payload.get("name") or tag),
        body=str(payload.get("body") or ""),
        html_url=page,
    )


class UpdateCheckThread(QThread):
    """Background compare of GitHub latest release tag to ``CURRENT_VERSION``."""

    result = Signal(object)
    failed = Signal(str)

    def __init__(self, repo: str, current_version: str, parent=None) -> None:
        super().__init__(parent)
        self._repo = repo
        self._current = current_version

    def run(self) -> None:
        try:
            info = fetch_latest_release(self._repo)
            if info is None:
                self.result.emit(None)
                return
            if is_newer_than(info.tag_name, self._current):
                self.result.emit(info)
            else:
                self.result.emit(None)
        except Exception as e:
            self.failed.emit(str(e))
