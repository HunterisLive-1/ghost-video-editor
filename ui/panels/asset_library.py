"""Top-left Asset Library panel.

Filesystem browser rooted at the user's Desktop by default (good default
for Windows users). The user can repoint the root at any folder via the
"Choose Folder..." button. ``QFileSystemModel`` already exposes selected
items as ``text/uri-list`` mime data, so the timeline receives file URLs
via ``mime.hasUrls()``.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QDir, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFileSystemModel,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeView,
    QWidget,
)

from engine.project import is_supported
from utils.logger import log

from ._common import PanelFrame

_STICKER_EXT = frozenset({".gif", ".webp"})


class _StickerBadgeFileSystemModel(QFileSystemModel):
    """Highlights GIF/WebP rows so stickers are easy to spot in the tree."""

    def data(self, index, role: int = Qt.DisplayRole):
        if index.column() == 0 and not self.isDir(index):
            path = Path(self.filePath(index))
            if path.suffix.lower() in _STICKER_EXT:
                if role == Qt.ToolTipRole:
                    name = super().data(index, Qt.DisplayRole)
                    return (
                        f"{name}\n"
                        "Sticker: double-click or drop on the OVERLAY lane (GIF/WebP)."
                    )
                if role == Qt.ForegroundRole:
                    return QColor("#E8B84A")
        return super().data(index, role)


def _default_root() -> Path:
    """Pick a sensible root: Desktop if it exists, else home."""
    candidates = [
        Path.home() / "Desktop",
        Path.home() / "OneDrive" / "Desktop",
        Path.home() / "Videos",
        Path.home(),
    ]
    for c in candidates:
        if c.exists():
            return c
    return Path.home()


class AssetLibrary(PanelFrame):
    asset_double_clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Asset Library",
            subtitle="GIF/WebP show in gold — drop on OVERLAY or double-click (defaults to overlay).",
            parent=parent,
        )

        self._model = _StickerBadgeFileSystemModel(self)
        self._model.setRootPath("")
        self._model.setNameFilters(
            [
                "*.mp4", "*.mov", "*.mkv", "*.avi", "*.webm", "*.m4v",
                "*.mp3", "*.wav", "*.flac", "*.m4a", "*.aac", "*.ogg",
                "*.png", "*.jpg", "*.jpeg", "*.gif", "*.bmp", "*.webp",
            ]
        )
        self._model.setNameFilterDisables(False)
        self._model.setFilter(QDir.AllDirs | QDir.Files | QDir.NoDotAndDotDot)

        self._tree = QTreeView(self)
        self._tree.setModel(self._model)

        root = _default_root()
        self._current_root = root
        self._tree.setRootIndex(self._model.index(str(root)))

        self._tree.setColumnWidth(0, 220)
        self._tree.setAlternatingRowColors(True)
        self._tree.setHeaderHidden(False)
        self._tree.setAnimated(True)
        self._tree.setSortingEnabled(True)
        self._tree.sortByColumn(0, Qt.AscendingOrder)

        self._tree.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._tree.setDragEnabled(True)
        self._tree.setDragDropMode(QAbstractItemView.DragOnly)
        self._tree.setDefaultDropAction(Qt.CopyAction)

        self._tree.doubleClicked.connect(self._on_double_clicked)

        self._root_label = QLabel(self._format_root(root))
        self._root_label.setStyleSheet("color: #8A8A96;")
        self._root_label.setToolTip(str(root))

        btn_choose = QPushButton("Choose Folder...")
        btn_choose.setCursor(Qt.PointingHandCursor)
        btn_choose.clicked.connect(self._choose_root)

        btn_home = QPushButton("Home")
        btn_home.setCursor(Qt.PointingHandCursor)
        btn_home.clicked.connect(lambda: self._set_root(Path.home()))

        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.addWidget(self._root_label, stretch=1)
        bar.addWidget(btn_home)
        bar.addWidget(btn_choose)

        self.body.addLayout(bar)
        self.body.addWidget(self._tree)

    def _format_root(self, path: Path) -> str:
        text = str(path)
        if len(text) > 40:
            return "..." + text[-37:]
        return text

    def _choose_root(self) -> None:
        start = str(self._current_root)
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose Asset Folder", start
        )
        if chosen:
            self._set_root(Path(chosen))

    def _set_root(self, path: Path) -> None:
        if not path.exists() or not path.is_dir():
            return
        self._current_root = path
        self._tree.setRootIndex(self._model.index(str(path)))
        self._root_label.setText(self._format_root(path))
        self._root_label.setToolTip(str(path))
        log.info("Asset Library root -> {}", path)

    def _on_double_clicked(self, index) -> None:
        path_str = self._model.filePath(index)
        if not path_str:
            return
        path = Path(path_str)
        if path.is_dir():
            return
        if not path.is_file():
            return
        if not is_supported(path):
            log.info("Asset double-click ignored (unsupported type): {}", path)
            return
        log.info("Asset double-clicked: {}", path)
        self.asset_double_clicked.emit(str(path))
