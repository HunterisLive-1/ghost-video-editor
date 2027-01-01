"""Download a URL to disk on a worker thread — Phase 8.4."""

from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from engine.worker import BaseWorker
from utils.logger import log


@dataclass(frozen=True)
class DownloadRequest:
    url: str
    dest_path: Path
    timeout_s: float = 120.0


class DownloadWorker(BaseWorker):
    def __init__(self, request: DownloadRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request

    def do_work(self) -> Path:
        req = self._request
        url = req.url.strip()
        if not url:
            raise ValueError("Empty download URL")
        dest = req.dest_path
        dest.parent.mkdir(parents=True, exist_ok=True)

        log.info("DownloadWorker: {} -> {}", url[:96], dest.name)
        self.emit_log(f"Downloading {dest.name}…")

        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "GhostEditor/1.0 (stock media)",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=req.timeout_s) as resp:
                total = int(resp.headers.get("Content-Length", 0))
                done = 0
                chunk = 256 * 1024
                with open(dest, "wb") as f:
                    while True:
                        if self.is_cancel_requested:
                            try:
                                dest.unlink(missing_ok=True)
                            except OSError:
                                pass
                            raise RuntimeError("Download cancelled")
                        block = resp.read(chunk)
                        if not block:
                            break
                        f.write(block)
                        done += len(block)
                        if total > 0:
                            self.emit_progress(min(99, int(100 * done / total)))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code}: {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(str(exc.reason)) from exc

        if not dest.is_file() or dest.stat().st_size == 0:
            raise RuntimeError("Downloaded file is empty")
        self.emit_progress(100)
        return dest
