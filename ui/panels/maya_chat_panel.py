"""Dockable **Maya** chat: Whisper transcript → Gemini Q&A.

The assistant is always named **Maya**. Users pick a timeline clip or browse
a file, run local Whisper transcription, then chat with Gemini about the
transcript.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from engine.project import Clip, ProjectModel
from engine.whisper_worker import DEFAULT_WHISPER_MODEL, whisper_available

# (label, ISO 639-1 or None for faster-whisper)
_WHISPER_LANGUAGE_CHOICES: tuple[tuple[str, str | None], ...] = (
    ("Auto (detect)", None),
    ("English", "en"),
    ("Hindi", "hi"),
    ("Spanish", "es"),
    ("French", "fr"),
    ("German", "de"),
    ("Japanese", "ja"),
    ("Chinese", "zh"),
    ("Portuguese", "pt"),
    ("Arabic", "ar"),
    ("Russian", "ru"),
    ("Tamil", "ta"),
    ("Telugu", "te"),
    ("Marathi", "mr"),
    ("Bengali", "bn"),
    ("Urdu", "ur"),
    ("Korean", "ko"),
    ("Italian", "it"),
    ("Turkish", "tr"),
    ("Vietnamese", "vi"),
    ("Indonesian", "id"),
    ("Polish", "pl"),
    ("Dutch", "nl"),
)


@dataclass(frozen=True)
class MayaTranscribePayload:
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    model_size: str
    language: str | None = None  # Whisper ISO 639-1; None = auto-detect


class MayaChatDock(QDockWidget):
    """Toggleable dock: transcript + chat with Maya (Gemini)."""

    transcribe_requested = Signal(object)  # MayaTranscribePayload
    send_message_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Maya", parent)
        self.setObjectName("MayaChatDock")
        self.setMinimumWidth(300)
        self._project: ProjectModel | None = None
        self._clips: dict[str, Clip] = {}
        self._history: list[tuple[str, str]] = []
        # When set, transcribe uses this file instead of combo selection
        self._external: tuple[Path, int, int] | None = None

        inner = QWidget(self)
        layout = QVBoxLayout(inner)
        layout.setSpacing(8)
        layout.setContentsMargins(10, 10, 10, 10)

        title = QLabel(
            "<b style='color:#5EE6D0;'>Maya</b> "
            "<span style='color:#8A8A96;'>· answers from your transcript (Gemini)</span>"
        )
        layout.addWidget(title)

        ok, reason = whisper_available()
        lab_w = QLabel(f"Whisper: {reason}")
        lab_w.setStyleSheet("color: #8A8A96; font-size: 11px;")
        lab_w.setWordWrap(True)
        layout.addWidget(lab_w)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Clip:"))
        self._clip_combo = QComboBox()
        self._clip_combo.setMinimumWidth(180)
        self._clip_combo.currentIndexChanged.connect(self._on_combo_changed)
        row1.addWidget(self._clip_combo, stretch=1)
        btn_browse = QPushButton("Browse…")
        btn_browse.setCursor(Qt.PointingHandCursor)
        btn_browse.clicked.connect(self._browse_file)
        row1.addWidget(btn_browse)
        layout.addLayout(row1)

        self._path_hint = QLabel("")
        self._path_hint.setStyleSheet("color: #5EE6D0; font-size: 11px;")
        self._path_hint.setWordWrap(True)
        layout.addWidget(self._path_hint)

        row_m = QHBoxLayout()
        row_m.addWidget(QLabel("Whisper size:"))
        self._model_combo = QComboBox()
        for m in ("tiny", "base", "small", "medium"):
            self._model_combo.addItem(m)
        self._model_combo.setCurrentText(DEFAULT_WHISPER_MODEL)
        row_m.addWidget(self._model_combo)
        row_m.addStretch(1)
        layout.addLayout(row_m)

        row_lang = QHBoxLayout()
        row_lang.addWidget(QLabel("Transcribe language:"))
        self._lang_combo = QComboBox()
        self._lang_combo.setToolTip(
            "Lock Whisper to one language to avoid mixed-language output. "
            "Use Auto only when the clip is truly multilingual."
        )
        for label, code in _WHISPER_LANGUAGE_CHOICES:
            self._lang_combo.addItem(label, code)
        self._lang_combo.setCurrentIndex(0)
        row_lang.addWidget(self._lang_combo, stretch=1)
        layout.addLayout(row_lang)

        self._transcript = QPlainTextEdit()
        self._transcript.setPlaceholderText(
            "Whisper transcript appears here — you can also paste or edit text for Maya."
        )
        self._transcript.setMinimumHeight(90)
        self._transcript.setStyleSheet("background: #16161C; color: #E6E6EC;")
        layout.addWidget(QLabel("Transcript"))
        layout.addWidget(self._transcript)

        btn_tr = QPushButton("Transcribe with Whisper")
        btn_tr.setObjectName("AIActionButton")
        btn_tr.setCursor(Qt.PointingHandCursor)
        btn_tr.setEnabled(ok)
        btn_tr.clicked.connect(self._emit_transcribe)
        layout.addWidget(btn_tr)

        self._chat = QTextBrowser()
        self._chat.setMinimumHeight(160)
        self._chat.setOpenExternalLinks(True)
        self._chat.setStyleSheet(
            "background: #12121A; color: #E6E6EC; border: 1px solid #262631; border-radius: 8px;"
        )
        layout.addWidget(QLabel("Chat with Maya"))
        layout.addWidget(self._chat)

        row_send = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("Ask Maya about this video…")
        self._input.returnPressed.connect(self._emit_send)
        self._input.setStyleSheet("padding: 6px;")
        btn_send = QPushButton("Send")
        btn_send.setCursor(Qt.PointingHandCursor)
        btn_send.clicked.connect(self._emit_send)
        row_send.addWidget(self._input, stretch=1)
        row_send.addWidget(btn_send)
        layout.addLayout(row_send)

        layout.addWidget(QFrame())
        self.setWidget(inner)

    def _on_combo_changed(self) -> None:
        self._external = None
        self._path_hint.setText("")

    def bind_project(self, project: ProjectModel) -> None:
        self._project = project
        project.clip_added.connect(lambda _c: self._refresh_clip_list())
        project.clip_removed.connect(lambda _cid: self._refresh_clip_list())
        project.clip_updated.connect(lambda _c: self._refresh_clip_list())
        self._refresh_clip_list()

    def _refresh_clip_list(self) -> None:
        self._clip_combo.blockSignals(True)
        self._clip_combo.clear()
        self._clips.clear()
        self._clip_combo.addItem("— Select a timeline clip —", None)
        if self._project is None:
            self._clip_combo.blockSignals(False)
            return
        for clip in sorted(
            self._project.iter_clips(),
            key=lambda c: c.timeline_start_ms,
        ):
            label = f"{clip.name} · {clip.duration_ms // 1000}s"
            self._clip_combo.addItem(label, clip.id)
            self._clips[clip.id] = clip
        self._clip_combo.blockSignals(False)

    def _current_model_size(self) -> str:
        return self._model_combo.currentText()

    def _current_whisper_language(self) -> str | None:
        code = self._lang_combo.currentData()
        if code is None or code == "":
            return None
        return str(code)

    def _browse_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose video or audio",
            str(Path.home()),
            "Media (*.mp4 *.mov *.mkv *.webm *.m4v *.mp3 *.wav *.m4a);;All files (*.*)",
        )
        if not path:
            return
        from engine.media_probe import probe as probe_media

        p = Path(path)
        info = probe_media(p)
        dur = max(1000, int(info.duration_ms or 0))
        self._external = (p, 0, dur)
        self._path_hint.setText(f"Using file: {p.name}")
        self._clip_combo.setCurrentIndex(0)

    def _emit_transcribe(self) -> None:
        model = self._current_model_size()
        lang = self._current_whisper_language()
        if self._external is not None:
            path, a, b = self._external
            self.transcribe_requested.emit(
                MayaTranscribePayload(path, a, b, model, lang)
            )
            return
        cid = self._clip_combo.currentData()
        if not cid or cid not in self._clips:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.information(
                self.widget(),
                "Maya",
                "Select a timeline clip or click Browse to pick a file.",
            )
            return
        clip = self._clips[cid]
        self.transcribe_requested.emit(
            MayaTranscribePayload(
                clip.source_path,
                clip.source_in_ms,
                clip.source_out_ms,
                model,
                lang,
            )
        )

    def _emit_send(self) -> None:
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        self.send_message_requested.emit(text)

    def set_transcript_text(self, text: str) -> None:
        self._transcript.setPlainText(text)

    def transcript(self) -> str:
        return self._transcript.toPlainText().strip()

    def append_user_line(self, text: str) -> None:
        self._chat.append(f"<p style='color:#8A8A96;'><b>You:</b> {self._esc(text)}</p>")

    def append_maya_line(self, text: str) -> None:
        self._chat.append(f"<p style='color:#5EE6D0;'><b>Maya:</b> {self._esc(text)}</p>")

    @staticmethod
    def _esc(s: str) -> str:
        return (
            s.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br/>")
        )

    def push_maya_turn(self, user: str, maya: str) -> None:
        self._history.append((user, maya))

    def maya_history(self) -> list[tuple[str, str]]:
        return list(self._history)

    def clear_chat(self) -> None:
        self._chat.clear()
        self._history.clear()
