"""Phase 14.4 — transcript → YouTube chapters; copy; optional text clips on a video clip."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ai.gemini_client import Chapter, status as gemini_status
from engine.chapters_worker import ChaptersRequest, ChaptersWorker
from engine.command_history import AddTextClipCommand, CommandHistory, MacroCommand
from engine.project import TRACK_VIDEO, ProjectModel


def format_youtube_chapter_lines(chapters: tuple[Chapter, ...] | list[Chapter]) -> str:
    """YouTube description format: ``0:00 Title`` lines."""
    lines: list[str] = []
    for c in sorted(chapters, key=lambda x: x.time_ms):
        lines.append(f"{_format_chapter_clock(c.time_ms)} {c.title}")
    return "\n".join(lines)


def _format_chapter_clock(ms: int) -> str:
    ms = max(0, int(ms))
    total_s = ms // 1000
    h, r = divmod(total_s, 3600)
    m, s = divmod(r, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


class ChaptersDialog(QDialog):
    def __init__(
        self,
        parent=None,
        *,
        project: ProjectModel,
        history: CommandHistory,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._history = history
        self.setWindowTitle("AI chapter timestamps")
        self.setMinimumSize(560, 480)
        self._worker: ChaptersWorker | None = None

        root = QVBoxLayout(self)
        intro = QLabel(
            "Paste a <b>transcript</b> (or script with enough structure). "
            "<b>Generate from Gemini</b> to get YouTube-style chapters (first line 0:00). "
            "Use <b>Copy for YouTube</b> for the description. "
            "<b>Add to timeline</b> places short text labels on the selected <b>video clip</b> "
            "at each chapter time (relative to clip start). Requires <code>GEMINI_API_KEY</code>."
        )
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(intro)

        self._transcript = QPlainTextEdit()
        self._transcript.setPlaceholderText("Paste transcript here…")
        self._transcript.setFixedHeight(100)
        root.addWidget(self._transcript)

        self._go = QPushButton("Generate from Gemini")
        self._go.clicked.connect(self._on_generate)
        root.addWidget(self._go)

        self._table = QTableWidget(0, 2, self)
        self._table.setHorizontalHeaderLabels(["time_ms", "Title"])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self._table.setAlternatingRowColors(True)
        root.addWidget(self._table, 1)

        row2 = QHBoxLayout()
        cp = QPushButton("Copy for YouTube")
        cp.setToolTip("Copy lines as 0:00 Title … for the video description")
        cp.clicked.connect(self._on_copy)
        row2.addWidget(cp)
        row2.addStretch(1)
        root.addLayout(row2)

        form = QFormLayout()
        self._clip_combo = QComboBox()
        self._fill_video_clips()
        form.addRow("Video clip (for timeline)", self._clip_combo)
        root.addLayout(form)

        self._add_tl = QPushButton("Add chapter labels to timeline")
        self._add_tl.setToolTip("Create TEXT clips on the text track at each chapter time")
        self._add_tl.clicked.connect(self._on_add_timeline)
        root.addWidget(self._add_tl)

        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        root.addWidget(close)

        if not gemini_status().configured:
            self._go.setEnabled(False)
            self._go.setToolTip("Set GEMINI_API_KEY in .env and restart.")

    def _fill_video_clips(self) -> None:
        self._clip_combo.clear()
        for c in self._project.iter_clips():
            if c.track_id == TRACK_VIDEO:
                self._clip_combo.addItem(
                    f"{c.name} @ {c.timeline_start_ms // 1000}s",
                    c.id,
                )
        self._add_tl.setEnabled(self._clip_combo.count() > 0)

    def _collect_table(self) -> list[Chapter]:
        out: list[Chapter] = []
        for row in range(self._table.rowCount()):
            t_item = self._table.item(row, 0)
            n_item = self._table.item(row, 1)
            if t_item is None or n_item is None:
                continue
            try:
                ms = int((t_item.text() or "0").strip())
            except ValueError:
                continue
            title = (n_item.text() or "").strip()[:40] or "Chapter"
            out.append(Chapter(time_ms=max(0, ms), title=title))
        out.sort(key=lambda c: c.time_ms)
        return out

    def _set_chapters(self, chapters: tuple[Chapter, ...]) -> None:
        self._table.setRowCount(0)
        for c in chapters:
            r = self._table.rowCount()
            self._table.insertRow(r)
            self._table.setItem(r, 0, QTableWidgetItem(str(c.time_ms)))
            self._table.setItem(r, 1, QTableWidgetItem(c.title))

    def _on_generate(self) -> None:
        if not gemini_status().configured:
            QMessageBox.warning(self, "Gemini", "Add GEMINI_API_KEY to .env and restart.")
            return
        text = self._transcript.toPlainText().strip()
        if len(text) < 80:
            QMessageBox.information(
                self,
                "Transcript",
                "Paste a longer transcript so chapters can be inferred.",
            )
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self._go.setEnabled(False)
        self.setWindowTitle("AI chapter timestamps — working…")
        self._worker = ChaptersWorker(ChaptersRequest(transcript=text), parent=self)
        self._worker.finished_ok.connect(self._on_ok)
        self._worker.failed.connect(self._on_fail)
        self._worker.finished.connect(self._on_w_done)
        self._worker.start()

    def _on_ok(self, result: object) -> None:
        if isinstance(result, tuple) and all(isinstance(x, Chapter) for x in result):
            if len(result) < 3:
                QMessageBox.warning(
                    self,
                    "Chapters",
                    f"Only {len(result)} chapter(s) returned. Try a longer or clearer transcript.",
                )
            self._set_chapters(result)

    def _on_fail(self, msg: str) -> None:
        QMessageBox.critical(self, "Chapters", msg)

    def _on_w_done(self) -> None:
        self._go.setEnabled(True)
        self.setWindowTitle("AI chapter timestamps")

    def _on_copy(self) -> None:
        ch = self._collect_table()
        if len(ch) < 1:
            QMessageBox.information(self, "Chapters", "No rows to copy.")
            return
        QGuiApplication.clipboard().setText(format_youtube_chapter_lines(ch))
        self.setWindowTitle("AI chapter timestamps (copied)")

    def _on_add_timeline(self) -> None:
        rows = self._collect_table()
        if len(rows) < 1:
            QMessageBox.information(self, "Chapters", "Generate or add chapter rows first.")
            return
        cid = self._clip_combo.currentData()
        if not isinstance(cid, str):
            QMessageBox.information(self, "Timeline", "Select a video clip.")
            return
        clip = self._project.get_clip(cid)
        if clip is None or clip.track_id != TRACK_VIDEO:
            return
        clip_t0 = int(clip.timeline_start_ms)
        clip_t1 = clip_t0 + max(1, int(clip.duration_ms))
        cmds: list[AddTextClipCommand] = []
        for i, ch in enumerate(rows):
            rel = int(ch.time_ms)
            t_start = clip_t0 + rel
            if t_start >= clip_t1:
                continue
            if i + 1 < len(rows):
                t_next = clip_t0 + int(rows[i + 1].time_ms)
            else:
                t_next = clip_t1
            dur = max(600, min(10_000, t_next - t_start))
            tc = self._project.add_text_clip(
                text=ch.title,
                timeline_start_ms=t_start,
                duration_ms=dur,
                font_size=40,
                y_expr="h*0.78",
            )
            cmds.append(AddTextClipCommand(tc))
        if not cmds:
            QMessageBox.information(
                self,
                "Chapters",
                "No chapters fell inside the selected clip’s timeline range.",
            )
            return
        self._history.push(MacroCommand(tuple(cmds)))
        QMessageBox.information(
            self,
            "Timeline",
            f"Added {len(cmds)} text label(s). Use Undo to remove.",
        )
