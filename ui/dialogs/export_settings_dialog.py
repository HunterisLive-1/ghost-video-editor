"""Modal for choosing Phase 4 export codec, container, resolution, and quality.

Phase 8.1 adds a **Platform presets** tab and aspect / Shorts duration hints.

Settings persist via ``QSettings`` under ``GhostEditor/export_preset``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from engine.export_presets import (
    PLATFORM_PRESETS,
    ContainerFormat,
    ExportPreset,
    QualityPreset,
    ResolutionMode,
    VideoCodec,
    default_preset,
    describe_preset_vs_source_aspect,
    describe_shorts_duration_notice,
)
from engine.media_probe import probe as probe_media
from engine.project import TRACK_VIDEO, ProjectModel

_SETTINGS_GROUP = "GhostEditor"


def load_stored_preset() -> ExportPreset:
    s = QSettings()
    s.beginGroup(_SETTINGS_GROUP)
    stream = s.value("export_stream_copy", False, type=bool)
    container = s.value("export_container", ContainerFormat.MP4.value, type=str)
    res = s.value("export_resolution", ResolutionMode.P1080.value, type=str)
    vcodec = s.value("export_vcodec", VideoCodec.H264.value, type=str)
    qual = s.value("export_quality", QualityPreset.MEDIUM.value, type=str)
    s.endGroup()
    try:
        return ExportPreset(
            stream_copy=stream,
            container=ContainerFormat(container),
            resolution=ResolutionMode(res),
            video_codec=VideoCodec(vcodec),
            quality=QualityPreset(qual),
        )
    except ValueError:
        return default_preset()


def save_preset(preset: ExportPreset) -> None:
    s = QSettings()
    s.beginGroup(_SETTINGS_GROUP)
    s.setValue("export_stream_copy", preset.stream_copy)
    s.setValue("export_container", preset.container.value)
    s.setValue("export_resolution", preset.resolution.value)
    s.setValue("export_vcodec", preset.video_codec.value)
    s.setValue("export_quality", preset.quality.value)
    s.endGroup()


def _first_video_source_size(project: ProjectModel | None) -> tuple[int, int] | None:
    if project is None:
        return None
    clips = sorted(
        (c for c in project.iter_clips() if c.track_id == TRACK_VIDEO),
        key=lambda c: c.timeline_start_ms,
    )
    if not clips:
        return None
    path = clips[0].source_path
    try:
        info = probe_media(path)
    except Exception:
        return None
    if info.width and info.height:
        return (int(info.width), int(info.height))
    return None


_RESOLUTION_LABELS: dict[ResolutionMode, str] = {
    ResolutionMode.SOURCE: "Original resolution",
    ResolutionMode.P1080: "1080p height (fit, landscape-friendly)",
    ResolutionMode.P2160: "4K / 2160p height (fit)",
    ResolutionMode.P1080x1920: "1080×1920 vertical (crop fill)",
    ResolutionMode.P720x1280: "720×1280 vertical (crop fill)",
    ResolutionMode.P1920x1080: "1920×1080 (pad to exact 16:9)",
    ResolutionMode.P1080x1080: "1080×1080 square (center crop)",
}


class ExportSettingsDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        project: ProjectModel | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export Settings")
        self.setModal(True)
        self.resize(520, 440)

        self._project = project
        self._ref_size = _first_video_source_size(project)
        self._timeline_ms = project.duration_ms if project is not None else None

        self._preset = load_stored_preset()

        root = QVBoxLayout(self)
        root.setSpacing(8)

        tabs = QTabWidget(self)
        tabs.addTab(self._build_general_tab(), "General")
        tabs.addTab(self._build_platform_tab(), "Platform presets")
        root.addWidget(tabs)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._restore_defaults)
        root.addWidget(buttons)

        self._sync_enabled()
        self._refresh_warnings()

    def _build_general_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        intro = QLabel(
            "Choose how re-encoded exports behave. Stream copy is fastest but "
            "keeps the original codec; re-encode applies resolution and quality."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color:#8A8A96;")
        layout.addWidget(intro)

        self._stream = QCheckBox("Use stream copy only (no re-encode, fastest)")
        self._stream.setToolTip(
            "Matches Phase 2 trim export: -c copy. Ignores codec and resolution below."
        )
        self._stream.setChecked(self._preset.stream_copy)
        self._stream.stateChanged.connect(self._on_any_change)
        layout.addWidget(self._stream)

        opts = QGroupBox("Re-encode options")
        form = QFormLayout(opts)

        self._container = QComboBox()
        for c in ContainerFormat:
            self._container.addItem(c.value.upper(), c)
        self._set_combo(self._container, self._preset.container)
        self._container.currentIndexChanged.connect(self._on_any_change)

        self._resolution = QComboBox()
        for r in ResolutionMode:
            label = _RESOLUTION_LABELS.get(r, r.value)
            self._resolution.addItem(label, r)
        self._set_combo(self._resolution, self._preset.resolution)
        self._resolution.currentIndexChanged.connect(self._on_any_change)

        self._vcodec = QComboBox()
        for v in VideoCodec:
            self._vcodec.addItem(v.value.upper(), v)
        self._set_combo(self._vcodec, self._preset.video_codec)
        self._vcodec.currentIndexChanged.connect(self._on_any_change)

        self._quality = QComboBox()
        for q in QualityPreset:
            self._quality.addItem(q.value.title(), q)
        self._set_combo(self._quality, self._preset.quality)
        self._quality.currentIndexChanged.connect(self._on_any_change)

        form.addRow("Container:", self._container)
        form.addRow("Resolution:", self._resolution)
        form.addRow("Video codec:", self._vcodec)
        form.addRow("Quality:", self._quality)
        layout.addWidget(opts)

        hint = QLabel("WebM forces VP9 + Opus. MP4 uses H.264 or HEVC + AAC.")
        hint.setStyleSheet("color:#8A8A96; font-size: 11px;")
        layout.addWidget(hint)

        self._warnings = QLabel("")
        self._warnings.setWordWrap(True)
        self._warnings.setStyleSheet(
            "color:#E8B84A; background:#2A2418; padding:8px; border-radius:6px;"
        )
        self._warnings.hide()
        layout.addWidget(self._warnings)

        layout.addStretch(1)
        return page

    def _build_platform_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)

        blurb = QLabel(
            "Pick a destination to fill the General tab. You can still tweak "
            "codec or quality before saving."
        )
        blurb.setWordWrap(True)
        blurb.setStyleSheet("color:#8A8A96;")
        layout.addWidget(blurb)

        self._platform_list = QListWidget()
        for recipe in PLATFORM_PRESETS:
            item = QListWidgetItem(recipe.label)
            item.setToolTip(recipe.description)
            self._platform_list.addItem(item)
        self._platform_list.currentRowChanged.connect(self._on_platform_row)
        layout.addWidget(self._platform_list, stretch=1)

        self._platform_desc = QLabel("Select a platform above.")
        self._platform_desc.setWordWrap(True)
        self._platform_desc.setStyleSheet("color:#B8B8C4;")
        layout.addWidget(self._platform_desc)

        row = QHBoxLayout()
        apply_btn = QPushButton("Apply preset to General tab")
        apply_btn.setCursor(Qt.PointingHandCursor)
        apply_btn.clicked.connect(self._apply_selected_platform)
        row.addWidget(apply_btn)
        row.addStretch(1)
        layout.addLayout(row)

        return page

    def _on_platform_row(self, row: int) -> None:
        if row < 0 or row >= len(PLATFORM_PRESETS):
            self._platform_desc.setText("Select a platform above.")
            return
        self._platform_desc.setText(PLATFORM_PRESETS[row].description)

    def _apply_selected_platform(self) -> None:
        row = self._platform_list.currentRow()
        if row < 0 or row >= len(PLATFORM_PRESETS):
            QMessageBox.information(
                self,
                "Platform preset",
                "Select a platform in the list first.",
            )
            return
        recipe = PLATFORM_PRESETS[row]
        self._stream.setChecked(False)
        p = recipe.preset
        self._set_combo(self._container, p.container)
        self._set_combo(self._resolution, p.resolution)
        self._set_combo(self._vcodec, p.video_codec)
        self._set_combo(self._quality, p.quality)
        self._sync_enabled()
        self._refresh_warnings()

    def _on_any_change(self, *_args: int) -> None:
        self._sync_enabled()
        self._refresh_warnings()

    def _set_combo(self, box: QComboBox, value) -> None:
        for i in range(box.count()):
            if box.itemData(i) == value:
                box.setCurrentIndex(i)
                return

    def _sync_enabled(self) -> None:
        on = not self._stream.isChecked()
        for w in (self._container, self._resolution, self._vcodec, self._quality):
            w.setEnabled(on)

    def _preset_from_ui(self) -> ExportPreset:
        stream = self._stream.isChecked()
        container: ContainerFormat = self._container.currentData()
        resolution: ResolutionMode = self._resolution.currentData()
        vcodec: VideoCodec = self._vcodec.currentData()
        quality: QualityPreset = self._quality.currentData()

        if not stream:
            if container == ContainerFormat.WEBM:
                vcodec = VideoCodec.VP9
            elif vcodec == VideoCodec.VP9:
                container = ContainerFormat.WEBM

        return ExportPreset(
            stream_copy=stream,
            container=container,
            resolution=resolution,
            video_codec=vcodec,
            quality=quality,
        )

    def _refresh_warnings(self) -> None:
        cand = self._preset_from_ui()
        lines: list[str] = []
        if self._ref_size is None and self._project is not None:
            lines.append(
                "Could not read the first VIDEO clip's resolution — aspect hints are disabled."
            )
        asp = describe_preset_vs_source_aspect(cand, self._ref_size)
        if asp:
            lines.append(asp)
        sh = describe_shorts_duration_notice(cand, self._timeline_ms)
        if sh:
            lines.append(sh)
        if lines:
            self._warnings.setText("\n\n".join(lines))
            self._warnings.show()
        else:
            self._warnings.hide()

    def _restore_defaults(self) -> None:
        self._preset = default_preset()
        self._stream.setChecked(self._preset.stream_copy)
        self._set_combo(self._container, self._preset.container)
        self._set_combo(self._resolution, self._preset.resolution)
        self._set_combo(self._vcodec, self._preset.video_codec)
        self._set_combo(self._quality, self._preset.quality)
        self._sync_enabled()
        self._refresh_warnings()

    def _accept(self) -> None:
        self._preset = self._preset_from_ui()
        notes: list[str] = []
        a = describe_preset_vs_source_aspect(self._preset, self._ref_size)
        if a:
            notes.append(a)
        s = describe_shorts_duration_notice(self._preset, self._timeline_ms)
        if s:
            notes.append(s)
        if notes:
            QMessageBox.warning(
                self,
                "Export settings",
                "\n\n".join(notes),
            )
        save_preset(self._preset)
        self.accept()

    def preset(self) -> ExportPreset:
        return self._preset
