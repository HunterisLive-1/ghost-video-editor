"""Phase 13.4 — transcript → SEO title, description, tags, chapters; copy to clipboard."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ai.gemini_client import SEOMetadata, status as gemini_status
from engine.seo_metadata_worker import SeoMetadataRequest, SeoMetadataWorker

# Soft limits for the counter (platform-specific title caps vary)
_TITLE_LIMIT: dict[str, int] = {
    "youtube": 100,
    "shorts": 100,
    "instagram": 125,
    "twitter": 100,
}
_DESC_HINT = 5000


class SeoDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI SEO metadata")
        self.setMinimumSize(560, 520)
        self._worker: SeoMetadataWorker | None = None

        root = QVBoxLayout(self)
        intro = QLabel(
            "Paste a <b>video transcript</b> (or any script), pick a <b>platform</b>, then "
            "<b>Generate from Gemini</b>. Use <b>Copy</b> for each field. "
            "Requires <code>GEMINI_API_KEY</code> in <code>.env</code>."
        )
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(intro)

        self._transcript = QPlainTextEdit()
        self._transcript.setPlaceholderText("Paste transcript here…")
        self._transcript.setFixedHeight(120)
        self._transcript.textChanged.connect(self._update_transcript_count)
        root.addWidget(self._transcript)

        form = QFormLayout()
        self._platform = QComboBox()
        for pid, label in (
            ("youtube", "YouTube (long-form)"),
            ("shorts", "YouTube Shorts"),
            ("instagram", "Instagram (Reels / feed)"),
            ("twitter", "X (Twitter)"),
        ):
            self._platform.addItem(label, pid)
        self._platform.currentIndexChanged.connect(self._refresh_limits)
        form.addRow("Platform", self._platform)
        self._transcript_lbl = QLabel("0 characters")
        self._transcript_lbl.setStyleSheet("color:#8A8A96;")
        form.addRow("", self._transcript_lbl)
        root.addLayout(form)

        self._go = QPushButton("Generate from Gemini")
        self._go.clicked.connect(self._on_generate)
        root.addWidget(self._go)

        self._out_area = QScrollArea()
        self._out_area.setWidgetResizable(True)
        self._out_inner = QWidget()
        ol = QVBoxLayout(self._out_inner)
        self._title = QLineEdit()
        self._title.setPlaceholderText("Generated title (editable)")
        self._title_ct = QLabel("")
        self._title_ct.setStyleSheet("color:#8A8A96;font-size:11px;")
        ol.addWidget(QLabel("Title"))
        trow = QHBoxLayout()
        trow.addWidget(self._title, 1)
        trow.addWidget(self._make_copy_button("Title", self._title))
        ol.addLayout(trow)
        ol.addWidget(self._title_ct)

        self._desc = QPlainTextEdit()
        self._desc.setPlaceholderText("Generated description (editable)")
        self._desc.setFixedHeight(100)
        self._desc_ct = QLabel("")
        self._desc_ct.setStyleSheet("color:#8A8A96;font-size:11px;")
        ol.addWidget(QLabel("Description"))
        drow = QHBoxLayout()
        drow.addWidget(self._desc, 1)
        drow.addWidget(self._make_copy_button("Description", self._desc))
        ol.addLayout(drow)
        ol.addWidget(self._desc_ct)

        self._tags = QPlainTextEdit()
        self._tags.setPlaceholderText("Tags (editable)")
        self._tags.setFixedHeight(60)
        ol.addWidget(QLabel("Tags (comma-separated or one per line)"))
        tr = QHBoxLayout()
        tr.addWidget(self._tags, 1)
        tr.addWidget(self._make_copy_button("Tags", self._tags))
        ol.addLayout(tr)

        self._chapters = QPlainTextEdit()
        self._chapters.setPlaceholderText("Chapters: time — label, one per line (editable)")
        self._chapters.setFixedHeight(80)
        ol.addWidget(QLabel("Chapters"))
        cr = QHBoxLayout()
        cr.addWidget(self._chapters, 1)
        cr.addWidget(self._make_copy_button("Chapters", self._chapters))
        ol.addLayout(cr)

        self._out_area.setWidget(self._out_inner)
        self._out_area.setVisible(False)
        root.addWidget(self._out_area, 1)

        self._title.textChanged.connect(self._refresh_limits)
        self._desc.textChanged.connect(self._refresh_limits)

        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        root.addWidget(close)
        self._refresh_limits()
        if not gemini_status().configured:
            self._go.setEnabled(False)
            self._go.setToolTip("Set GEMINI_API_KEY in .env and restart the app.")

    def _make_copy_button(self, name: str, widget: QWidget) -> QPushButton:
        b = QPushButton("Copy")
        b.setToolTip(f"Copy {name} to clipboard")
        b.clicked.connect(lambda: self._copy_widget(widget))
        return b

    def _copy_widget(self, w: QWidget) -> None:
        if isinstance(w, QLineEdit):
            t = w.text()
        else:
            t = w.toPlainText()
        QGuiApplication.clipboard().setText(t)
        self.setWindowTitle("AI SEO metadata (copied)")

    def _update_transcript_count(self) -> None:
        self._transcript_lbl.setText(f"{len(self._transcript.toPlainText())} characters")

    def _current_platform_id(self) -> str:
        d = self._platform.currentData()
        return str(d) if d else "youtube"

    def _refresh_limits(self) -> None:
        pid = self._current_platform_id()
        lim = _TITLE_LIMIT.get(pid, 100)
        t = (self._title.text() or "").strip()
        self._title_ct.setText(f"{len(t)} / ~{lim} (guide)")
        d = len((self._desc.toPlainText() or "").strip())
        self._desc_ct.setText(f"{d} / ~{_DESC_HINT} (YouTube long-form cap)")

    def _apply_metadata(self, m: SEOMetadata) -> None:
        self._title.setText(m.title)
        self._desc.setPlainText(m.description)
        if m.tags:
            self._tags.setPlainText("\n".join(m.tags))
        else:
            self._tags.clear()
        self._chapters.setPlainText(m.chapters_text())
        self._out_area.setVisible(True)
        self._refresh_limits()

    def _on_generate(self) -> None:
        if not gemini_status().configured:
            QMessageBox.warning(
                self,
                "Gemini",
                "Add GEMINI_API_KEY to .env and restart Ghost Editor.",
            )
            return
        text = self._transcript.toPlainText().strip()
        if len(text) < 40:
            QMessageBox.information(
                self,
                "Transcript",
                "Paste a longer transcript (at least a few sentences) for useful SEO output.",
            )
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self._go.setEnabled(False)
        self.setWindowTitle("AI SEO metadata — working…")
        req = SeoMetadataRequest(
            transcript=text,
            platform=self._current_platform_id(),
        )
        self._worker = SeoMetadataWorker(req, parent=self)
        self._worker.finished_ok.connect(self._on_ok)
        self._worker.failed.connect(self._on_fail)
        self._worker.finished.connect(self._on_thread_finished)
        self._worker.start()

    def _on_ok(self, result: object) -> None:
        if isinstance(result, SEOMetadata):
            self._apply_metadata(result)

    def _on_fail(self, msg: str) -> None:
        QMessageBox.critical(self, "SEO metadata", msg)

    def _on_thread_finished(self) -> None:
        self._go.setEnabled(True)
        self.setWindowTitle("AI SEO metadata")
