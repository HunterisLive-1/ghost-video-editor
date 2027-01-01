"""Phase 11.4 — show transcript snippet + catalog matches; import at playhead."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from engine.music_library import MusicTrackEntry, path_for_track


class MusicSuggestDialog(QDialog):
    def __init__(
        self,
        transcript: str,
        moods: tuple[str, ...],
        tracks: tuple[MusicTrackEntry, ...],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI music suggest")
        self._selected_path: Path | None = None

        lay = QVBoxLayout(self)
        moods_lbl = QLabel("Suggested moods: " + (", ".join(moods) if moods else "—"))
        lay.addWidget(moods_lbl)

        trans = QPlainTextEdit()
        trans.setReadOnly(True)
        trans.setPlainText(transcript[:8000] if transcript else "")
        trans.setMaximumBlockCount(5000)
        trans.setMinimumHeight(120)
        lay.addWidget(QLabel("Transcript (from clip):"))
        lay.addWidget(trans)

        self._list = QListWidget()
        self._list.setMinimumHeight(180)
        if not tracks:
            item = QListWidgetItem("No matching files in assets/music (add MP3s + catalog entries).")
            item.setFlags(Qt.NoItemFlags)
            self._list.addItem(item)
        else:
            for t in tracks:
                p = path_for_track(t)
                if p is None:
                    continue
                bpm = f"{t.bpm} BPM" if t.bpm else "—"
                label = f"{t.title}  —  {', '.join(sorted(t.moods))}  —  {bpm}"
                item = QListWidgetItem(label)
                item.setData(Qt.UserRole, str(p))
                self._list.addItem(item)
            if self._list.count() == 0:
                self._list.addItem(
                    QListWidgetItem("Catalog entries exist but files are missing on disk.")
                )
        lay.addWidget(QLabel("Matching library tracks (double-click or select + Import):"))
        lay.addWidget(self._list)

        self._list.itemDoubleClicked.connect(self._on_pick)

        row = QHBoxLayout()
        self._btn_import = QPushButton("Import at playhead")
        self._btn_import.clicked.connect(self._on_import_clicked)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.reject)
        row.addWidget(self._btn_import)
        row.addStretch(1)
        row.addWidget(btn_close)
        lay.addLayout(row)

    def _active_path(self) -> Path | None:
        it = self._list.currentItem()
        if it is None:
            return None
        s = it.data(Qt.UserRole)
        if not isinstance(s, str) or not s:
            return None
        p = Path(s)
        return p if p.is_file() else None

    def _on_pick(self, item: QListWidgetItem) -> None:
        s = item.data(Qt.UserRole)
        if not isinstance(s, str):
            return
        p = Path(s)
        if p.is_file():
            self._selected_path = p
            self.accept()

    def _on_import_clicked(self) -> None:
        path = self._active_path()
        if path is None:
            return
        self._selected_path = path
        self.accept()

    def selected_audio_path(self) -> Path | None:
        return self._selected_path
