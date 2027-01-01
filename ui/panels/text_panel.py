"""Add and edit timeline text titles (Phase 7.1)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)

from engine.project import ProjectModel
from engine.text_clip import TextAnimation, TextClip
from ui.dialogs.animated_title_dialog import AnimatedTitleDialog
from ui.dialogs.kinetic_text_dialog import KineticTextDialog
from ui.dialogs.lower_third_dialog import LowerThirdDialog

from ._common import PanelFrame


class TextPanel(PanelFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Text / Titles",
            subtitle="Titles on the TEXT track burn into export (single main-clip paths).",
            parent=parent,
        )
        self._project: ProjectModel | None = None
        self._loading = False

        self._list = QListWidget()
        self._list.currentItemChanged.connect(self._on_list_selection)
        self.body.addWidget(QLabel("Timeline titles"))
        self.body.addWidget(self._list, stretch=1)

        self._body = QPlainTextEdit()
        self._body.setPlaceholderText("Title or paragraph…")
        self._body.setMaximumBlockCount(12)
        self._body.textChanged.connect(self._on_fields_changed)
        self.body.addWidget(self._body)

        form = QFormLayout()
        self._size = QSpinBox()
        self._size.setRange(12, 160)
        self._size.setValue(52)
        self._size.valueChanged.connect(self._on_fields_changed)

        self._anim = QComboBox()
        for val, lab in (
            ("none", "None"),
            ("fade_in", "Fade in"),
            ("fade_out", "Fade out"),
            ("fade_in_out", "Fade in + out"),
        ):
            self._anim.addItem(lab, val)
        self._anim.currentIndexChanged.connect(self._on_fields_changed)

        self._fade_in = QSpinBox()
        self._fade_in.setRange(0, 5000)
        self._fade_in.setValue(500)
        self._fade_in.setSuffix(" ms")
        self._fade_in.valueChanged.connect(self._on_fields_changed)

        self._fade_out = QSpinBox()
        self._fade_out.setRange(0, 5000)
        self._fade_out.setValue(500)
        self._fade_out.setSuffix(" ms")
        self._fade_out.valueChanged.connect(self._on_fields_changed)

        form.addRow("Font size", self._size)
        form.addRow("Animation", self._anim)
        form.addRow("Fade in", self._fade_in)
        form.addRow("Fade out", self._fade_out)
        self.body.addLayout(form)

        row = QHBoxLayout()
        self._add_btn = QPushButton("Add at playhead")
        self._add_btn.clicked.connect(self._on_add)
        self._lower_btn = QPushButton("Lower third…")
        self._lower_btn.clicked.connect(self._on_lower_third)
        self._title_tpl_btn = QPushButton("Title templates…")
        self._title_tpl_btn.setToolTip("Phase 12.1 — pick an animated title preset")
        self._title_tpl_btn.clicked.connect(self._on_title_templates)
        self._kinetic_btn = QPushButton("Kinetic text…")
        self._kinetic_btn.setToolTip("Phase 12.2 — one word per beat (markers and/or audio)")
        self._kinetic_btn.clicked.connect(self._on_kinetic_text)
        row.addWidget(self._add_btn)
        row.addWidget(self._lower_btn)
        row.addWidget(self._title_tpl_btn)
        row.addWidget(self._kinetic_btn)
        row.addStretch(1)
        self.body.addLayout(row)

    def bind_project(self, project: ProjectModel) -> None:
        self._project = project
        project.text_clip_added.connect(self._sync_list)
        project.text_clip_updated.connect(self._sync_list)
        project.text_clip_removed.connect(self._sync_list)
        project.position_changed.connect(self._on_position_changed)
        self._sync_list()

    def _on_position_changed(self, _ms: int) -> None:
        if self._project is None:
            return
        self._add_btn.setToolTip(
            f"Insert at {self._project.position_ms} ms on the TEXT lane."
        )

    def _sync_list(self, *_args: object) -> None:
        if self._project is None:
            return
        cur_id = None
        cur = self._list.currentItem()
        if cur is not None:
            cur_id = cur.data(Qt.UserRole)
        self._list.blockSignals(True)
        self._list.clear()
        for tc in sorted(
            self._project.iter_text_clips(),
            key=lambda t: t.timeline_start_ms,
        ):
            item = QListWidgetItem(
                f"{tc.timeline_start_ms // 1000:02d}s · "
                f"{tc.text.replace(chr(10), ' ')[:32]}"
            )
            item.setData(Qt.UserRole, tc.id)
            self._list.addItem(item)
        self._list.blockSignals(False)
        if cur_id:
            for i in range(self._list.count()):
                it = self._list.item(i)
                if it is not None and it.data(Qt.UserRole) == cur_id:
                    self._list.setCurrentItem(it)
                    break
        if self._list.currentItem() is None and self._list.count():
            self._list.setCurrentRow(0)

    def _on_list_selection(self, cur: QListWidgetItem | None, _prev) -> None:
        self._loading = True
        try:
            if self._project is None or cur is None:
                self._body.clear()
                return
            cid = cur.data(Qt.UserRole)
            tc = self._project.get_text_clip(cid) if cid else None
            if tc is None:
                self._body.clear()
                return
            self._body.setPlainText(tc.text)
            self._size.setValue(int(tc.font_size))
            idx = self._anim.findData(tc.animation.kind)
            self._anim.setCurrentIndex(max(0, idx))
            self._fade_in.setValue(int(tc.animation.fade_in_ms))
            self._fade_out.setValue(int(tc.animation.fade_out_ms))
        finally:
            self._loading = False

    def _on_fields_changed(self, *_args: object) -> None:
        if self._loading or self._project is None:
            return
        cur = self._list.currentItem()
        if cur is None:
            return
        cid = cur.data(Qt.UserRole)
        tc = self._project.get_text_clip(cid) if cid else None
        if tc is None:
            return
        kind = self._anim.currentData()
        if not isinstance(kind, str):
            kind = "fade_in"
        updated = TextClip(
            id=tc.id,
            text=self._body.toPlainText().strip() or "Title",
            timeline_start_ms=tc.timeline_start_ms,
            duration_ms=tc.duration_ms,
            font_family=tc.font_family,
            font_file=tc.font_file,
            font_size=self._size.value(),
            font_color=tc.font_color,
            box=tc.box,
            box_color=tc.box_color,
            x_expr=tc.x_expr,
            y_expr=tc.y_expr,
            animation=TextAnimation(
                kind=kind,
                fade_in_ms=self._fade_in.value(),
                fade_out_ms=self._fade_out.value(),
            ),
            template_id=None,
            kinetic_words=None,
            kinetic_style=tc.kinetic_style,
        )
        self._project.replace_text_clip(updated)

    def _on_add(self) -> None:
        if self._project is None:
            return
        at = self._project.position_ms
        self._project.add_text_clip(
            text="Title",
            timeline_start_ms=at,
            duration_ms=4000,
            font_size=self._size.value(),
            animation=TextAnimation(kind="fade_in", fade_in_ms=500, fade_out_ms=500),
        )

    def _on_lower_third(self) -> None:
        if self._project is None:
            return
        dlg = LowerThirdDialog(self, project=self._project)
        dlg.exec()

    def _on_title_templates(self) -> None:
        if self._project is None:
            return
        dlg = AnimatedTitleDialog(self, project=self._project)
        dlg.exec()

    def _on_kinetic_text(self) -> None:
        if self._project is None:
            return
        dlg = KineticTextDialog(self, project=self._project)
        dlg.exec()
