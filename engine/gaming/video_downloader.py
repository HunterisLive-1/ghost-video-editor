"""Download a single URL with yt-dlp (Gaming / capture flow)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from engine.worker import BaseWorker


class VideoDownloadWorker(BaseWorker):
    """Background download using the ``yt_dlp`` Python API."""

    def __init__(self, url: str, output_dir: Path, parent: Any = None) -> None:
        super().__init__(parent)
        self._url = url.strip()
        self._output_dir = output_dir

    def _hook(self, d: dict[str, Any]) -> None:
        if self.is_cancel_requested:
            raise RuntimeError("Download cancelled.")
        st = d.get("status")
        if st == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes")
            if total and done is not None:
                self.emit_progress(int(done * 100 / total))
        elif st == "finished":
            self.emit_progress(100)

    def do_work(self) -> str:
        try:
            import yt_dlp
        except ImportError as exc:
            raise RuntimeError(
                "yt-dlp is not installed. Run: pip install yt-dlp"
            ) from exc

        if not self._url:
            raise ValueError("URL is empty.")
        self._output_dir.mkdir(parents=True, exist_ok=True)
        outtmpl = str(self._output_dir / "%(title)s.%(ext)s")
        last_path: str | None = None

        def catch_filename(dd: dict[str, Any]) -> None:
            nonlocal last_path
            if self.is_cancel_requested:
                raise RuntimeError("Download cancelled.")
            if dd.get("status") == "finished":
                last_path = dd.get("filename")

        opts: dict[str, Any] = {
            "outtmpl": outtmpl,
            "progress_hooks": [self._hook, catch_filename],
            "noprogress": True,
            "quiet": True,
        }

        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([self._url])

        if last_path and Path(last_path).exists():
            return last_path
        # Fallback: newest file in output dir
        files = sorted(
            self._output_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True
        )
        for f in files:
            if f.is_file():
                return str(f.resolve())
        raise RuntimeError("Download finished but no output file was found.")
