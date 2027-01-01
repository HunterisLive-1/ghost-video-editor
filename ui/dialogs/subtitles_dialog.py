"""Modal that shows generated subtitles and lets the user act on them.

Shown after ``SubtitleWorker`` completes. Offers three actions:

- **Export .srt** (always available) - writes a SubRip file next to the
  source clip.
- **Burn into video...** - runs ``BurnInWorker`` to render a new file.
- **Edit** - segments are editable in-place so typos / proper nouns can
  be fixed before export.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from engine.subtitles import Segment, write_srt
from ui.dialogs.caption_style_dialog import CaptionStyleDialog
from utils import prefs as app_prefs
from utils.logger import log


def _format_ts(ms: int) -> str:
    ms = max(0, int(ms))
    total_s, frac_ms = divmod(ms, 1000)
    m, s = divmod(total_s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{frac_ms:03d}"


class SubtitlesDialog(QDialog):
    """Review / export / burn in generated subtitles."""

    burn_in_requested = Signal(Path)  # Path to the saved .srt file
    #: (list[Segment] segments, source Path, style_id str, output Path)
    caption_style_export_requested = Signal(object, object, str, object)

    def __init__(
        self,
        segments: Sequence[Segment],
        source_path: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI Subtitles")
        self.setModal(True)
        self.resize(780, 540)

        self._segments: list[Segment] = list(segments)
        self._source_path = source_path
        self._saved_srt: Path | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 14, 16, 14)

        header = QLabel(
            f"<b>{len(self._segments)} segments</b> generated for "
            f"<span style='color:#5EE6D0'>{source_path.name}</span>"
        )
        header.setStyleSheet("color:#E6E6EC; font-size: 13px;")
        layout.addWidget(header)

        hint = QLabel(
            "Double-click any row to fix the text, then export or burn."
        )
        hint.setStyleSheet("color:#8A8A96;")
        layout.addWidget(hint)

        self._table = QTableWidget(len(self._segments), 3, self)
        self._table.setHorizontalHeaderLabels(["Start", "End", "Text"])
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        self._table.setEditTriggers(
            QTableWidget.DoubleClicked | QTableWidget.EditKeyPressed
        )
        self._table.setAlternatingRowColors(True)

        hh = self._table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)

        for row, seg in enumerate(self._segments):
            start_item = QTableWidgetItem(_format_ts(seg.start_ms))
            start_item.setFlags(start_item.flags() & ~Qt.ItemIsEditable)
            end_item = QTableWidgetItem(_format_ts(seg.end_ms))
            end_item.setFlags(end_item.flags() & ~Qt.ItemIsEditable)
            text_item = QTableWidgetItem(seg.text)
            self._table.setItem(row, 0, start_item)
            self._table.setItem(row, 1, end_item)
            self._table.setItem(row, 2, text_item)

        layout.addWidget(self._table, stretch=1)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        btn_export = QPushButton("Export .srt")
        btn_export.setCursor(Qt.PointingHandCursor)
        btn_export.clicked.connect(self._on_export)
        action_row.addWidget(btn_export)

        self._btn_burn = QPushButton("Burn into video...")
        self._btn_burn.setCursor(Qt.PointingHandCursor)
        self._btn_burn.setToolTip("Save an .srt first, then re-encode with captions baked in.")
        self._btn_burn.clicked.connect(self._on_burn)
        action_row.addWidget(self._btn_burn)

        self._btn_style = QPushButton("Animated style…")
        self._btn_style.setCursor(Qt.PointingHandCursor)
        self._btn_style.setToolTip("Export a new MP4 with TikTok-style ASS captions (Phase 14.2).")
        self._btn_style.clicked.connect(self._on_animated_style)
        action_row.addWidget(self._btn_style)

        action_row.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        action_row.addWidget(buttons)

        layout.addLayout(action_row)

    def _collect_edited(self) -> list[Segment]:
        edited: list[Segment] = []
        for row, seg in enumerate(self._segments):
            item = self._table.item(row, 2)
            text = item.text() if item is not None else seg.text
            edited.append(Segment(start_ms=seg.start_ms, end_ms=seg.end_ms, text=text))
        return edited

    def _on_export(self) -> Path | None:
        edited = self._collect_edited()
        suggested = self._source_path.with_name(f"{self._source_path.stem}.srt")
        path: Path | None = None
        if app_prefs.export_skip_file_dialog():
            out_dir = app_prefs.default_export_directory_path()
            if out_dir is not None:
                path = app_prefs.unique_export_path(out_dir, suggested.name)
        if path is None:
            start = app_prefs.export_dialog_start_path(suggested)
            out, _ = QFileDialog.getSaveFileName(
                self,
                "Export Subtitles (.srt)",
                start,
                "SubRip (*.srt);;All files (*.*)",
            )
            if not out:
                return None
            path = Path(out)
        try:
            write_srt(edited, path)
        except OSError as exc:
            log.exception("Failed to write SRT: {}", exc)
            QMessageBox.critical(self, "Export failed", str(exc))
            return None
        self._saved_srt = path
        QMessageBox.information(
            self, "Exported", f"Saved {len(edited)} segments to:\n{path}"
        )
        log.info("Exported {} segments to {}", len(edited), path)
        return path

    def _on_burn(self) -> None:
        srt = self._saved_srt
        if srt is None or not srt.exists():
            srt = self._on_export()
        if srt is None:
            return
        self.burn_in_requested.emit(srt)
        self.accept()

    def _on_animated_style(self) -> None:
        edited = self._collect_edited()
        if not edited:
            QMessageBox.information(self, "Subtitles", "No lines to style.")
            return
        dlg = CaptionStyleDialog(self)
        if dlg.exec() != 1:
            return
        out = dlg.output_path()
        if out is None:
            return
        self.caption_style_export_requested.emit(
            edited, self._source_path, dlg.style_id(), out
        )
