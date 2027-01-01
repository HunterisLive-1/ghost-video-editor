"""Ghost Editor main window.

Owns the ``ProjectModel`` and the ``VlcPreviewEngine`` and wires the four
panels together:

- Asset Library double-click / drop -> import via ffprobe -> ProjectModel.
- Timeline -> seek_requested -> ProjectModel + preview engine seek.
- Preview engine position_changed -> ProjectModel.set_position.
- Timeline context menu / shortcuts -> split / delete / trim-export.
- TrimExportWorker / EncodeExportWorker (QThread) -> SequentialRenderRunner + status bar.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QKeySequence,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QWidget,
)

from ai.gemini_client import (
    BrollIdea,
    CutSuggestion,
    status as gemini_status,
)
from engine.broll_worker import BrollRequest, BrollResult, BrollWorker
from engine.command_history import (
    AddClipCommand,
    AddTextClipCommand,
    CommandHistory,
    MacroCommand,
    RemoveClipCommand,
    RemoveTextClipCommand,
    TrimClipCommand,
    SetChromaKeyCommand,
    SetEffectsCommand,
    SetPipSettingsCommand,
    SetAudioOffsetCommand,
    SetColorSettingsCommand,
    SetStickerSettingsCommand,
    SetTransitionCommand,
    SetFaceFocusCommand,
    SplitClipCommand,
)
from engine.burnin_worker import BurnInRequest, BurnInWorker
from engine.cut_worker import TrimExportRequest, TrimExportWorker
from engine.auto_edit_worker import AutoEditResult, AutoEditRequest, AutoEditWorker
from engine.color_match_worker import ColorMatchRequest, ColorMatchResult, ColorMatchWorker
from engine.highlight_reel_worker import HighlightReelRequest, HighlightReelWorker
from engine.music_suggest_worker import MusicSuggestRequest, MusicSuggestResult, MusicSuggestWorker
from engine.gaming.video_downloader import VideoDownloadWorker
from engine.maya_chat_worker import MayaChatRequest, MayaChatWorker
from engine.encode_export_worker import (
    EncodeExportRequest,
    EncodeExportWorker,
    TimelineMergeExportRequest,
    TimelineMergeExportWorker,
)
from engine.face_blur_worker import (
    FaceBlurRequest,
    FaceBlurResult,
    FaceBlurWorker,
)
from engine.face_track_worker import FaceTrackRequest, FaceTrackResult, FaceTrackWorker
from engine.batch_platform_export import build_timeline_merge_batch_jobs
from engine.caption_style_worker import CaptionStyleRequest, CaptionStyleWorker
from engine.content_splitter import (
    ContentSplitRequest,
    ContentSplitResult,
    ContentSplitWorker,
)
from engine.thumbnail_worker import ThumbnailWorker
from engine.pip_export import pip_bundle_for_main_video_clip, project_has_overlay_clips
from engine.sticker_worker import path_looks_like_sticker
from engine.text_clip import (
    TextAnimation,
    project_has_text_clips,
    text_clips_for_video_export,
)
from engine.ffmpeg_runner import probe_version
from engine.render_queue import SequentialRenderRunner
from engine.speed_worker import (
    SpeedProcessRequest,
    SpeedWorker,
    make_temp_speed_output_path,
)
from engine.audio_mix import any_solo_active, effective_muted, track_audio_filter
from engine.media_probe import probe as probe_media
from engine.preview_engine import VlcPreviewEngine
from engine.project import (
    Clip,
    ProjectModel,
    TRACK_AUDIO,
    TRACK_OVERLAY,
    TRACK_SUBS,
    TRACK_TEXT,
    TRACK_VIDEO,
    guess_track_for,
    is_supported,
)
from engine.smart_cut_worker import SmartCutRequest, SmartCutResult, SmartCutWorker
from engine.reframe_worker import (
    ReframeRequest,
    ReframeWorker,
    make_temp_reframe_output_path,
)
from engine.project_autosave import (
    AUTOSAVE_INTERVAL_MS,
    clear_session_autosave,
    read_session_autosave,
    write_session_autosave,
)
from engine.project_io import apply_snapshot_to_model, snapshot_data_has_recoverable_timeline
from engine.waveform_worker import WaveformWorker
from engine.smart_cut_v2_worker import SmartCutV2Request, SmartCutV2Result, SmartCutV2Worker
from engine.subtitles import Segment
from engine.subtitle_worker import SubtitleRequest, SubtitleResult, SubtitleWorker
from engine.worker import BaseWorker
from engine.whisper_worker import (
    WhisperDownloadWorker,
    WhisperTranscribeRequest,
    WhisperTranscribeWorker,
)
from ui.dialogs import (
    BrollDialog,
    ChromaKeyDialog,
    EffectsDialog,
    IntroDialog,
    PipDialog,
    SmartCutDialog,
    SmartCutV2Dialog,
    StickerDialog,
    SubtitlesDialog,
)
from ui.dialogs.export_settings_dialog import ExportSettingsDialog, load_stored_preset
from ui.dialogs.jl_cut_dialog import JLCutDialog
from ui.dialogs.reframe_dialog import ReframeDialog
from ui.dialogs.speed_dialog import SpeedDialog
from ui.dialogs.transitions_dialog import TransitionsDialog
from ui.dialogs.batch_platform_dialog import BatchPlatformDialog
from ui.dialogs.thumbnail_dialog import ThumbnailDialog
from ui.dialogs.seo_dialog import SeoDialog
from ui.dialogs.content_split_dialog import ContentSplitDialog
from ui.dialogs.face_blur_dialog import FaceBlurDialog
from ui.dialogs.chapters_dialog import ChaptersDialog
from ui.dialogs.recovery_dialog import ask_recover_unsaved_session
from ui.dialogs.end_screen_dialog import EndScreenDialog
from ui.dialogs.preferences_dialog import PreferencesDialog
from ui.dialogs.update_dialog import UpdateDialog
from ui.dialogs.auto_edit_dialog import AutoEditDialog
from ui.dialogs.highlight_reel_dialog import HighlightReelDialog
from ui.dialogs.music_suggest_dialog import MusicSuggestDialog
from ui.dialogs.beat_sync_dialog import BeatSyncDialog
from ui.panels import (
    AISidebar,
    AssetLibrary,
    AudioMixerPanel,
    ColorPanel,
    KeyframePanel,
    MediaLibraryPanel,
    PreviewPanel,
    TextPanel,
    TimelinePanel,
)
from ui.gaming.gaming_panel import GamingDock
from ui.panels.maya_chat_panel import MayaChatDock, MayaTranscribePayload
from utils import prefs as app_prefs
from utils import version as app_version
from utils.logger import log
from utils.updater import ReleaseInfo, UpdateCheckThread


class MainWindow(QMainWindow):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Ghost Editor")
        self.resize(1400, 780)
        self.setMinimumSize(960, 560)
        self.setAcceptDrops(True)

        self._project = ProjectModel(self)
        self._cmd_history = CommandHistory(self._project, self)
        self._preview_engine: VlcPreviewEngine | None = None
        self._export_runner = SequentialRenderRunner(self)
        self._active_ai_worker: BaseWorker | None = None
        self._maya_or_whisper_worker: BaseWorker | None = None
        self._maya_last_user: str | None = None
        self._active_ai_action: str | None = None
        self._engine_bound = False
        self._speed_worker: SpeedWorker | None = None
        self._reframe_worker: ReframeWorker | None = None
        self._face_track_worker: FaceTrackWorker | None = None
        self._face_blur_worker: FaceBlurWorker | None = None
        self._update_banner: QWidget | None = None
        self._update_worker: UpdateCheckThread | None = None
        self._geometry_restored: bool = False
        self._gaming_download_worker: VideoDownloadWorker | None = None
        self._post_show_tasks_done: bool = False
        self._tutorial_overlay: object | None = None
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(AUTOSAVE_INTERVAL_MS)
        self._autosave_timer.timeout.connect(self._on_session_autosave_timer)

        self._asset_library = AssetLibrary(self)
        self._media_library = MediaLibraryPanel(self)
        self._preview_panel = PreviewPanel(self)
        self._timeline_panel = TimelinePanel(self)
        self._audio_mixer = AudioMixerPanel(self)
        self._keyframe_panel = KeyframePanel(self)
        self._color_panel = ColorPanel(self)
        self._text_panel = TextPanel(self)
        self._ai_sidebar = AISidebar(self)

        self._timeline_panel.bind_project(self._project, self._cmd_history)
        self._project.clip_added.connect(self._on_clip_added_waveform)
        self._waveform_queue: list[str] = []
        self._waveform_worker: WaveformWorker | None = None
        self._audio_mixer.bind_project(self._project)
        self._project.track_settings_changed.connect(
            lambda _tid: self._apply_preview_mix()
        )
        self._keyframe_panel.bind_project(self._project)
        self._color_panel.bind_project(self._project)
        self._color_panel.set_command_history(self._cmd_history)
        self._text_panel.bind_project(self._project)

        self._asset_library.asset_double_clicked.connect(self._on_asset_double_clicked)
        self._media_library.file_ready.connect(self._on_stock_download_ready)
        self._timeline_panel.import_requested.connect(self._on_import_requested)
        self._timeline_panel.track_quick_add_requested.connect(
            self._on_timeline_track_quick_add
        )
        self._timeline_panel.seek_requested.connect(self._on_timeline_seek)
        self._timeline_panel.split_requested.connect(self._on_split_requested)
        self._timeline_panel.delete_requested.connect(self._on_delete_requested)
        self._timeline_panel.trim_export_requested.connect(self._on_trim_export_requested)
        self._timeline_panel.transition_set.connect(self._on_transition_set)
        self._timeline_panel.transition_dialog_requested.connect(
            self._on_transition_dialog_requested
        )
        self._timeline_panel.speed_dialog_requested.connect(self._on_speed_dialog_requested)
        self._timeline_panel.jl_dialog_requested.connect(self._on_jl_dialog_requested)
        self._timeline_panel.reframe_dialog_requested.connect(
            self._on_reframe_dialog_requested
        )
        self._timeline_panel.face_track_requested.connect(
            self._on_face_track_requested
        )
        self._timeline_panel.face_blur_requested.connect(
            self._on_face_blur_requested
        )
        self._timeline_panel.effects_dialog_requested.connect(
            self._on_effects_dialog_requested
        )
        self._timeline_panel.chromakey_dialog_requested.connect(
            self._on_chromakey_dialog_requested
        )
        self._timeline_panel.pip_dialog_requested.connect(
            self._on_pip_dialog_requested
        )
        self._timeline_panel.sticker_dialog_requested.connect(
            self._on_sticker_dialog_requested
        )
        self._timeline_panel.color_reference_set_requested.connect(
            self._on_color_reference_set_requested
        )
        self._timeline_panel.color_match_to_reference_requested.connect(
            self._on_color_match_to_reference_requested
        )
        self._timeline_panel.drop_feedback.connect(
            lambda msg: self.statusBar().showMessage(msg, 4000)
        )
        self._timeline_panel.clip_selection_changed.connect(
            self._keyframe_panel.set_clip_id
        )
        self._timeline_panel.clip_selection_changed.connect(
            self._color_panel.set_clip_id
        )
        self._preview_panel.seek_requested.connect(self._on_preview_seek)
        self._ai_sidebar.action_requested.connect(self._on_ai_action)
        self._ai_sidebar.whisper_download_requested.connect(self._on_whisper_download)
        self._ai_sidebar.maya_chat_toggle.connect(self._on_maya_chat_toggle)

        self.setCentralWidget(self._build_central())
        self._build_menu_bar()
        self._build_status_bar()
        self._install_shortcuts()

        self._export_runner.task_started.connect(self._on_export_task_started)
        self._export_runner.task_progress.connect(self._progress.setValue)
        self._export_runner.task_succeeded.connect(self._on_export_task_succeeded)
        self._export_runner.task_failed.connect(self._on_export_task_failed)
        self._export_runner.all_finished.connect(self._on_export_queue_finished)

        self._maya_dock = MayaChatDock(self)
        self._maya_dock.setAllowedAreas(
            Qt.BottomDockWidgetArea | Qt.RightDockWidgetArea
        )
        # Right edge: bottom docks get zero height when the central column is tall.
        self.addDockWidget(Qt.RightDockWidgetArea, self._maya_dock)
        self._maya_dock.hide()
        self._maya_dock.bind_project(self._project)
        self._maya_dock.transcribe_requested.connect(self._on_maya_whisper_transcribe)
        self._maya_dock.send_message_requested.connect(self._on_maya_send_message)
        self._maya_dock.visibilityChanged.connect(self._act_maya_panel.setChecked)

        self._gaming_dock = GamingDock(self)
        self._gaming_dock.setAllowedAreas(
            Qt.BottomDockWidgetArea | Qt.RightDockWidgetArea
        )
        self.addDockWidget(Qt.RightDockWidgetArea, self._gaming_dock)
        self._gaming_dock.hide()
        self._gaming_dock.download_requested.connect(self._on_gaming_download_requested)
        self._gaming_dock.visibilityChanged.connect(self._act_gaming_panel.setChecked)

    def _build_central(self) -> QWidget:
        top_split = QSplitter(Qt.Horizontal)
        top_split.setChildrenCollapsible(False)
        self._asset_tabs = QTabWidget()
        asset_tabs = self._asset_tabs
        asset_tabs.setDocumentMode(True)
        asset_tabs.addTab(self._asset_library, "Local")
        asset_tabs.addTab(self._media_library, "Stock")
        top_split.addWidget(asset_tabs)
        top_split.addWidget(self._preview_panel)
        top_split.setStretchFactor(0, 1)
        top_split.setStretchFactor(1, 3)
        top_split.setSizes([340, 900])

        tools_tabs = QTabWidget()
        tools_tabs.setDocumentMode(True)
        tools_tabs.setMinimumHeight(300)
        tools_tabs.addTab(self._audio_mixer, "Mixer")
        tools_tabs.addTab(self._keyframe_panel, "Keyframes")
        tools_tabs.addTab(self._color_panel, "Color")
        tools_tabs.addTab(self._text_panel, "Text")

        left_split = QSplitter(Qt.Vertical)
        left_split.setChildrenCollapsible(False)
        left_split.addWidget(top_split)
        left_split.addWidget(self._timeline_panel)
        left_split.addWidget(tools_tabs)
        left_split.setStretchFactor(0, 4)
        left_split.setStretchFactor(1, 3)
        left_split.setStretchFactor(2, 2)
        left_split.setSizes([300, 200, 200])

        main_split = QSplitter(Qt.Horizontal)
        main_split.setChildrenCollapsible(False)
        main_split.addWidget(left_split)
        main_split.addWidget(self._ai_sidebar)
        main_split.setStretchFactor(0, 5)
        main_split.setStretchFactor(1, 1)
        main_split.setSizes([1120, 280])

        return main_split

    def _encode_audio_filter_for_video_track(self) -> str | None:
        """Mixer settings for embedded audio on video clips (single-clip / batch encode)."""
        v = self._project.get_track_settings(TRACK_VIDEO)
        a = self._project.get_track_settings(TRACK_AUDIO)
        o = self._project.get_track_settings(TRACK_OVERLAY)
        return track_audio_filter(v, any_solo_active(v, a, o))

    def _build_menu_bar(self) -> None:
        menubar = self.menuBar()

        file_menu = menubar.addMenu("&File")
        act_new = QAction("New Project", self, shortcut=QKeySequence.New)
        act_open = QAction("Open Project...", self, shortcut=QKeySequence.Open)
        act_save = QAction("Save Project", self, shortcut=QKeySequence.Save)
        for a in (act_new, act_open, act_save):
            a.triggered.connect(self._not_implemented_yet)
            file_menu.addAction(a)
        file_menu.addSeparator()
        act_import = QAction("Import Media...", self, shortcut=QKeySequence("Ctrl+I"))
        act_import.triggered.connect(self._on_import_dialog)
        file_menu.addAction(act_import)
        act_intro = QAction("Intro / Outro…", self)
        act_intro.triggered.connect(self._on_intro_dialog)
        file_menu.addAction(act_intro)
        act_end = QAction("YouTube end screen…", self)
        act_end.triggered.connect(self._on_end_screen_dialog)
        file_menu.addAction(act_end)
        file_menu.addSeparator()
        act_export_settings = QAction("Export Settings...", self)
        act_export_settings.triggered.connect(self._on_export_settings_dialog)
        file_menu.addAction(act_export_settings)
        act_export_clip = QAction("Export with Settings...", self)
        act_export_clip.triggered.connect(self._on_export_with_settings)
        file_menu.addAction(act_export_clip)
        act_export_batch = QAction("Export Timeline (Batch)...", self)
        act_export_batch.triggered.connect(self._on_export_timeline_batch)
        file_menu.addAction(act_export_batch)
        act_export_merged = QAction("Export Timeline (Single File)...", self)
        act_export_merged.triggered.connect(self._on_export_timeline_merged)
        file_menu.addAction(act_export_merged)
        act_batch_platform = QAction("Batch platform export…", self)
        act_batch_platform.triggered.connect(self._on_batch_platform_export)
        file_menu.addAction(act_batch_platform)
        file_menu.addSeparator()
        act_quit = QAction("Exit", self, shortcut=QKeySequence.Quit)
        act_quit.triggered.connect(self.close)
        file_menu.addAction(act_quit)

        edit_menu = menubar.addMenu("&Edit")
        act_prefs = QAction("Preferences…", self)
        act_prefs.setShortcuts(
            [
                QKeySequence(QKeySequence.StandardKey.Preferences),
                QKeySequence("Ctrl+,"),
            ]
        )
        act_prefs.triggered.connect(self._on_preferences)
        edit_menu.addAction(act_prefs)
        edit_menu.addSeparator()
        self._act_undo = QAction("Undo", self, shortcut=QKeySequence.Undo)
        self._act_undo.triggered.connect(self._cmd_history.undo)
        self._act_undo.setEnabled(False)
        self._cmd_history.can_undo_changed.connect(self._act_undo.setEnabled)
        edit_menu.addAction(self._act_undo)

        self._act_redo = QAction("Redo", self, shortcut=QKeySequence.Redo)
        self._act_redo.triggered.connect(self._cmd_history.redo)
        self._act_redo.setEnabled(False)
        self._cmd_history.can_redo_changed.connect(self._act_redo.setEnabled)
        edit_menu.addAction(self._act_redo)

        for name, seq, fn in [
            ("Split at Playhead", QKeySequence("S"), self._split_at_playhead_action),
            ("Delete Selected", QKeySequence("Delete"), self._delete_selected_action),
        ]:
            a = QAction(name, self, shortcut=seq)
            a.triggered.connect(fn)
            edit_menu.addAction(a)
        edit_menu.addSeparator()
        act_beat = QAction("Beat sync…", self)
        act_beat.setShortcut(QKeySequence("Ctrl+Shift+B"))
        act_beat.triggered.connect(self._on_beat_sync_dialog)
        edit_menu.addAction(act_beat)

        view_menu = menubar.addMenu("&View")
        self._act_maya_panel = QAction("Maya Chat panel", self, checkable=True)
        self._act_maya_panel.setShortcut(QKeySequence("Ctrl+M"))
        self._act_maya_panel.triggered.connect(self._toggle_maya_dock_checked)
        view_menu.addAction(self._act_maya_panel)
        self._act_gaming_panel = QAction("Gaming panel", self, checkable=True)
        self._act_gaming_panel.setShortcut(QKeySequence("Ctrl+G"))
        self._act_gaming_panel.triggered.connect(self._toggle_gaming_dock_checked)
        view_menu.addAction(self._act_gaming_panel)

        ai_menu = menubar.addMenu("&AI")
        for action_id, label in [
            ("auto_cut", "AI Auto-Cut"),
            ("auto_edit", "AI Auto Edit…"),
            ("highlight_reel", "AI Highlight Reel…"),
            ("music_suggest", "AI Music Suggest…"),
            ("ai_thumbnail", "AI Thumbnail…"),
            ("seo_metadata", "AI SEO metadata…"),
            ("chapter_timestamps", "AI chapter timestamps…"),
            ("content_split", "Long video → Shorts…"),
            ("subtitles", "Generate Subtitles"),
            ("broll", "B-Roll Suggester"),
        ]:
            a = QAction(label, self)
            a.triggered.connect(lambda _=False, aid=action_id, lbl=label: self._on_ai_action(aid, lbl))
            ai_menu.addAction(a)

        help_menu = menubar.addMenu("&Help")
        act_tutorial = QAction("Interactive tutorial…", self)
        act_tutorial.triggered.connect(self._on_interactive_tutorial_menu)
        help_menu.addAction(act_tutorial)
        act_updates = QAction("Check for Updates…", self)
        act_updates.triggered.connect(self._on_check_for_updates)
        help_menu.addAction(act_updates)
        help_menu.addSeparator()
        about = QAction("About Ghost Editor", self)
        about.triggered.connect(self._show_about)
        help_menu.addAction(about)

    def _build_status_bar(self) -> None:
        status: QStatusBar = self.statusBar()

        self._progress = QProgressBar(self)
        self._progress.setRange(0, 100)
        self._progress.setFixedWidth(220)
        self._progress.setTextVisible(True)
        self._progress.setFormat("Export %p%")
        self._progress.hide()
        status.addPermanentWidget(self._progress)

        self._ffmpeg_label = QLabel("Checking FFmpeg...")
        self._ffmpeg_label.setStyleSheet("color: #8A8A96; padding: 0 8px;")
        status.addPermanentWidget(self._ffmpeg_label)

        status.showMessage("Ghost Editor ready", 3000)
        self._refresh_ffmpeg_status()

    def _on_preferences(self) -> None:
        dlg = PreferencesDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._ai_sidebar.refresh_gemini_status()

    def _on_beat_sync_dialog(self) -> None:
        BeatSyncDialog(self, self._project).exec()

    def _pick_export_save_path(
        self,
        caption: str,
        suggested: Path,
        filter_str: str,
    ) -> Path | None:
        if app_prefs.export_skip_file_dialog():
            out_dir = app_prefs.default_export_directory_path()
            if out_dir is not None:
                return app_prefs.unique_export_path(out_dir, suggested.name)
        start = app_prefs.export_dialog_start_path(suggested)
        out, _ = QFileDialog.getSaveFileName(self, caption, start, filter_str)
        return Path(out) if out else None

    def _pick_export_folder(self, caption: str) -> Path | None:
        if app_prefs.export_skip_file_dialog():
            out_dir = app_prefs.default_export_directory_path()
            if out_dir is not None:
                return out_dir
        start = app_prefs.export_folder_dialog_start()
        folder = QFileDialog.getExistingDirectory(
            self, caption, start if start else str(Path.home())
        )
        return Path(folder) if folder else None

    def _install_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, self._cmd_history.redo)
        sc_space = QShortcut(QKeySequence(Qt.Key_Space), self)
        sc_space.activated.connect(self._toggle_play_pause)

        sc_home = QShortcut(QKeySequence("Home"), self)
        sc_home.activated.connect(lambda: self._seek_all(0))

        sc_end = QShortcut(QKeySequence("End"), self)
        sc_end.activated.connect(lambda: self._seek_all(self._project.duration_ms))

    def showEvent(self, event: QShowEvent) -> None:
        if not self._geometry_restored:
            self._geometry_restored = True
            if app_prefs.save_window_geometry_enabled():
                geo = app_prefs.window_geometry()
                if geo is not None and not geo.isEmpty():
                    self.restoreGeometry(geo)
        super().showEvent(event)
        if self._engine_bound:
            return
        self._engine_bound = True

        engine = VlcPreviewEngine(self)
        self._preview_engine = engine
        self._preview_panel.bind_engine(engine)

        if engine.is_available:
            engine.position_changed.connect(self._on_preview_position_changed)
            engine.error_occurred.connect(self._on_preview_error)
            log.info("Preview engine ready")
        else:
            msg = engine.init_error or "libvlc unavailable"
            log.warning("Preview engine unavailable: {}", msg)
            self.statusBar().showMessage(
                "Preview disabled - install 64-bit VLC from videolan.org", 8000
            )
        QTimer.singleShot(0, self._run_post_show_tasks_once)

    def _run_post_show_tasks_once(self) -> None:
        if self._post_show_tasks_done:
            return
        self._post_show_tasks_done = True
        self._try_autosave_recovery()
        self._autosave_timer.start()
        QTimer.singleShot(200, self._maybe_offer_first_run_tutorial)

    def _try_autosave_recovery(self) -> None:
        raw = read_session_autosave()
        if not raw or not snapshot_data_has_recoverable_timeline(raw):
            if raw:
                clear_session_autosave()
            return
        choice = ask_recover_unsaved_session(self)
        if choice == "restore":
            if apply_snapshot_to_model(self._project, raw):
                self._cmd_history.clear()
                self._timeline_panel.sync_ripple_roll_from_project()
                self._sync_preview_after_session_restore()
                log.info("Session restored from autosave")
            else:
                log.warning("Autosave present but could not be loaded")
        clear_session_autosave()

    def _sync_preview_after_session_restore(self) -> None:
        if self._preview_engine is None or not self._preview_engine.is_available:
            return
        self._seek_all(self._project.position_ms, update_timeline=True)

    def _on_session_autosave_timer(self) -> None:
        write_session_autosave(self._project)

    def _maybe_offer_first_run_tutorial(self) -> None:
        if app_prefs.has_completed_tutorial() or self._tutorial_overlay is not None:
            return
        self._start_interactive_tutorial()

    def _on_interactive_tutorial_menu(self) -> None:
        self._start_interactive_tutorial()

    def _start_interactive_tutorial(self) -> None:
        if self._tutorial_overlay is not None:
            return
        from ui.onboarding.tutorial_overlay import TutorialOverlay
        from ui.onboarding.tutorial_steps import default_tutorial_steps

        ov = TutorialOverlay(self, default_tutorial_steps(), self.tutorial_target_rect)
        self._tutorial_overlay = ov
        ov.finish_clicked.connect(self._on_tutorial_finished)
        ov.skip_clicked.connect(self._on_tutorial_skipped)
        ov.show()
        self.statusBar().showMessage("Tip: use Next / Back, Esc, or Skip tour.", 5000)

    def _on_tutorial_finished(self) -> None:
        app_prefs.set_tutorial_completed(True)
        self._destroy_tutorial_overlay()

    def _on_tutorial_skipped(self) -> None:
        app_prefs.set_tutorial_completed(True)
        self._destroy_tutorial_overlay()

    def _destroy_tutorial_overlay(self) -> None:
        o = self._tutorial_overlay
        if o is None:
            return
        o.close_and_cleanup()  # type: ignore[union-attr]
        self._tutorial_overlay = None

    def tutorial_target_rect(self, index: int) -> QRect | None:
        """Highlight region in this window for onboarding step ``index`` (Phase 15.1)."""
        if index in (0, 7):
            return None
        if index == 1:
            self._asset_tabs.setCurrentIndex(0)
            return self._tutorial_widget_rect(self._asset_library)
        if index in (2, 3):
            return self._tutorial_widget_rect(self._timeline_panel)
        if index == 4:
            return self._tutorial_widget_rect(self._ai_sidebar)
        if index == 5:
            g = self.menuBar().geometry()
            return QRect(
                g.left(),
                g.top(),
                min(260, max(100, self.width() // 3)),
                g.height() + 2,
            )
        if index == 6:
            self._gaming_dock.show()
            self._act_gaming_panel.setChecked(True)
            return self._tutorial_widget_rect(self._gaming_dock)
        return None

    def _tutorial_widget_rect(self, w: QWidget) -> QRect | None:
        if not w.isVisible():
            w.show()
        a = w.mapTo(self, w.rect().topLeft())
        b = w.mapTo(self, w.rect().bottomRight())
        return QRect(a, b).normalized()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        mime = event.mimeData()
        if not mime.hasUrls():
            event.ignore()
            return

        accepted = 0
        skipped: list[str] = []
        for url in mime.urls():
            path_str = url.toLocalFile()
            if not path_str:
                continue
            path = Path(path_str)
            if not path.exists():
                skipped.append(f"{path.name} (missing)")
                continue
            if path.is_dir():
                skipped.append(f"{path.name} (folder)")
                continue
            if not is_supported(path):
                skipped.append(f"{path.name} (unsupported)")
                continue
            log.info("Window drop: {}", path.name)
            self._import_media(path, at_ms=None, track_id=None, start_preview=(accepted == 0))
            accepted += 1

        if skipped:
            log.warning("Window drop skipped: {}", ", ".join(skipped))
            self.statusBar().showMessage(f"Skipped: {', '.join(skipped)}", 5000)

        if accepted:
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def closeEvent(self, event: QCloseEvent) -> None:
        log.info("Closing Ghost Editor")
        self._autosave_timer.stop()
        clear_session_autosave()
        if app_prefs.save_window_geometry_enabled():
            app_prefs.set_window_geometry(self.saveGeometry())
        self._export_runner.cancel_all()
        if self._maya_or_whisper_worker is not None and self._maya_or_whisper_worker.isRunning():
            self._maya_or_whisper_worker.request_cancel()
            self._maya_or_whisper_worker.wait(4000)
        if self._gaming_download_worker is not None and self._gaming_download_worker.isRunning():
            self._gaming_download_worker.request_cancel()
            self._gaming_download_worker.wait(8000)
        if self._active_ai_worker is not None and self._active_ai_worker.isRunning():
            self._active_ai_worker.request_cancel()
            self._active_ai_worker.wait(3000)
        if self._preview_engine is not None:
            self._preview_engine.shutdown()
        QApplication.instance().processEvents()
        super().closeEvent(event)

    def _refresh_ffmpeg_status(self) -> None:
        result = probe_version()
        if result.available:
            self._ffmpeg_label.setText(result.label)
            self._ffmpeg_label.setStyleSheet("color: #5EE6D0; padding: 0 8px;")
            self._ffmpeg_label.setToolTip(str(result.path))
        else:
            self._ffmpeg_label.setText(result.label)
            self._ffmpeg_label.setStyleSheet("color: #FF5E7A; padding: 0 8px;")
            self._ffmpeg_label.setToolTip(result.error or str(result.path))

    def _on_asset_double_clicked(self, path_str: str) -> None:
        self._import_media(Path(path_str), at_ms=None, track_id=None, start_preview=True)

    def _on_stock_download_ready(self, path_str: str) -> None:
        self._import_media(
            Path(path_str), at_ms=None, track_id=None, start_preview=False
        )
        self.statusBar().showMessage(f"Imported stock file: {Path(path_str).name}", 4000)

    def _on_intro_dialog(self) -> None:
        dlg = IntroDialog(self, project=self._project)
        dlg.exec()

    def _on_end_screen_dialog(self) -> None:
        dlg = EndScreenDialog(self, project=self._project)
        dlg.exec()

    def _on_import_dialog(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Import Media",
            str(Path.home()),
            "Media (*.mp4 *.mov *.mkv *.avi *.webm *.m4v *.mp3 *.wav *.flac *.m4a *.aac *.ogg *.png *.jpg *.jpeg);;All files (*.*)",
        )
        for p in paths:
            self._import_media(Path(p), at_ms=None, track_id=None, start_preview=False)

    def _on_import_requested(self, path_str: str, at_ms: int, track_id: str) -> None:
        track = track_id or None
        self._import_media(Path(path_str), at_ms=at_ms, track_id=track, start_preview=False)

    def _on_timeline_track_quick_add(self, kind: str) -> None:
        """+ Add menu / compact buttons: import to a fixed track or add text at playhead."""
        if self._project is None:
            return
        if kind == "text":
            at = int(self._project.position_ms)
            tc = self._project.add_text_clip(
                text="Title",
                timeline_start_ms=at,
                duration_ms=4000,
                animation=TextAnimation(
                    kind="fade_in", fade_in_ms=500, fade_out_ms=500
                ),
            )
            self._cmd_history.push(AddTextClipCommand(copy.deepcopy(tc)))
            self.statusBar().showMessage(
                "Text clip added at playhead — edit in the Text tab", 5000
            )
            return
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Import to timeline",
            str(Path.home()),
            "Media (*.mp4 *.mov *.mkv *.avi *.webm *.m4v *.mp3 *.wav *.flac *.m4a *.aac *.ogg "
            "*.png *.jpg *.jpeg *.gif *.webp);;All files (*.*)",
        )
        if not path_str:
            return
        self._import_media(
            Path(path_str),
            at_ms=int(self._project.position_ms),
            track_id=kind,
            start_preview=True,
        )

    def _import_media(
        self,
        path: Path,
        at_ms: int | None,
        track_id: str | None,
        start_preview: bool,
    ) -> None:
        if not path.exists() or not is_supported(path):
            self.statusBar().showMessage(f"Unsupported file: {path.name}", 4000)
            return
        try:
            info = probe_media(path)
        except Exception as exc:
            log.error("Probe failed for {}: {}", path, exc)
            self.statusBar().showMessage(f"Could not probe {path.name}: {exc}", 5000)
            return

        duration = info.duration_ms or 5000
        chosen_track = track_id or guess_track_for(path)
        clip = self._project.add_clip(
            source_path=path,
            track_id=chosen_track,
            source_duration_ms=duration,
            at_ms=at_ms,
            source_fps=float(info.fps) if info.fps and info.fps > 0 else None,
        )
        self._cmd_history.push(AddClipCommand(copy.deepcopy(clip)))

        if start_preview and self._preview_engine is not None and self._preview_engine.is_available:
            self._preview_panel.load_source(path, duration, autoplay=False)
            self._seek_all(clip.timeline_start_ms)

        self.statusBar().showMessage(
            f"Imported {path.name} ({duration/1000:.2f}s) on {chosen_track}", 3500
        )

    def _on_clip_added_waveform(self, clip: Clip) -> None:
        if clip.track_id == TRACK_TEXT:
            return
        self._waveform_queue.append(clip.id)
        self._pump_waveform_queue()

    def _pump_waveform_queue(self) -> None:
        if self._waveform_worker is not None and self._waveform_worker.isRunning():
            return
        while self._waveform_queue:
            cid = self._waveform_queue.pop(0)
            c = self._project.get_clip(cid)
            if c is None or c.waveform_data is not None:
                continue
            w = WaveformWorker(
                c.id,
                c.source_path,
                c.source_in_ms,
                c.source_out_ms,
                parent=self,
            )
            w.finished_ok.connect(self._on_waveform_finished)
            w.failed.connect(self._on_waveform_failed)
            self._waveform_worker = w
            w.start()
            return

    def _on_waveform_finished(self, result: object) -> None:
        self._waveform_worker = None
        if isinstance(result, tuple) and len(result) == 2:
            cid, peaks = result[0], result[1]
            if isinstance(peaks, list) and peaks:
                self._project.set_clip_waveform_data(cid, peaks)
        self._pump_waveform_queue()

    def _on_waveform_failed(self, _msg: str) -> None:
        self._waveform_worker = None
        self._pump_waveform_queue()

    def _on_timeline_seek(self, ms: int) -> None:
        self._seek_all(ms, update_timeline=False)

    def _on_preview_seek(self, ms: int) -> None:
        self._project.set_position(ms)

    def _on_preview_position_changed(self, ms: int) -> None:
        timeline_ms = self._preview_to_timeline_ms(ms)
        self._project.set_position(timeline_ms)

    def _on_preview_error(self, msg: str) -> None:
        self.statusBar().showMessage(f"Preview error: {msg}", 5000)

    def _apply_preview_mix(self) -> None:
        """Map mixer gain / mute / solo to the VLC output level (EQ etc. still export-only)."""
        if self._preview_engine is None or not self._preview_engine.is_available:
            return
        pos = int(self._project.position_ms)
        clip = self._clip_at_timeline_position(pos)
        if clip is None:
            return
        v = self._project.get_track_settings(TRACK_VIDEO)
        a = self._project.get_track_settings(TRACK_AUDIO)
        o = self._project.get_track_settings(TRACK_OVERLAY)
        solo = any_solo_active(v, a, o)
        ts = self._project.get_track_settings(clip.track_id)
        if effective_muted(ts, solo):
            self._preview_engine.set_playback_volume_percent(0)
            return
        vol = max(0.0, min(2.0, float(ts.volume)))
        self._preview_engine.set_playback_volume_percent(int(round(vol * 100)))

    def _seek_all(self, timeline_ms: int, update_timeline: bool = True) -> None:
        timeline_ms = max(0, int(timeline_ms))
        if update_timeline:
            self._project.set_position(timeline_ms)
        else:
            self._project.set_position(timeline_ms)

        clip = self._clip_at_timeline_position(timeline_ms)
        if clip is not None and self._preview_engine is not None and self._preview_engine.is_available:
            src_ms = clip.source_ms_at_timeline(timeline_ms)
            current_source = getattr(self._preview_engine, "_current_source", None)
            if current_source != clip.source_path:
                self._preview_panel.load_source(clip.source_path, clip.source_duration_ms, autoplay=False)
            self._preview_engine.seek(src_ms)
        self._apply_preview_mix()

    def _clip_at_timeline_position(self, timeline_ms: int):
        for clip in self._project.iter_clips():
            if clip.contains_timeline_ms(timeline_ms):
                return clip
        return None

    def _preview_to_timeline_ms(self, preview_ms: int) -> int:
        """Map the VLC playback position back to the project timeline."""
        current_src = getattr(self._preview_engine, "_current_source", None)
        if current_src is None:
            return self._project.position_ms
        for clip in self._project.iter_clips():
            if clip.source_path != current_src:
                continue
            if clip.source_in_ms <= preview_ms <= clip.source_out_ms:
                spd = clip.speed
                if abs(spd) < 1e-9:
                    spd = 1.0
                if spd > 0:
                    off = preview_ms - clip.source_in_ms
                    t_rel = int(off / spd)
                else:
                    off = clip.source_out_ms - preview_ms
                    t_rel = int(off / abs(spd))
                return clip.timeline_start_ms + t_rel
        return self._project.position_ms

    def _toggle_play_pause(self) -> None:
        if self._preview_engine is None or not self._preview_engine.is_available:
            return
        self._preview_engine.toggle_play_pause()

    def _split_at_playhead_action(self) -> None:
        pos = self._project.position_ms
        clip = self._clip_at_timeline_position(pos)
        if clip is None:
            self.statusBar().showMessage("No clip under the playhead to split", 2500)
            return
        self._split_clip_recorded(clip.id, pos)

    def _on_split_requested(self, clip_id: str, at_ms: int) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        if not clip.contains_timeline_ms(at_ms):
            self.statusBar().showMessage("Move the playhead inside the clip to split", 2500)
            return
        self._split_clip_recorded(clip_id, at_ms)

    def _split_clip_recorded(self, clip_id: str, at_ms: int) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        left_snap = copy.deepcopy(clip)
        right = self._project.split_clip_at(clip_id, at_ms)
        if right is None:
            return
        self._cmd_history.push(
            SplitClipCommand(clip_id, right.id, left_snap, at_ms)
        )

    def _delete_selected_action(self) -> None:
        cmds: list[RemoveClipCommand | RemoveTextClipCommand] = []
        for clip in list(self._project.iter_clips()):
            item = self._timeline_panel._clip_items.get(clip.id)
            if item is not None and item.isSelected():
                cmds.append(RemoveClipCommand(copy.deepcopy(clip)))
        for tid, item in list(self._timeline_panel._text_items.items()):
            if item.isSelected():
                tc = self._project.get_text_clip(tid)
                if tc is not None:
                    cmds.append(RemoveTextClipCommand(copy.deepcopy(tc)))
        if not cmds:
            return
        macro = MacroCommand(tuple(cmds))
        for c in cmds:
            c.redo(self._project)
        self._cmd_history.push(macro)

    def _on_delete_requested(self, clip_id: str) -> None:
        tc = self._project.get_text_clip(clip_id)
        if tc is not None:
            self._cmd_history.push(RemoveTextClipCommand(copy.deepcopy(tc)))
            self._project.remove_text_clip(clip_id)
        else:
            clip = self._project.get_clip(clip_id)
            if clip is not None:
                self._cmd_history.push(RemoveClipCommand(copy.deepcopy(clip)))
                self._project.remove_clip(clip_id)

    def _on_trim_export_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        suggested = clip.source_path.with_name(
            f"{clip.source_path.stem}_trim{clip.source_path.suffix}"
        )
        out_path = self._pick_export_save_path(
            "Export Trimmed Clip",
            suggested,
            "Media (*.mp4 *.mov *.mkv *.m4a *.mp3);;All files (*.*)",
        )
        if out_path is None:
            return
        request = TrimExportRequest(
            source_path=clip.source_path,
            source_in_ms=clip.source_in_ms,
            source_out_ms=clip.source_out_ms,
            output_path=out_path,
        )
        self._start_trim_export(request)

    def _start_trim_export(self, request: TrimExportRequest) -> None:
        if self._export_runner.busy():
            self.statusBar().showMessage("An export is already running", 3000)
            return

        def factory() -> TrimExportWorker:
            return TrimExportWorker(request, parent=self)

        self._export_runner.enqueue(request.output_path.name, factory)
        self._export_runner.start()

    def _on_export_task_started(self, label: str, idx: int, total: int) -> None:
        self._progress.setFormat(f"Export {idx}/{total} %p%")
        self._progress.setValue(0)
        self._progress.show()
        self.statusBar().showMessage(f"Export {idx}/{total}: {label}", 4000)

    def _on_export_task_succeeded(self, label: str, result: object) -> None:
        self.statusBar().showMessage(f"Saved: {label}", 5000)
        log.info("Export OK: {} -> {}", label, result)

    def _on_export_task_failed(self, label: str, msg: str) -> None:
        log.error("Export failed {}: {}", label, msg)
        QMessageBox.critical(self, "Export failed", f"{label}\n\n{msg}")

    def _on_export_queue_finished(self) -> None:
        self._progress.hide()
        self._progress.setValue(0)
        self._progress.setFormat("Export %p%")
        self.statusBar().showMessage("Exports finished", 4000)

    # ---------- Maya + Whisper ----------------------------------------------

    def _maya_side_busy(self) -> bool:
        w = self._maya_or_whisper_worker
        return w is not None and w.isRunning()

    def _toggle_maya_dock_checked(self, checked: bool) -> None:
        self._maya_dock.setVisible(checked)
        if checked:
            self._raise_maya_dock()

    def _toggle_gaming_dock_checked(self, checked: bool) -> None:
        self._gaming_dock.setVisible(checked)
        if checked:
            self._gaming_dock.raise_()
            self.resizeDocks([self._gaming_dock], [360], Qt.Horizontal)

    def _raise_maya_dock(self) -> None:
        self._maya_dock.raise_()
        self.resizeDocks([self._maya_dock], [360], Qt.Horizontal)

    def _on_maya_chat_toggle(self) -> None:
        show = not self._maya_dock.isVisible()
        self._maya_dock.setVisible(show)
        if show:
            self._raise_maya_dock()
            st = gemini_status()
            if not st.configured:
                self.statusBar().showMessage(
                    "Maya chat needs GEMINI_API_KEY in .env (copy .env.example). "
                    f"{st.reason}",
                    10000,
                )
            else:
                self.statusBar().showMessage(
                    "Maya panel opened (right side). Transcribe, then chat below.",
                    5000,
                )
        self._act_maya_panel.setChecked(show)

    def _on_whisper_download(self) -> None:
        if self._active_ai_action is not None:
            self.statusBar().showMessage("Finish the current AI task first", 3000)
            return
        if self._maya_side_busy():
            self.statusBar().showMessage(
                "Wait for the current Whisper / Maya task to finish", 3000
            )
            return
        if self._export_runner.busy():
            self.statusBar().showMessage("Finish exports first", 3000)
            return
        worker = WhisperDownloadWorker(parent=self)
        self._maya_or_whisper_worker = worker
        self._progress.setFormat("Whisper %p%")
        self._progress.setValue(0)
        self._progress.show()
        worker.progress.connect(self._progress.setValue)
        worker.finished_ok.connect(self._on_whisper_download_ok_simple)
        worker.failed.connect(self._on_maya_side_failed)
        worker.finished.connect(self._on_maya_side_worker_finished)
        self.statusBar().showMessage("Downloading / caching Whisper model…", 5000)
        worker.start()

    def _on_whisper_download_ok_simple(self, _size: str) -> None:
        self.statusBar().showMessage(
            "Whisper model cached — you can transcribe in the Maya panel.", 6000
        )

    def _on_maya_whisper_transcribe(self, payload: MayaTranscribePayload) -> None:
        if self._active_ai_action is not None:
            self.statusBar().showMessage("Finish the current AI task first", 3000)
            return
        if self._maya_side_busy():
            self.statusBar().showMessage("Another task is running", 3000)
            return
        if self._export_runner.busy():
            self.statusBar().showMessage("Finish exports first", 3000)
            return
        req = WhisperTranscribeRequest(
            source_path=payload.source_path,
            source_in_ms=payload.source_in_ms,
            source_out_ms=payload.source_out_ms,
            model_size=payload.model_size,
            language=payload.language,
        )
        worker = WhisperTranscribeWorker(req, parent=self)
        self._maya_or_whisper_worker = worker
        self._progress.setFormat("Whisper %p%")
        self._progress.setValue(0)
        self._progress.show()
        worker.progress.connect(self._progress.setValue)
        worker.finished_ok.connect(self._on_whisper_transcribe_ok)
        worker.failed.connect(self._on_maya_side_failed)
        worker.finished.connect(self._on_maya_side_worker_finished)
        self.statusBar().showMessage("Transcribing with Whisper…", 5000)
        worker.start()

    def _on_whisper_transcribe_ok(self, text: str) -> None:
        self._maya_dock.set_transcript_text(text)
        self.statusBar().showMessage(
            "Transcript ready — ask Maya in the chat below.", 6000
        )

    def _on_maya_send_message(self, user_msg: str) -> None:
        if not self._require_gemini():
            return
        if self._active_ai_action is not None:
            self.statusBar().showMessage("Finish the current AI task first", 3000)
            return
        if self._maya_side_busy():
            self.statusBar().showMessage("Wait for the current task to finish", 3000)
            return
        if self._export_runner.busy():
            self.statusBar().showMessage("Finish exports first", 3000)
            return
        if not self._maya_dock.transcript().strip():
            QMessageBox.information(
                self,
                "Maya",
                "Add a transcript first — run Whisper or paste text in the transcript box.",
            )
            return
        self._maya_dock.append_user_line(user_msg)
        self._maya_last_user = user_msg
        req = MayaChatRequest(
            transcript=self._maya_dock.transcript(),
            history=self._maya_dock.maya_history(),
            user_message=user_msg,
        )
        worker = MayaChatWorker(req, parent=self)
        self._maya_or_whisper_worker = worker
        self._progress.setFormat("Maya %p%")
        self._progress.setValue(0)
        self._progress.show()
        worker.progress.connect(self._progress.setValue)
        worker.finished_ok.connect(self._on_maya_reply_ok)
        worker.failed.connect(self._on_maya_side_failed)
        worker.finished.connect(self._on_maya_side_worker_finished)
        self.statusBar().showMessage("Maya is thinking…", 4000)
        worker.start()

    def _on_maya_reply_ok(self, reply: str) -> None:
        self._maya_dock.append_maya_line(reply)
        u = self._maya_last_user or ""
        self._maya_dock.push_maya_turn(u, reply)
        self._maya_last_user = None
        self.statusBar().showMessage("Maya replied.", 4000)

    def _on_maya_side_failed(self, msg: str) -> None:
        log.error("Maya/Whisper: {}", msg)
        QMessageBox.critical(self, "Maya / Whisper", msg)

    def _on_maya_side_worker_finished(self) -> None:
        self._maya_or_whisper_worker = None
        self._progress.hide()
        self._progress.setValue(0)
        self._progress.setFormat("Export %p%")

    def _on_gaming_download_requested(self, url: str, output_dir: str) -> None:
        if self._gaming_download_worker is not None and self._gaming_download_worker.isRunning():
            self.statusBar().showMessage("A download is already in progress.", 3000)
            return
        if self._export_runner.busy():
            self.statusBar().showMessage("Finish exports first", 3000)
            return
        out = Path(output_dir)
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(self, "Gaming", f"Could not use folder:\n{exc}")
            return
        w = VideoDownloadWorker(url, out, parent=self)
        self._gaming_download_worker = w
        self._gaming_dock.set_download_busy(True)
        w.progress.connect(self._gaming_dock.set_download_progress)
        w.finished_ok.connect(self._on_gaming_download_ok)
        w.failed.connect(self._on_gaming_download_failed)
        w.finished.connect(self._on_gaming_worker_finished)
        self.statusBar().showMessage("Downloading…", 5000)
        w.start()

    def _on_gaming_download_ok(self, path_str: str) -> None:
        p = Path(path_str)
        self._gaming_dock.set_hint(f"Saved: {p.name}")
        if p.exists() and is_supported(p):
            self._import_media(
                p, at_ms=None, track_id=None, start_preview=False
            )
        else:
            self.statusBar().showMessage(f"Downloaded: {p.name}", 5000)

    def _on_gaming_download_failed(self, msg: str) -> None:
        log.error("Gaming download: {}", msg)
        QMessageBox.critical(self, "Download failed", msg)

    def _on_gaming_worker_finished(self) -> None:
        self._gaming_download_worker = None
        self._gaming_dock.set_download_busy(False)

    def _on_export_settings_dialog(self) -> None:
        dlg = ExportSettingsDialog(self, project=self._project)
        dlg.exec()

    def _on_export_with_settings(self) -> None:
        clip = self._pick_ai_clip()
        if clip is None:
            QMessageBox.information(
                self,
                "No clip",
                "Add a clip and place the playhead on it (or add at least one clip).",
            )
            return
        preset = load_stored_preset()
        ext = preset.suggested_extension()
        suggested = clip.source_path.with_name(f"{clip.source_path.stem}_export{ext}")
        filt = f"Video (*{ext});;All files (*.*)"
        out_path = self._pick_export_save_path("Export Clip", suggested, filt)
        if out_path is None:
            return
        if out_path.suffix.lower() != ext.lower():
            out_path = out_path.with_suffix(ext)

        pip = pip_bundle_for_main_video_clip(self._project, clip)
        text_row = tuple(text_clips_for_video_export(self._project, clip))
        preset_use = preset
        if (pip is not None or text_row) and preset_use.stream_copy:
            preset_use = replace(preset_use, stream_copy=False)

        req = TrimExportRequest(
            source_path=clip.source_path,
            source_in_ms=clip.source_in_ms,
            source_out_ms=clip.source_out_ms,
            output_path=out_path,
        )
        if self._export_runner.busy():
            self.statusBar().showMessage("An export is already running", 3000)
            return

        def factory() -> TrimExportWorker | EncodeExportWorker:
            if preset_use.stream_copy:
                return TrimExportWorker(req, parent=self)
            return EncodeExportWorker(
                EncodeExportRequest(
                    trim=req,
                    preset=preset_use,
                    audio_filter=self._encode_audio_filter_for_video_track(),
                    clip=clip,
                    pip=pip,
                    text_clips=text_row,
                ),
                parent=self,
            )

        self._export_runner.enqueue(out_path.name, factory)
        self._export_runner.start()

    def _on_export_timeline_batch(self) -> None:
        clips = sorted(
            [c for c in self._project.iter_clips() if c.track_id == TRACK_VIDEO],
            key=lambda c: c.timeline_start_ms,
        )
        if not clips:
            QMessageBox.information(
                self,
                "Timeline",
                "No video clips on the timeline to export.",
            )
            return
        out_dir = self._pick_export_folder("Export All Clips To Folder")
        if out_dir is None:
            return
        preset = load_stored_preset()
        if self._export_runner.busy():
            self.statusBar().showMessage("An export is already running", 3000)
            return

        ext = preset.suggested_extension()
        for i, clip in enumerate(clips):
            stem = Path(clip.source_path).stem
            out_path = out_dir / f"{i + 1:03d}_{stem}{ext}"
            req = TrimExportRequest(
                source_path=clip.source_path,
                source_in_ms=clip.source_in_ms,
                source_out_ms=clip.source_out_ms,
                output_path=out_path,
            )
            pip_b = pip_bundle_for_main_video_clip(self._project, clip)
            titles = tuple(text_clips_for_video_export(self._project, clip))
            p_use = preset
            if (pip_b is not None or titles) and p_use.stream_copy:
                p_use = replace(p_use, stream_copy=False)

            def make_factory(
                r: TrimExportRequest,
                p=p_use,
                model_clip=clip,
                pip=pip_b,
                text_clips=titles,
            ) -> Callable[[], TrimExportWorker | EncodeExportWorker]:
                def factory() -> TrimExportWorker | EncodeExportWorker:
                    if p.stream_copy:
                        return TrimExportWorker(r, parent=self)
                    return EncodeExportWorker(
                        EncodeExportRequest(
                            trim=r,
                            preset=p,
                            audio_filter=self._encode_audio_filter_for_video_track(),
                            clip=model_clip,
                            pip=pip,
                            text_clips=text_clips,
                        ),
                        parent=self,
                    )

                return factory

            self._export_runner.enqueue(out_path.name, make_factory(req))

        self._export_runner.start()

    def _on_transition_set(self, clip_id: str, before: object, after: object) -> None:
        from engine.transitions import Transition

        if isinstance(after, Transition):
            self._project.set_clip_transition(clip_id, after)
            self._cmd_history.push(
                SetTransitionCommand(
                    clip_id,
                    copy.deepcopy(before),
                    copy.deepcopy(after),
                )
            )

    def _on_transition_dialog_requested(self, clip_id: str) -> None:
        from engine.transitions import Transition

        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        before_tr = copy.deepcopy(clip.transition_out)
        dlg = TransitionsDialog(self, clip_name=clip.name, initial=clip.transition_out)

        def on_chosen(t: object) -> None:
            if isinstance(t, Transition):
                self._project.set_clip_transition(clip_id, t)
                self._cmd_history.push(
                    SetTransitionCommand(
                        clip_id,
                        copy.deepcopy(before_tr),
                        copy.deepcopy(t),
                    )
                )

        dlg.transition_chosen.connect(on_chosen)
        dlg.exec()

    def _on_effects_dialog_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        if clip.track_id != TRACK_VIDEO:
            QMessageBox.information(
                self,
                "Effects",
                "Video effects apply to clips on the VIDEO track.",
            )
            return
        before_eff = copy.deepcopy(clip.effects)
        dlg = EffectsDialog(self, clip_name=clip.name, initial=clip.effects)
        if dlg.exec() != 1:
            return
        after_eff = dlg.selected_effect_ids()
        self._project.set_clip_effects(clip_id, after_eff)
        self._cmd_history.push(
            SetEffectsCommand(clip_id, before_eff, list(after_eff))
        )

    def _on_chromakey_dialog_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        if clip.track_id != TRACK_VIDEO:
            QMessageBox.information(
                self,
                "Chroma key",
                "Chroma key applies to clips on the VIDEO track.",
            )
            return
        before_ck = copy.deepcopy(clip.chroma_key_settings)
        dlg = ChromaKeyDialog(self, clip=clip)
        if dlg.exec() != 1:
            return
        new_ck = dlg.settings()
        self._project.set_clip_chroma_key_settings(clip_id, new_ck)
        self._cmd_history.push(
            SetChromaKeyCommand(clip_id, before_ck, copy.deepcopy(new_ck))
        )

    def _on_pip_dialog_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        before_pip = copy.deepcopy(clip.pip_settings)
        dlg = PipDialog(self, clip_name=clip.name, initial=clip.pip_settings)
        if dlg.exec() != 1:
            return
        new_pip = dlg.settings()
        self._project.set_clip_pip_settings(clip_id, new_pip)
        self._cmd_history.push(
            SetPipSettingsCommand(clip_id, before_pip, copy.deepcopy(new_pip))
        )

    def _on_sticker_dialog_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None or not path_looks_like_sticker(clip.source_path):
            return
        before_st = copy.deepcopy(clip.sticker_settings)
        dlg = StickerDialog(self, clip_name=clip.name, initial=clip.sticker_settings)
        if dlg.exec() != 1:
            return
        new_st = dlg.settings()
        self._project.set_clip_sticker_settings(clip_id, new_st)
        self._cmd_history.push(
            SetStickerSettingsCommand(clip_id, before_st, copy.deepcopy(new_st))
        )

    def _on_reframe_dialog_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        if clip.track_id != TRACK_VIDEO:
            QMessageBox.information(
                self,
                "Reframe",
                "Reframe applies to clips on the VIDEO track.",
            )
            return
        if self._export_runner.busy():
            self.statusBar().showMessage("Finish exports before reframing", 3500)
            return
        if self._speed_worker is not None and self._speed_worker.isRunning():
            self.statusBar().showMessage("Finish speed change before reframing", 3500)
            return
        if self._reframe_worker is not None and self._reframe_worker.isRunning():
            self.statusBar().showMessage("A reframe encode is already running", 3000)
            return
        if self._face_track_worker is not None and self._face_track_worker.isRunning():
            self.statusBar().showMessage("Finish face track before reframe", 3000)
            return
        if self._face_blur_worker is not None and self._face_blur_worker.isRunning():
            self.statusBar().showMessage("Finish face blur before reframe", 3000)
            return

        dlg = ReframeDialog(self)
        if dlg.exec() != 1:
            return
        opt = dlg.options()
        if opt.mode == "smart" and not self._require_gemini():
            return

        out = make_temp_reframe_output_path()
        req = ReframeRequest(
            source_path=clip.source_path,
            source_in_ms=clip.source_in_ms,
            source_out_ms=clip.source_out_ms,
            output_path=out,
            aspect_w=opt.aspect_w,
            aspect_h=opt.aspect_h,
            long_edge_px=opt.long_edge_px,
            mode=opt.mode,
        )
        worker = ReframeWorker(req, parent=self)
        self._reframe_worker = worker
        worker.progress.connect(self._progress.setValue)
        worker.log.connect(lambda m: self.statusBar().showMessage(m, 4000))
        worker.finished_ok.connect(
            lambda result, cid=clip_id: self._on_reframe_finished(cid, result)
        )
        worker.failed.connect(self._on_reframe_failed)
        worker.finished.connect(self._on_reframe_worker_finished)

        self._progress.setFormat("Reframe %p%")
        self._progress.setValue(0)
        self._progress.show()
        worker.start()

    def _on_reframe_finished(self, clip_id: str, result: object) -> None:
        if not isinstance(result, tuple) or len(result) != 2:
            return
        path, dur_ms = result[0], int(result[1])
        self._project.replace_clip_media(clip_id, path, dur_ms)
        self.statusBar().showMessage("Reframe applied (new media file)", 5000)

    def _on_reframe_failed(self, msg: str) -> None:
        log.error("Reframe failed: {}", msg)
        QMessageBox.critical(self, "Reframe failed", msg)

    def _on_reframe_worker_finished(self) -> None:
        self._reframe_worker = None
        self._progress.hide()
        self._progress.setValue(0)
        self._progress.setFormat("Export %p%")

    def _on_face_track_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        if clip.track_id != TRACK_VIDEO:
            QMessageBox.information(
                self,
                "Face track",
                "Face track applies to clips on the VIDEO track.",
            )
            return
        if not self._require_gemini():
            return
        if self._export_runner.busy():
            self.statusBar().showMessage("Finish exports before running face track", 3500)
            return
        if self._reframe_worker is not None and self._reframe_worker.isRunning():
            self.statusBar().showMessage("Finish reframe before face track", 3500)
            return
        if self._face_track_worker is not None and self._face_track_worker.isRunning():
            self.statusBar().showMessage("Face track is already running", 3000)
            return
        if self._face_blur_worker is not None and self._face_blur_worker.isRunning():
            self.statusBar().showMessage("Finish face blur before face track", 3000)
            return
        if self._speed_worker is not None and self._speed_worker.isRunning():
            self.statusBar().showMessage("Finish speed change before face track", 3500)
            return

        before: tuple[float | None, float | None] = (
            clip.face_focus_x,
            clip.face_focus_y,
        )
        req = FaceTrackRequest(
            source_path=clip.source_path,
            source_in_ms=clip.source_in_ms,
            source_out_ms=clip.source_out_ms,
        )
        worker = FaceTrackWorker(req, parent=self)
        self._face_track_worker = worker
        worker.progress.connect(self._progress.setValue)
        worker.log.connect(lambda m: self.statusBar().showMessage(m, 5000))
        worker.finished_ok.connect(
            lambda r, cid=clip_id, b=before: self._on_face_track_finished(cid, b, r)
        )
        worker.failed.connect(self._on_face_track_failed)
        worker.finished.connect(self._on_face_track_worker_done)

        self._progress.setFormat("Face track %p%")
        self._progress.setValue(0)
        self._progress.show()
        worker.start()

    def _on_face_track_finished(
        self, clip_id: str, before: tuple[float | None, float | None], result: object
    ) -> None:
        if not isinstance(result, FaceTrackResult):
            return
        self._project.set_clip_face_focus(clip_id, result.focus_x, result.focus_y)
        self._cmd_history.push(
            SetFaceFocusCommand(
                clip_id, before, (result.focus_x, result.focus_y)
            )
        )
        self.statusBar().showMessage(
            f"Face track: {result.frames_with_face}/{result.frames_sampled} samples; "
            "9:16 / vertical exports will bias crop to the subject. "
            "Use Export with Settings → 1080×1920 (or 720×1280).",
            8000,
        )

    def _on_face_track_failed(self, msg: str) -> None:
        log.error("Face track failed: {}", msg)
        QMessageBox.critical(self, "Face track", msg)

    def _on_face_track_worker_done(self) -> None:
        self._face_track_worker = None
        self._progress.hide()
        self._progress.setValue(0)
        self._progress.setFormat("Export %p%")

    def _on_face_blur_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        if clip.track_id != TRACK_VIDEO:
            QMessageBox.information(
                self,
                "Face blur",
                "Face blur applies to clips on the VIDEO track.",
            )
            return
        if not self._require_gemini():
            return
        if self._export_runner.busy():
            self.statusBar().showMessage("Finish exports before face blur", 3500)
            return
        if self._reframe_worker is not None and self._reframe_worker.isRunning():
            self.statusBar().showMessage("Finish reframe before face blur", 3500)
            return
        if self._face_track_worker is not None and self._face_track_worker.isRunning():
            self.statusBar().showMessage("Finish face track before face blur", 3000)
            return
        if self._face_blur_worker is not None and self._face_blur_worker.isRunning():
            self.statusBar().showMessage("Face blur is already running", 3000)
            return
        if self._speed_worker is not None and self._speed_worker.isRunning():
            self.statusBar().showMessage("Finish speed change before face blur", 3500)
            return
        if clip.source_out_ms - clip.source_in_ms < 500:
            QMessageBox.information(
                self,
                "Face blur",
                "Clip trim is too short to sample faces (need at least ~0.5s).",
            )
            return

        stem = f"{clip.source_path.stem}_face_blur"
        dlg = FaceBlurDialog(self, suggested_stem=stem)
        if dlg.exec() != 1:
            return
        out = dlg.output_path()
        if out is None:
            return
        req = FaceBlurRequest(
            source_path=clip.source_path,
            source_in_ms=clip.source_in_ms,
            source_out_ms=clip.source_out_ms,
            output_path=out,
            mode=dlg.mode_id(),
            blur_power=dlg.blur_power(),
        )
        w = FaceBlurWorker(req, parent=self)
        self._face_blur_worker = w
        w.progress.connect(self._progress.setValue)
        w.log.connect(lambda m: self.statusBar().showMessage(m, 5000))
        w.finished_ok.connect(self._on_face_blur_finished)
        w.failed.connect(self._on_face_blur_failed)
        w.finished.connect(self._on_face_blur_worker_done)
        self._progress.setFormat("Face blur %p%")
        self._progress.setValue(0)
        self._progress.show()
        w.start()

    def _on_face_blur_finished(self, result: object) -> None:
        if isinstance(result, FaceBlurResult):
            r = result.region
            self.statusBar().showMessage(
                f"Face blur saved: {result.output_path.name} "
                f"(region ≈ {r[0]:.2f},{r[1]:.2f} {r[2]:.2f}×{r[3]:.2f})",
                8000,
            )

    def _on_face_blur_failed(self, msg: str) -> None:
        log.error("Face blur failed: {}", msg)
        QMessageBox.critical(self, "Face blur", msg)

    def _on_face_blur_worker_done(self) -> None:
        self._face_blur_worker = None
        self._progress.hide()
        self._progress.setValue(0)
        self._progress.setFormat("Export %p%")

    def _on_speed_dialog_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        if clip.track_id == TRACK_SUBS:
            QMessageBox.information(
                self,
                "Speed",
                "Change Speed is only available for video and audio clips.",
            )
            return
        if self._export_runner.busy():
            self.statusBar().showMessage("Finish exports before changing speed", 3500)
            return
        if self._speed_worker is not None and self._speed_worker.isRunning():
            self.statusBar().showMessage("A speed encode is already running", 3000)
            return
        if self._reframe_worker is not None and self._reframe_worker.isRunning():
            self.statusBar().showMessage("Finish reframe before changing speed", 3500)
            return
        if self._face_track_worker is not None and self._face_track_worker.isRunning():
            self.statusBar().showMessage("Finish face track before changing speed", 3500)
            return
        if self._face_blur_worker is not None and self._face_blur_worker.isRunning():
            self.statusBar().showMessage("Finish face blur before changing speed", 3500)
            return

        dlg = SpeedDialog(self, initial_speed=clip.speed)
        if dlg.exec() != 1:  # QDialog.Accepted
            return
        speed = dlg.selected_speed()
        if abs(speed) < 1e-6:
            QMessageBox.warning(self, "Speed", "Speed must be non-zero.")
            return

        out = make_temp_speed_output_path()
        req = SpeedProcessRequest(
            source_path=clip.source_path,
            source_in_ms=clip.source_in_ms,
            source_out_ms=clip.source_out_ms,
            speed=speed,
            output_path=out,
        )
        worker = SpeedWorker(req, parent=self)
        self._speed_worker = worker
        worker.progress.connect(self._progress.setValue)
        worker.log.connect(lambda m: self.statusBar().showMessage(m, 4000))
        worker.finished_ok.connect(
            lambda result, cid=clip_id: self._on_speed_finished(cid, result)
        )
        worker.failed.connect(self._on_speed_failed)
        worker.finished.connect(self._on_speed_worker_finished)

        self._progress.setFormat("Speed %p%")
        self._progress.setValue(0)
        self._progress.show()
        worker.start()

    def _on_speed_finished(self, clip_id: str, result: object) -> None:
        if not isinstance(result, tuple) or len(result) != 2:
            return
        path, dur_ms = result[0], int(result[1])
        self._project.replace_clip_media(clip_id, path, dur_ms)
        self.statusBar().showMessage("Speed change applied (new media file)", 5000)

    def _on_speed_failed(self, msg: str) -> None:
        log.error("Speed worker failed: {}", msg)
        QMessageBox.critical(self, "Speed change failed", msg)

    def _on_speed_worker_finished(self) -> None:
        self._speed_worker = None
        self._progress.hide()
        self._progress.setValue(0)
        self._progress.setFormat("Export %p%")

    def _on_jl_dialog_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return
        before = int(clip.audio_offset_ms)
        dlg = JLCutDialog(self, initial_ms=before)
        if dlg.exec() != 1:
            return
        after = int(dlg.value_ms())
        if after == before:
            return
        self._project.set_clip_audio_offset_ms(clip_id, after)
        self._cmd_history.push(
            SetAudioOffsetCommand(clip_id, before, after)
        )
        self.statusBar().showMessage("J/L audio offset updated (applies on export).", 4000)

    def _on_export_timeline_merged(self) -> None:
        clips = sorted(
            [c for c in self._project.iter_clips() if c.track_id == TRACK_VIDEO],
            key=lambda c: c.timeline_start_ms,
        )
        if not clips:
            QMessageBox.information(
                self,
                "Timeline",
                "No video clips on the timeline to export.",
            )
            return
        if len(clips) > 1 and project_has_overlay_clips(self._project):
            QMessageBox.warning(
                self,
                "Overlay track",
                "Merged export with multiple video clips does not composite OVERLAY-track "
                "clips. Use one main video clip, or export clips individually.",
            )
        if len(clips) > 1 and project_has_text_clips(self._project):
            QMessageBox.warning(
                self,
                "Text / titles",
                "Merged export with multiple video clips does not burn in TEXT-track titles. "
                "Use one main video clip or export a single clip with settings.",
            )
        merged_suggested = Path.home() / "ghost_timeline_export.mp4"
        outp = self._pick_export_save_path(
            "Export merged timeline",
            merged_suggested,
            "MP4 / WebM (*.mp4 *.webm);;All files (*.*)",
        )
        if outp is None:
            return
        preset = load_stored_preset()
        if preset.stream_copy:
            preset = replace(preset, stream_copy=False)
        if self._export_runner.busy():
            self.statusBar().showMessage("An export is already running", 3000)
            return
        audio_clips = tuple(
            sorted(
                [c for c in self._project.iter_clips() if c.track_id == TRACK_AUDIO],
                key=lambda c: c.timeline_start_ms,
            )
        )
        timeline_duration_ms = self._project.duration_ms
        pip_single = (
            pip_bundle_for_main_video_clip(self._project, clips[0])
            if len(clips) == 1
            else None
        )
        text_single = (
            tuple(text_clips_for_video_export(self._project, clips[0]))
            if len(clips) == 1
            else ()
        )
        req = TimelineMergeExportRequest(
            clips=tuple(clips),
            preset=preset,
            output_path=outp,
            audio_clips=audio_clips,
            timeline_duration_ms=timeline_duration_ms,
            track_settings=self._project.track_settings_snapshot(),
            pip=pip_single,
            text_clips=text_single,
        )

        def factory() -> TimelineMergeExportWorker:
            return TimelineMergeExportWorker(req, parent=self)

        self._export_runner.enqueue(outp.name, factory)
        self._export_runner.start()

    def _on_batch_platform_export(self) -> None:
        clips = sorted(
            [c for c in self._project.iter_clips() if c.track_id == TRACK_VIDEO],
            key=lambda c: c.timeline_start_ms,
        )
        if not clips:
            QMessageBox.information(
                self,
                "Batch platform export",
                "No video clips on the timeline to export.",
            )
            return
        if len(clips) > 1 and project_has_overlay_clips(self._project):
            QMessageBox.warning(
                self,
                "Overlay track",
                "Merged export with multiple video clips does not composite OVERLAY-track "
                "clips. Use one main video clip, or export individually.",
            )
        if len(clips) > 1 and project_has_text_clips(self._project):
            QMessageBox.warning(
                self,
                "Text / titles",
                "Merged export with multiple video clips does not burn in TEXT-track titles. "
                "Use one main video clip or export a single clip with settings.",
            )
        if self._export_runner.busy():
            self.statusBar().showMessage("An export is already running", 3000)
            return
        dlg = BatchPlatformDialog(self)
        if dlg.exec() != 1:
            return
        base = dlg.output_dir()
        if base is None:
            return
        jobs = build_timeline_merge_batch_jobs(
            self._project, base, dlg.selected_ids()
        )
        if not jobs:
            QMessageBox.information(
                self, "Batch platform export", "No export jobs were built."
            )
            return

        def make_factory(
            req: TimelineMergeExportRequest,
        ) -> Callable[[], TimelineMergeExportWorker]:
            def factory() -> TimelineMergeExportWorker:
                return TimelineMergeExportWorker(req, parent=self)

            return factory

        for label, out_path, req in jobs:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            self._export_runner.enqueue(label, make_factory(req))
        self._export_runner.start()

    # ------------------------------------------------------------------
    # Phase 3 - AI dispatcher
    # ------------------------------------------------------------------

    def _on_ai_action(self, action_id: str, label: str) -> None:
        log.info("AI action requested: {} ({})", action_id, label)

        if self._export_runner.busy():
            self.statusBar().showMessage(
                "Finish exports before starting an AI task", 3500
            )
            return

        if self._maya_side_busy():
            self.statusBar().showMessage(
                "Finish Whisper / Maya tasks before other AI automations", 3500
            )
            return

        if self._active_ai_action is not None:
            self.statusBar().showMessage(
                f"AI is busy ({self._active_ai_action}) - please wait", 3500
            )
            return

        if action_id == "ai_thumbnail":
            vids = [c for c in self._project.iter_clips() if c.track_id == TRACK_VIDEO]
            if not vids:
                QMessageBox.information(
                    self,
                    "AI thumbnail",
                    "Add at least one video clip to the timeline.",
                )
                return
            dlg = ThumbnailDialog(self, project=self._project)
            if dlg.exec() != 1:
                return
            if not (dlg._out.text() or "").strip():
                QMessageBox.information(
                    self,
                    "AI thumbnail",
                    "Choose a save path for the JPEG (Browse…).",
                )
                return
            req = dlg.build_request()
            if req is None:
                return
            if req.use_gemini_layout and not self._require_gemini():
                return
            w = ThumbnailWorker(req, parent=self)
            w.finished_ok.connect(self._on_thumbnail_ready)
            self._start_ai_worker("ai_thumbnail", w)
            return

        if action_id == "seo_metadata":
            SeoDialog(self).exec()
            return

        if action_id == "chapter_timestamps":
            ChaptersDialog(self, project=self._project, history=self._cmd_history).exec()
            return

        if action_id == "content_split":
            clip = self._pick_ai_clip()
            if clip is None:
                QMessageBox.information(
                    self,
                    "No clip",
                    "Add a clip and place the playhead on a long (60s+) trim, "
                    "or pick the first clip to use its range.",
                )
                return
            if not self._require_gemini():
                return
            if clip.source_out_ms - clip.source_in_ms < 60_000:
                QMessageBox.information(
                    self,
                    "Clip too short",
                    "Extend the trim to at least 60 seconds, or use a longer source clip.",
                )
                return
            dlg = ContentSplitDialog(self)
            if dlg.exec() != 1:
                return
            out_dir = dlg.output_dir()
            if out_dir is None:
                QMessageBox.information(
                    self,
                    "Output",
                    "Choose an output folder for the Short files.",
                )
                return
            req = ContentSplitRequest(
                source_path=clip.source_path,
                source_in_ms=clip.source_in_ms,
                source_out_ms=clip.source_out_ms,
                output_dir=out_dir,
                transcriber=dlg.transcriber(),
                whisper_model=dlg.whisper_model(),
                max_shorts=dlg.max_shorts(),
            )
            w = ContentSplitWorker(req, parent=self)
            w.finished_ok.connect(self._on_content_split_ok)
            self._start_ai_worker("content_split", w)
            return

        clip = self._pick_ai_clip()
        if clip is None:
            QMessageBox.information(
                self,
                "No clip",
                "Add a clip to the timeline and place the playhead on it "
                "before running an AI automation.",
            )
            return

        if action_id == "auto_edit":
            dlg = AutoEditDialog(self)
            if dlg.exec() != 1:  # QDialog.Accepted
                return
            self._start_auto_edit(clip, dlg.style_choice())
            return
        if action_id == "highlight_reel":
            dlg = HighlightReelDialog(self)
            if dlg.exec() != 1:
                return
            if not self._require_gemini():
                return
            preset = load_stored_preset()
            if preset.stream_copy:
                preset = replace(preset, stream_copy=False)
            suggested = clip.source_path.with_name(f"{clip.source_path.stem}_highlights.mp4")
            outp = self._pick_export_save_path(
                "Save highlight reel",
                suggested,
                "MP4 (*.mp4);;All files (*.*)",
            )
            if outp is None:
                return
            req = HighlightReelRequest(
                source_path=clip.source_path,
                source_in_ms=clip.source_in_ms,
                source_out_ms=clip.source_out_ms,
                output_path=outp,
                target_duration_ms=dlg.target_duration_ms(),
                style=dlg.style_choice(),
                preset=preset,
            )
            w = HighlightReelWorker(req, parent=self)
            w.finished_ok.connect(self._on_highlight_reel_ok)
            self._start_ai_worker("highlight_reel", w)
            return
        if action_id == "auto_cut":
            self._start_smart_cut(clip)
        elif action_id == "smart_cut_v2":
            self._start_smart_cut_v2(clip)
        elif action_id == "subtitles":
            self._start_subtitles(clip)
        elif action_id == "broll":
            self._start_broll(clip)
        elif action_id == "music_suggest":
            if not self._require_gemini():
                return
            self._start_music_suggest(clip)
        else:
            self.statusBar().showMessage(f"{label} - unknown action", 3000)

    def _pick_ai_clip(self) -> Clip | None:
        """Pick the clip under the playhead, or the first clip if none."""
        clip = self._clip_at_timeline_position(self._project.position_ms)
        if clip is not None:
            return clip
        clips = list(self._project.iter_clips())
        return clips[0] if clips else None

    def _require_gemini(self) -> bool:
        st = gemini_status()
        if not st.configured:
            QMessageBox.warning(
                self,
                "Gemini not configured",
                "Add your Gemini API key to .env as:\n\n"
                "GEMINI_API_KEY=your-key-here\n\n"
                "Then restart Ghost Editor.",
            )
            return False
        return True

    def _start_auto_edit(self, clip: Clip, style: str) -> None:
        if not self._require_gemini():
            return
        req = AutoEditRequest(
            clip_id=clip.id,
            source_path=clip.source_path,
            source_in_ms=clip.source_in_ms,
            source_out_ms=clip.source_out_ms,
            timeline_start_ms=clip.timeline_start_ms,
            style=style,
        )
        w = AutoEditWorker(req, parent=self)
        w.finished_ok.connect(self._on_auto_edit_ready)
        self._start_ai_worker("auto_edit", w)

    def _on_highlight_reel_ok(self, path: object) -> None:
        if not isinstance(path, Path):
            return
        self.statusBar().showMessage(f"Highlight reel saved: {path.name}", 8000)

    def _on_color_reference_set_requested(self, clip_id: str) -> None:
        clip = self._project.get_clip(clip_id)
        if clip is None or clip.track_id != TRACK_VIDEO:
            return
        self._project.set_color_reference_clip_id(clip_id)
        self.statusBar().showMessage(
            f"Color reference: {clip.source_path.name}", 5000
        )

    def _on_color_match_to_reference_requested(self, target_id: str) -> None:
        ref_id = self._project.get_color_reference_clip_id()
        if not ref_id or ref_id == target_id:
            return
        if not self._require_gemini():
            return
        ref = self._project.get_clip(ref_id)
        tgt = self._project.get_clip(target_id)
        if ref is None or tgt is None or tgt.track_id != TRACK_VIDEO:
            return
        before = copy.deepcopy(tgt.color_settings)
        req = ColorMatchRequest(
            target_clip_id=target_id,
            ref_source_path=ref.source_path,
            ref_in_ms=ref.source_in_ms,
            ref_out_ms=ref.source_out_ms,
            target_source_path=tgt.source_path,
            target_in_ms=tgt.source_in_ms,
            target_out_ms=tgt.source_out_ms,
            before_settings=before,
        )
        w = ColorMatchWorker(req, parent=self)
        w.finished_ok.connect(self._on_color_match_finished)
        self._start_ai_worker("color_match", w)

    def _on_color_match_finished(self, result: object) -> None:
        if not isinstance(result, ColorMatchResult):
            return
        r = result
        clip = self._project.get_clip(r.target_clip_id)
        if clip is None:
            return
        before = copy.deepcopy(clip.color_settings)
        self._project.set_clip_color_settings(r.target_clip_id, r.settings)
        self._cmd_history.push(
            SetColorSettingsCommand(r.target_clip_id, before, r.settings)
        )
        self.statusBar().showMessage("Color match applied to clip.", 6000)

    def _start_music_suggest(self, clip: Clip) -> None:
        req = MusicSuggestRequest(
            clip_id=clip.id,
            source_path=clip.source_path,
            source_in_ms=clip.source_in_ms,
            source_out_ms=clip.source_out_ms,
        )
        w = MusicSuggestWorker(req, parent=self)
        w.finished_ok.connect(self._on_music_suggest_ready)
        self._start_ai_worker("music_suggest", w)

    def _on_music_suggest_ready(self, result: object) -> None:
        if not isinstance(result, MusicSuggestResult):
            return
        r = result
        dlg = MusicSuggestDialog(
            r.transcript,
            r.moods,
            r.tracks,
            self,
        )
        dlg.exec()
        path = dlg.selected_audio_path()
        if path is None or not path.is_file():
            return
        self._import_media(
            path,
            at_ms=self._project.position_ms,
            track_id=TRACK_AUDIO,
            start_preview=False,
        )

    def _on_auto_edit_ready(self, result: object) -> None:
        if not isinstance(result, AutoEditResult):
            return
        r = result
        if (r.new_in_ms, r.new_out_ms, r.new_timeline_start_ms) == (
            r.old_in_ms,
            r.old_out_ms,
            r.old_timeline_start_ms,
        ):
            self.statusBar().showMessage(r.summary, 8000)
            return
        self._project.trim_clip(
            r.clip_id, r.new_in_ms, r.new_out_ms, r.new_timeline_start_ms
        )
        self._cmd_history.push(
            TrimClipCommand(
                r.clip_id,
                r.old_in_ms,
                r.old_out_ms,
                r.old_timeline_start_ms,
                r.new_in_ms,
                r.new_out_ms,
                r.new_timeline_start_ms,
            )
        )
        self.statusBar().showMessage(r.summary, 8000)

    def _start_ai_worker(self, action_id: str, worker: BaseWorker) -> None:
        self._active_ai_worker = worker
        self._active_ai_action = action_id
        self._ai_sidebar.set_busy(action_id, True)

        self._progress.setValue(0)
        self._progress.setFormat(f"{action_id.replace('_', ' ').title()} %p%")
        self._progress.show()

        worker.progress.connect(self._progress.setValue)
        worker.log.connect(lambda msg: self.statusBar().showMessage(msg, 2500))
        worker.finished.connect(self._on_ai_worker_done)
        worker.failed.connect(self._on_ai_failed)
        worker.start()

    def _on_ai_worker_done(self) -> None:
        action_id = self._active_ai_action
        if action_id is not None:
            self._ai_sidebar.set_busy(action_id, False)
        self._progress.hide()
        self._progress.setFormat("Export %p%")
        self._progress.setValue(0)
        self._active_ai_worker = None
        self._active_ai_action = None

    def _on_ai_failed(self, msg: str) -> None:
        log.error("AI worker failed: {}", msg)
        QMessageBox.critical(self, "AI task failed", msg)
        self.statusBar().showMessage(f"AI task failed: {msg}", 6000)

    def _on_thumbnail_ready(self, result: object) -> None:
        if isinstance(result, Path):
            self.statusBar().showMessage(f"Thumbnail saved: {result}", 8000)

    def _on_content_split_ok(self, result: object) -> None:
        if isinstance(result, ContentSplitResult) and result.output_paths:
            n = len(result.output_paths)
            folder = result.output_paths[0].parent
            self.statusBar().showMessage(
                f"Exported {n} vertical Short file(s) to {folder}", 10_000
            )

    # ---------- Subtitles --------------------------------------------------

    def _start_subtitles(self, clip: Clip) -> None:
        if not self._require_gemini():
            return
        request = SubtitleRequest(
            source_path=clip.source_path,
            source_in_ms=clip.source_in_ms,
            source_out_ms=clip.source_out_ms,
            clip_id=clip.id,
        )
        worker = SubtitleWorker(request, parent=self)
        worker.finished_ok.connect(self._on_subtitles_ready)
        self.statusBar().showMessage(
            f"Generating subtitles for {clip.source_path.name}...", 3000
        )
        self._start_ai_worker("subtitles", worker)

    def _on_subtitles_ready(self, result: SubtitleResult) -> None:
        dialog = SubtitlesDialog(
            result.segments, result.request.source_path, parent=self
        )
        dialog.burn_in_requested.connect(
            lambda srt, src=result.request.source_path: self._start_burn_in(src, srt)
        )
        dialog.caption_style_export_requested.connect(
            self._on_caption_style_export_requested
        )
        dialog.exec()

    def _on_caption_style_export_requested(
        self,
        segments: object,
        source_path: object,
        style_id: str,
        output_path: object,
    ) -> None:
        if not isinstance(source_path, Path) or not isinstance(output_path, Path):
            return
        raw = segments
        if not isinstance(raw, list):
            return
        segs: list[Segment] = []
        for x in raw:
            if not isinstance(x, Segment):
                return
            segs.append(x)
        if not segs:
            return
        try:
            info = probe_media(source_path)
            duration_ms = info.duration_ms or 60_000
        except Exception:
            duration_ms = 60_000
        req = CaptionStyleRequest(
            source_path=source_path,
            output_path=output_path,
            segments=tuple(segs),
            style_id=str(style_id or "tiktok_classic"),
            source_duration_ms=int(duration_ms),
        )
        w = CaptionStyleWorker(req, parent=self)
        w.finished_ok.connect(self._on_caption_style_ready)
        self._start_ai_worker("caption_style", w)

    def _on_caption_style_ready(self, result: object) -> None:
        if isinstance(result, Path):
            self.statusBar().showMessage(
                f"Animated captions saved: {result.name}", 10_000
            )

    def _start_burn_in(self, source_path, srt_path) -> None:
        suggested = source_path.with_name(f"{source_path.stem}_subtitled{source_path.suffix}")
        out_path = self._pick_export_save_path(
            "Save Subtitled Video",
            suggested,
            "MP4 (*.mp4);;All files (*.*)",
        )
        if out_path is None:
            return

        try:
            info = probe_media(source_path)
            duration_ms = info.duration_ms or 60000
        except Exception:
            duration_ms = 60000

        request = BurnInRequest(
            source_path=source_path,
            subtitle_path=srt_path,
            output_path=out_path,
            source_duration_ms=duration_ms,
        )
        worker = BurnInWorker(request, parent=self)
        worker.finished_ok.connect(
            lambda path: self.statusBar().showMessage(
                f"Subtitled video saved: {path}", 8000
            )
        )
        self._start_ai_worker("subtitles", worker)

    # ---------- Smart Cut --------------------------------------------------

    def _start_smart_cut(self, clip: Clip) -> None:
        request = SmartCutRequest(source_path=clip.source_path, clip_id=clip.id)
        worker = SmartCutWorker(request, parent=self)
        worker.finished_ok.connect(self._on_smart_cut_ready)
        self.statusBar().showMessage(
            f"Scanning {clip.source_path.name} for silences...", 3000
        )
        self._start_ai_worker("auto_cut", worker)

    def _start_smart_cut_v2(self, clip: Clip) -> None:
        if not self._require_gemini():
            return
        request = SmartCutV2Request(
            source_path=clip.source_path,
            clip_id=clip.id,
            source_in_ms=clip.source_in_ms,
            source_out_ms=clip.source_out_ms,
        )
        worker = SmartCutV2Worker(request, parent=self)
        worker.finished_ok.connect(self._on_smart_cut_v2_ready)
        self.statusBar().showMessage(
            f"Smart Cut v2: transcribing {clip.source_path.name}…", 4000
        )
        self._start_ai_worker("smart_cut_v2", worker)

    def _on_smart_cut_v2_ready(self, result: SmartCutV2Result) -> None:
        clip = self._project.get_clip(result.request.clip_id)
        if clip is None:
            QMessageBox.information(
                self,
                "Smart Cut v2",
                "The source clip was removed before Smart Cut v2 finished.",
            )
            return
        if not result.suggestions:
            QMessageBox.information(
                self,
                "Smart Cut v2",
                "No cut suggestions were produced for this clip.",
            )
            return
        dialog = SmartCutV2Dialog(
            result.suggestions, clip.source_path.name, parent=self
        )
        if dialog.exec() == dialog.Accepted:
            approved = dialog.selected_cuts()
            self._apply_smart_cuts(clip.id, approved)

    def _on_smart_cut_ready(self, result: SmartCutResult) -> None:
        clip = self._project.get_clip(result.request.clip_id)
        if clip is None:
            QMessageBox.information(
                self,
                "Smart Cut",
                "The source clip was removed before Smart Cut finished.",
            )
            return
        if not result.suggestions:
            QMessageBox.information(
                self,
                "Smart Cut",
                "No silences found above the threshold. Nothing to cut.",
            )
            return

        dialog = SmartCutDialog(
            result.suggestions, clip.source_path.name, parent=self
        )
        if dialog.exec() == dialog.Accepted:
            approved = dialog.selected_cuts()
            self._apply_smart_cuts(clip.id, approved)

    def _apply_smart_cuts(
        self, clip_id: str, cuts: list[CutSuggestion]
    ) -> None:
        """Split + delete each approved cut range on the source clip.

        Each cut is in source-space (source_in_ms..source_out_ms). We walk
        them in reverse order so later splits don't invalidate earlier
        timeline positions.
        """
        if not cuts:
            return

        clip = self._project.get_clip(clip_id)
        if clip is None:
            return

        ordered = sorted(cuts, key=lambda c: c.start_ms, reverse=True)
        applied = 0
        for cut in ordered:
            current = self._project.get_clip(clip_id)
            if current is None:
                break
            if cut.start_ms < current.source_in_ms or cut.end_ms > current.source_out_ms:
                log.debug("Skipping cut outside clip bounds: {}-{}ms", cut.start_ms, cut.end_ms)
                continue

            left_timeline_at = current.timeline_start_ms + (cut.start_ms - current.source_in_ms)
            right_timeline_at = current.timeline_start_ms + (cut.end_ms - current.source_in_ms)

            self._project.split_clip_at(clip_id, left_timeline_at)
            mid = self._project.clip_at_position(current.track_id, left_timeline_at)
            if mid is None:
                continue
            self._project.split_clip_at(mid.id, right_timeline_at)
            to_remove = self._project.clip_at_position(current.track_id, left_timeline_at)
            if to_remove is not None:
                self._project.remove_clip(to_remove.id)
                applied += 1

        self.statusBar().showMessage(
            f"Smart Cut applied {applied} range(s)", 5000
        )

    # ---------- B-roll ----------------------------------------------------

    def _start_broll(self, clip: Clip) -> None:
        if not self._require_gemini():
            return
        request = BrollRequest(source_path=clip.source_path, clip_id=clip.id)
        worker = BrollWorker(request, parent=self)
        worker.finished_ok.connect(self._on_broll_ready)
        self.statusBar().showMessage(
            f"Analysing {clip.source_path.name} for B-roll...", 3000
        )
        self._start_ai_worker("broll", worker)

    def _on_broll_ready(self, result: BrollResult) -> None:
        clip = self._project.get_clip(result.request.clip_id)
        name = clip.source_path.name if clip else result.request.source_path.name
        dialog = BrollDialog(result.ideas, name, parent=self)
        dialog.exec()

    def _not_implemented_yet(self) -> None:
        self.statusBar().showMessage("Not implemented yet", 3000)

    def schedule_update_check(self) -> None:
        repo = app_prefs.effective_github_releases_repo()
        if not repo:
            return
        if self._update_worker is not None and self._update_worker.isRunning():
            return
        worker = UpdateCheckThread(repo, app_version.CURRENT_VERSION, self)
        worker.result.connect(self._on_background_update_result)
        worker.failed.connect(self._on_background_update_failed)
        self._update_worker = worker
        worker.start()

    def _on_background_update_failed(self, msg: str) -> None:
        log.debug("Background update check: {}", msg)
        if self._update_worker is not None:
            self._update_worker.deleteLater()
            self._update_worker = None

    def _on_background_update_result(self, info: object) -> None:
        if self._update_worker is not None:
            self._update_worker.deleteLater()
            self._update_worker = None
        if isinstance(info, ReleaseInfo):
            self._show_update_banner(info)

    def _dismiss_update_banner(self) -> None:
        if self._update_banner is None:
            return
        self.statusBar().removeWidget(self._update_banner)
        self._update_banner.deleteLater()
        self._update_banner = None

    def _show_update_banner(self, info: ReleaseInfo) -> None:
        self._dismiss_update_banner()
        bar = QWidget(self)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 2, 8, 2)
        msg = QLabel(
            f"Update available: <b>{info.tag_name}</b> "
            f"(installed {app_version.CURRENT_VERSION})"
        )
        msg.setTextFormat(Qt.RichText)
        details = QPushButton("Details…")
        details.clicked.connect(lambda: self._open_update_dialog(info))
        dismiss = QPushButton("Dismiss")
        dismiss.clicked.connect(self._dismiss_update_banner)
        lay.addWidget(msg)
        lay.addWidget(details)
        lay.addWidget(dismiss)
        bar.setStyleSheet(
            "background-color:#2a2538;border-top:1px solid #5EE6D0;padding:2px 0;"
        )
        self.statusBar().addWidget(bar, 1)
        self._update_banner = bar

    def _open_update_dialog(self, info: ReleaseInfo) -> None:
        dlg = UpdateDialog(self, info, app_version.CURRENT_VERSION)
        dlg.exec()

    def _on_check_for_updates(self) -> None:
        repo = app_prefs.effective_github_releases_repo()
        if not repo:
            QMessageBox.information(
                self,
                "Updates",
                "Set <b>GH_EDITOR_RELEASES_REPO</b> in your <tt>.env</tt> file, or enter "
                "<tt>owner/repo</tt> under <b>Preferences → Updates</b>, to enable update checks.",
            )
            return
        self.statusBar().showMessage("Checking for updates…", 4000)
        worker = UpdateCheckThread(repo, app_version.CURRENT_VERSION, self)

        def finished(info: object) -> None:
            worker.deleteLater()
            if isinstance(info, ReleaseInfo):
                self._open_update_dialog(info)
            else:
                QMessageBox.information(
                    self, "Updates", "You're already on the latest release."
                )

        def failed(_msg: str) -> None:
            worker.deleteLater()
            QMessageBox.warning(
                self,
                "Updates",
                "Could not reach GitHub. Check your connection or try again later.",
            )

        worker.result.connect(finished)
        worker.failed.connect(failed)
        worker.start()

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "About Ghost Editor",
            f"<b>Ghost Editor</b> {app_version.CURRENT_VERSION}<br>"
            "AI-powered desktop video editor.<br><br>"
            "Built with PySide6, VLC &amp; FFmpeg.",
        )
