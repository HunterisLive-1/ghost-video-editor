"""Stock B-roll / music / SFX via Pexels + Pixabay (Phase 8.4)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from engine.download_worker import DownloadRequest, DownloadWorker
from engine import pexels_client
from engine import pixabay_client
from engine.stock_search_worker import StockSearchRequest, StockSearchWorker
from engine.stock_types import StockMediaItem
from utils.logger import log
from utils.paths import APP_ROOT

_STOCK_CACHE = APP_ROOT / "cache" / "stock"

_URL_ROLE = Qt.ItemDataRole.UserRole
_KIND_ROLE = Qt.ItemDataRole.UserRole + 1
_SID_ROLE = Qt.ItemDataRole.UserRole + 2


def _guess_ext(url: str, media_kind: str) -> str:
    base = (url or "").split("?")[0].lower()
    for ext in (".mp4", ".webm", ".mov", ".mkv", ".m4v", ".mp3", ".wav", ".ogg", ".m4a"):
        if base.endswith(ext):
            return ext
    return ".mp4" if media_kind == "video" else ".mp3"


class MediaLibraryPanel(QWidget):
    """Search stock media and download into ``cache/stock``, then import to timeline."""

    file_ready = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._search_worker: StockSearchWorker | None = None
        self._dl_worker: DownloadWorker | None = None
        self._lists: dict[str, QListWidget] = {}
        self._footers: dict[str, QLabel] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self._tabs = QTabWidget(self)
        self._tabs.addTab(self._build_page("broll"), "B-roll")
        self._tabs.addTab(self._build_page("music"), "Music")
        self._tabs.addTab(self._build_page("sfx"), "SFX")
        root.addWidget(self._tabs)

        keys = QLabel(
            "Keys: set PEXELS_API_KEY and/or PIXABAY_API_KEY in .env. "
            "Respect each provider’s license (attribution where required)."
        )
        keys.setWordWrap(True)
        keys.setStyleSheet("color:#8A8A96; font-size:11px;")
        keys.setToolTip("https://www.pexels.com/license/ — https://pixabay.com/service/terms/")
        root.addWidget(keys)

    def _build_page(self, category: str) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        line = QLineEdit()
        line.setPlaceholderText(
            "nature, office, whoosh…" if category != "broll" else "b-roll keywords…"
        )
        btn = QPushButton("Search")
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: self._run_search(category))
        row.addWidget(line, stretch=1)
        row.addWidget(btn)
        layout.addLayout(row)

        lw = QListWidget()
        lw.setAlternatingRowColors(True)
        lw.itemDoubleClicked.connect(
            lambda item: self._start_download(category, item)
        )
        layout.addWidget(lw, stretch=1)
        self._lists[category] = lw

        dl_btn = QPushButton("Download selected")
        dl_btn.setCursor(Qt.PointingHandCursor)
        dl_btn.clicked.connect(lambda: self._download_selected(category))
        layout.addWidget(dl_btn)

        foot = QLabel("")
        foot.setStyleSheet("color:#8A8A96;")
        foot.setWordWrap(True)
        layout.addWidget(foot)
        self._footers[category] = foot

        line.returnPressed.connect(lambda: self._run_search(category))
        setattr(self, f"_line_{category}", line)
        return page

    def _line(self, category: str) -> QLineEdit:
        return getattr(self, f"_line_{category}")

    def _run_search(self, category: str) -> None:
        if self._search_worker is not None and self._search_worker.isRunning():
            self._footers[category].setText("Search already running…")
            return
        if category == "broll" and not (
            pexels_client.configured() or pixabay_client.configured()
        ):
            QMessageBox.information(
                self,
                "Stock media",
                "Add PEXELS_API_KEY or PIXABAY_API_KEY to your .env file.",
            )
            return
        if category in ("music", "sfx") and not pixabay_client.configured():
            QMessageBox.information(
                self,
                "Stock audio",
                "Add PIXABAY_API_KEY to your .env file for music and SFX.",
            )
            return

        q = self._line(category).text().strip()
        req = StockSearchRequest(category=category, query=q or "nature")
        worker = StockSearchWorker(req, parent=self)
        self._search_worker = worker
        worker.progress.connect(lambda p, c=category: self._footers[c].setText(f"Searching… {p}%"))
        worker.log.connect(lambda m, c=category: self._footers[c].setText(m))
        worker.finished_ok.connect(
            lambda items, c=category: self._on_search_done(c, items)
        )
        worker.failed.connect(self._on_search_failed)
        worker.finished.connect(self._on_search_finished)
        worker.start()

    def _on_search_done(self, category: str, items: object) -> None:
        lw = self._lists[category]
        lw.clear()
        if not isinstance(items, list):
            self._footers[category].setText("Search returned nothing.")
            return
        typed: list[StockMediaItem] = [x for x in items if isinstance(x, StockMediaItem)]
        if not typed:
            self._footers[category].setText("No results — try other keywords or check API keys.")
            return
        for m in typed:
            it = QListWidgetItem(m.title[:120])
            it.setData(_URL_ROLE, m.download_url)
            it.setData(_KIND_ROLE, m.media_kind)
            it.setData(_SID_ROLE, m.stable_id)
            it.setToolTip(m.download_url[:200])
            lw.addItem(it)
        self._footers[category].setText(f"{len(typed)} result(s). Double-click or use Download.")

    def _on_search_failed(self, msg: str) -> None:
        log.error("Stock search failed: {}", msg)
        QMessageBox.warning(self, "Stock search failed", msg)

    def _on_search_finished(self) -> None:
        self._search_worker = None

    def _download_selected(self, category: str) -> None:
        lw = self._lists[category]
        self._start_download(category, lw.currentItem())

    def _start_download(self, category: str, item: QListWidgetItem | None) -> None:
        if item is None:
            QMessageBox.information(self, "Stock media", "Select a row first.")
            return
        if self._dl_worker is not None and self._dl_worker.isRunning():
            QMessageBox.information(self, "Download", "A download is already in progress.")
            return
        url = item.data(_URL_ROLE)
        kind = item.data(_KIND_ROLE) or "video"
        sid = item.data(_SID_ROLE) or "file"
        if not isinstance(url, str) or not url:
            return

        _STOCK_CACHE.mkdir(parents=True, exist_ok=True)
        ext = _guess_ext(url, str(kind))
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(sid))[:80]
        dest = _STOCK_CACHE / f"{safe}{ext}"

        foot = self._footers[category]
        foot.setText(f"Downloading {dest.name}…")

        worker = DownloadWorker(
            DownloadRequest(url=url, dest_path=dest),
            parent=self,
        )
        self._dl_worker = worker
        worker.progress.connect(lambda p: foot.setText(f"Downloading… {p}%"))
        worker.finished_ok.connect(
            lambda path, c=category: self._on_download_ok(c, path)
        )
        worker.failed.connect(self._on_download_failed)
        worker.finished.connect(self._on_download_finished)
        worker.start()

    def _on_download_ok(self, category: str, path: Path) -> None:
        self._footers[category].setText(f"Saved {path.name} — adding to project…")
        self.file_ready.emit(str(path.resolve()))

    def _on_download_failed(self, msg: str) -> None:
        log.error("Stock download failed: {}", msg)
        QMessageBox.warning(self, "Download failed", msg)

    def _on_download_finished(self) -> None:
        self._dl_worker = None
