"""Present Gemini B-roll ideas as clickable cards.

Each idea exposes search shortcuts for the main free stock-footage
sources (Pexels, Pixabay) plus a YouTube search fallback. We intentionally
do NOT auto-download - the user stays in control.
"""

from __future__ import annotations

from typing import Sequence
from urllib.parse import quote_plus

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ai.gemini_client import BrollIdea


def _format_ts(ms: int) -> str:
    total_s = max(0, int(ms // 1000))
    m, s = divmod(total_s, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _open_search(kind: str, query: str) -> None:
    urls = {
        "pexels": f"https://www.pexels.com/search/videos/{quote_plus(query)}/",
        "pixabay": f"https://pixabay.com/videos/search/{quote_plus(query)}/",
        "youtube": f"https://www.youtube.com/results?search_query={quote_plus(query)}",
    }
    url = urls.get(kind)
    if url:
        QDesktopServices.openUrl(QUrl(url))


class _BrollCard(QFrame):
    def __init__(self, idea: BrollIdea, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("brollCard")
        self.setStyleSheet(
            """
            QFrame#brollCard {
                background: #16161C;
                border: 1px solid #262631;
                border-radius: 10px;
            }
            QFrame#brollCard QLabel { color: #E6E6EC; }
            QFrame#brollCard QLabel#anchor { color: #8A8A96; font-style: italic; }
            QFrame#brollCard QLabel#ts {
                color: #5EE6D0;
                font-family: Consolas;
                font-weight: bold;
            }
            QFrame#brollCard QPushButton {
                padding: 4px 10px;
                border-radius: 6px;
                background: #1E1E28;
                color: #E6E6EC;
                border: 1px solid #2E2E3A;
            }
            QFrame#brollCard QPushButton:hover {
                background: #262632;
                border-color: #5EE6D0;
            }
            """
        )
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 12)
        outer.setSpacing(6)

        ts = QLabel(
            f"{_format_ts(idea.start_ms)} -> {_format_ts(idea.end_ms)}"
        )
        ts.setObjectName("ts")
        outer.addWidget(ts)

        concept = QLabel(idea.concept)
        concept.setWordWrap(True)
        concept.setStyleSheet("font-size: 14px;")
        outer.addWidget(concept)

        if idea.anchor_text:
            anchor = QLabel(f'"{idea.anchor_text}"')
            anchor.setObjectName("anchor")
            anchor.setWordWrap(True)
            outer.addWidget(anchor)

        if idea.search_keywords:
            kw_row = QHBoxLayout()
            kw_row.setSpacing(6)
            kw_label = QLabel("Keywords:")
            kw_label.setStyleSheet("color:#8A8A96;")
            kw_row.addWidget(kw_label)
            kw_row.addWidget(QLabel(", ".join(idea.search_keywords)))
            kw_row.addStretch(1)
            outer.addLayout(kw_row)

        primary_query = " ".join(idea.search_keywords) if idea.search_keywords else idea.concept

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        btn_pexels = QPushButton("Search Pexels")
        btn_pexels.setCursor(Qt.PointingHandCursor)
        btn_pexels.clicked.connect(lambda: _open_search("pexels", primary_query))
        btn_row.addWidget(btn_pexels)

        btn_pixabay = QPushButton("Pixabay")
        btn_pixabay.setCursor(Qt.PointingHandCursor)
        btn_pixabay.clicked.connect(lambda: _open_search("pixabay", primary_query))
        btn_row.addWidget(btn_pixabay)

        btn_yt = QPushButton("YouTube")
        btn_yt.setCursor(Qt.PointingHandCursor)
        btn_yt.clicked.connect(lambda: _open_search("youtube", primary_query))
        btn_row.addWidget(btn_yt)

        btn_row.addStretch(1)
        outer.addLayout(btn_row)


class BrollDialog(QDialog):
    def __init__(
        self,
        ideas: Sequence[BrollIdea],
        clip_name: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("B-Roll Suggestions")
        self.setModal(True)
        self.resize(680, 640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QLabel(
            f"<b>{len(ideas)}</b> B-roll ideas for "
            f"<span style='color:#5EE6D0'>{clip_name}</span>"
        )
        header.setStyleSheet("color:#E6E6EC; font-size: 14px;")
        layout.addWidget(header)

        hint = QLabel(
            "Click a source button to open a web search in your browser. "
            "Download the footage you like and drop it back onto the timeline."
        )
        hint.setStyleSheet("color:#8A8A96;")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        content = QWidget(scroll)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(10)

        if not ideas:
            empty = QLabel(
                "Gemini didn't return any B-roll ideas for this clip. "
                "Try again with a clip that has spoken audio."
            )
            empty.setStyleSheet("color:#8A8A96;")
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            content_layout.addWidget(empty)
        else:
            for idea in ideas:
                content_layout.addWidget(_BrollCard(idea))
            content_layout.addStretch(1)

        scroll.setWidget(content)
        layout.addWidget(scroll, stretch=1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons, alignment=Qt.AlignRight)
