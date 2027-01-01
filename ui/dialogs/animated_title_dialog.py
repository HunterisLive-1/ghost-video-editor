"""Phase 12.1 — pick a cataloged title preset and insert a :class:`TextClip` at the playhead."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
)

from engine.project import ProjectModel
from engine.title_animator import build_text_clip_from_preset, list_preset_meta


class AnimatedTitleDialog(QDialog):
    def __init__(self, parent, *, project: ProjectModel) -> None:
        super().__init__(parent)
        self._project = project
        self.setWindowTitle("Animated title templates")
        self.setMinimumSize(520, 480)

        root = QVBoxLayout(self)
        root.addWidget(
            QLabel(
                "Choose a preset. Exports use FFmpeg drawtext on the TEXT track; "
                "motion styles may use multiple stacked filters."
            )
        )

        self._list = QListWidget()
        self._list.setAlternatingRowColors(True)
        meta = list_preset_meta()
        current_cat = ""
        for m in sorted(meta, key=lambda x: (str(x.get("category", "")), str(x.get("name", "")))):
            cat = str(m.get("category", "General"))
            if cat != current_cat:
                current_cat = cat
                head = QListWidgetItem(f"— {cat} —")
                head.setFlags(Qt.NoItemFlags)
                self._list.addItem(head)
            item = QListWidgetItem(m.get("name", m["id"]))
            item.setData(Qt.UserRole, m["id"])
            item.setToolTip(m.get("description", ""))
            self._list.addItem(item)
        for i in range(self._list.count()):
            row = self._list.item(i)
            if row is not None and row.data(Qt.UserRole):
                self._list.setCurrentRow(i)
                break
        self._list.currentItemChanged.connect(self._on_sel)
        root.addWidget(self._list, stretch=1)

        self._desc = QTextEdit()
        self._desc.setReadOnly(True)
        self._desc.setMaximumHeight(72)
        self._desc.setPlaceholderText("Preset description")
        root.addWidget(self._desc)

        form = QFormLayout()
        self._title = QLineEdit("Your title")
        self._dur = QSpinBox()
        self._dur.setRange(500, 120_000)
        self._dur.setValue(4000)
        self._dur.setSingleStep(500)
        self._dur.setSuffix(" ms")
        form.addRow("Text:", self._title)
        form.addRow("Duration:", self._dur)
        root.addLayout(form)

        row = QHBoxLayout()
        self._hint = QLabel(
            f"Inserts at playhead ({project.position_ms} ms) on the TEXT track."
        )
        self._hint.setStyleSheet("color: #9ab; font-size: 11px;")
        row.addWidget(self._hint)
        root.addLayout(row)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        box.accepted.connect(self._on_ok)
        box.rejected.connect(self.reject)
        root.addWidget(box)

        self._sync_desc()

    def _on_sel(self) -> None:
        self._sync_desc()

    def _sync_desc(self) -> None:
        it = self._list.currentItem()
        if it is None:
            self._desc.clear()
            return
        tid = it.data(Qt.UserRole)
        if not isinstance(tid, str):
            self._desc.clear()
            return
        for m in list_preset_meta():
            if m.get("id") == tid:
                self._desc.setPlainText(m.get("description", ""))
                return

    def _on_ok(self) -> None:
        it = self._list.currentItem()
        if it is None or not (it.flags() & Qt.ItemIsSelectable):
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.information(
                self,
                "Title templates",
                "Select a title preset from the list (not a section header).",
            )
            return
        tid = it.data(Qt.UserRole)
        if not isinstance(tid, str) or not tid.strip():
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.information(
                self,
                "Title templates",
                "Select a title preset from the list.",
            )
            return
        text = self._title.text().strip() or "Title"
        try:
            tc = build_text_clip_from_preset(
                tid,
                text,
                self._project.position_ms,
                self._dur.value(),
            )
        except KeyError:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.warning(
                self,
                "Preset",
                f"Unknown preset: {tid!r}",
            )
            return
        self._project.insert_text_clip(tc)
        self.accept()
