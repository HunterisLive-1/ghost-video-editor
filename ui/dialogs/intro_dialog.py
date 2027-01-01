"""Insert bundled intro (and optional outro) clips on the timeline (Phase 7.3)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from engine.intro_catalog import IntroStyle, intro_video_path, load_intro_styles
from engine.intro_worker import generate_intro_assets
from engine.project import ProjectModel


class IntroDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        project: ProjectModel,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self.setWindowTitle("Intro / outro")
        self.resize(480, 360)

        self._styles = load_intro_styles()

        title = QLabel("Intro / outro")
        title.setStyleSheet("font-weight: bold;")

        self._swatch = QLabel()
        self._swatch.setFixedSize(200, 112)
        self._swatch.setObjectName("IntroSwatch")

        self._combo = QComboBox()
        for s in self._styles:
            self._combo.addItem(s.label, s.id)
        self._combo.currentIndexChanged.connect(self._on_style_changed)

        self._hint = QLabel("")
        self._hint.setWordWrap(True)
        self._hint.setObjectName("PanelSubtitle")

        self._line_title = QLineEdit()
        self._line_title.setPlaceholderText("Show or episode title (optional)")

        self._chk_outro = QCheckBox("Add matching outro at end of timeline")
        self._chk_outro.setChecked(True)

        self._btn_gen = QPushButton("Generate template videos…")
        self._btn_gen.setToolTip(
            "Creates MP4 stubs under assets/templates/intros (requires bundled ffmpeg)."
        )
        self._btn_gen.clicked.connect(self._on_regenerate)

        form = QFormLayout()
        form.addRow("Style", self._combo)
        form.addRow("Title on intro", self._line_title)
        form.addRow("", self._chk_outro)

        row = QHBoxLayout()
        row.addWidget(self._swatch)
        row.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addWidget(title)
        root.addLayout(row)
        root.addWidget(self._hint)
        root.addLayout(form)
        root.addWidget(self._btn_gen)
        root.addWidget(buttons)

        if self._combo.count():
            self._on_style_changed()

    def _current_style(self) -> IntroStyle | None:
        sid = self._combo.currentData()
        if not isinstance(sid, str):
            return None
        for s in self._styles:
            if s.id == sid:
                return s
        return None

    def _on_style_changed(self, *_args: int) -> None:
        s = self._current_style()
        if s is None:
            self._hint.setText("No intro styles in manifest.")
            self._swatch.setStyleSheet("")
            return
        self._hint.setText(s.description)
        hx = s.preview_hex.lstrip("#")
        if len(hx) == 6:
            self._swatch.setStyleSheet(
                f"QLabel#IntroSwatch {{ background-color: #{hx}; border-radius: 6px; border: 1px solid #444; }}"
            )
        else:
            self._swatch.setStyleSheet("")

    def _ensure_assets(self) -> bool:
        s = self._current_style()
        if s is None:
            return False
        ip = intro_video_path(s.intro_file)
        op = intro_video_path(s.outro_file)
        if ip.is_file() and op.is_file():
            return True
        try:
            generate_intro_assets()
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Intro templates",
                f"Could not generate intro videos:\n{exc}",
            )
            return False
        if not ip.is_file() or not op.is_file():
            QMessageBox.warning(
                self,
                "Intro templates",
                "Generation finished but expected files are still missing.",
            )
            return False
        return True

    def _on_regenerate(self) -> None:
        try:
            generate_intro_assets()
            QMessageBox.information(
                self,
                "Intro templates",
                "Template videos were written to assets/templates/intros.",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Intro templates", str(exc))

    def _on_accept(self) -> None:
        if not self._styles:
            QMessageBox.warning(
                self,
                "Intro / outro",
                "No styles defined. Check assets/templates/intros/manifest.json",
            )
            return
        s = self._current_style()
        if s is None:
            return
        if not self._ensure_assets():
            return
        ip = intro_video_path(s.intro_file)
        op = intro_video_path(s.outro_file)
        title = self._line_title.text().strip() or None
        self._project.insert_intro_outro_bundle(
            intro_path=ip,
            intro_duration_ms=s.duration_ms,
            title=title,
            title_font_color=s.title_font_color,
            add_outro=self._chk_outro.isChecked(),
            outro_path=op if self._chk_outro.isChecked() else None,
            outro_duration_ms=s.duration_ms if self._chk_outro.isChecked() else None,
        )
        self.accept()
