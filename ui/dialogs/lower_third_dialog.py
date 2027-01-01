"""Pick a lower-third template and insert a ``TextClip`` (Phase 7.2)."""

from __future__ import annotations

import copy

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from engine.lower_third_catalog import LowerThirdTemplate, load_lower_third_templates
from engine.project import ProjectModel
class LowerThirdDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        project: ProjectModel,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self.setWindowTitle("Lower third")
        self.resize(520, 420)

        self._templates = load_lower_third_templates()

        title = QLabel("Lower third")
        title.setStyleSheet("font-weight: bold;")

        self._combo = QComboBox()
        for t in self._templates:
            self._combo.addItem(t.label, t.id)
        self._combo.currentIndexChanged.connect(self._on_template_changed)

        self._hint = QLabel("")
        self._hint.setWordWrap(True)
        self._hint.setObjectName("PanelSubtitle")

        self._headline = QLineEdit()
        self._headline.setPlaceholderText("Headline / name")
        self._subtitle = QLineEdit()
        self._subtitle.setPlaceholderText("Subtitle / role (optional)")

        self._duration = QSpinBox()
        self._duration.setRange(500, 120_000)
        self._duration.setSuffix(" ms")
        self._duration.setSingleStep(500)

        self._preview = QTextEdit()
        self._preview.setReadOnly(True)
        self._preview.setMaximumHeight(72)
        self._preview.setPlaceholderText("FFmpeg position preview…")

        form = QFormLayout()
        form.addRow("Template", self._combo)
        form.addRow("Headline", self._headline)
        form.addRow("Subtitle", self._subtitle)
        form.addRow("On-screen duration", self._duration)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addWidget(title)
        root.addWidget(self._hint)
        root.addLayout(form)
        root.addWidget(QLabel("Layout (read-only)"))
        root.addWidget(self._preview)
        root.addWidget(buttons)

        if self._combo.count():
            self._on_template_changed()

    def _current_template(self) -> LowerThirdTemplate | None:
        tid = self._combo.currentData()
        if not isinstance(tid, str):
            return None
        for t in self._templates:
            if t.id == tid:
                return t
        return None

    def _on_template_changed(self, *_args: int) -> None:
        t = self._current_template()
        if t is None:
            self._hint.setText("No templates in manifest.")
            self._preview.clear()
            return
        self._hint.setText(t.description)
        self._duration.setValue(t.default_duration_ms)
        self._preview.setPlainText(
            f"x={t.x_expr}\n"
            f"y={t.y_expr}\n"
            f"font_size={t.font_size}  color={t.font_color}\n"
            f"box_color={t.box_color}"
        )

    def _on_accept(self) -> None:
        if not self._templates:
            QMessageBox.warning(
                self,
                "Lower third",
                "No templates found. Check assets/templates/lower_thirds/manifest.json",
            )
            return
        t = self._current_template()
        if t is None:
            return
        head = self._headline.text().strip()
        sub = self._subtitle.text().strip()
        body = f"{head}\n{sub}" if sub else (head or "Your name")
        anim = copy.deepcopy(t.animation)
        self._project.add_text_clip(
            text=body,
            timeline_start_ms=self._project.position_ms,
            duration_ms=self._duration.value(),
            font_size=t.font_size,
            font_color=t.font_color,
            box=t.box,
            box_color=t.box_color,
            x_expr=t.x_expr,
            y_expr=t.y_expr,
            animation=anim,
        )
        self.accept()
