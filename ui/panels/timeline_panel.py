"""Model-driven multi-track timeline.

Observes a ``ProjectModel`` and re-renders clips in response to
``clip_added`` / ``clip_updated`` / ``clip_removed`` signals. Accepts
drops from the asset library (URLs) and from the OS. Click-to-seek and
drag-the-playhead both emit ``seek_requested``; the main window forwards
that to the preview engine. Ruler: horizontal drag zooms; short click
seeks; Ctrl+Wheel still zooms.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QMenu,
    QToolButton,
    QWidget,
)

from engine.command_history import (
    CommandHistory,
    MacroCommand,
    MoveClipCommand,
    TrimClipCommand,
)
from engine.ripple_edit import apply_roll_right_trim, ripple_shift_after_trim
from engine.project import (
    TRACK_AUDIO,
    TRACK_OVERLAY,
    TRACK_SUBS,
    TRACK_TEXT,
    TRACK_VIDEO,
    Clip,
    ProjectModel,
    is_supported,
)
from engine.sticker_worker import path_looks_like_sticker
from utils.logger import log

from ._common import PanelFrame
from .timeline_items import (
    LEFT_GUTTER,
    MIN_TIMELINE_SECONDS,
    PIXELS_PER_SECOND,
    PX_PER_MS,
    RULER_HEIGHT,
    SNAP_PX,
    TRACK_COLORS,
    TRACK_GAP,
    TRACK_HEIGHT,
    TRACK_LABELS,
    TRACK_ORDER,
    BeatMarkLineItem,
    ClipItem,
    PlayheadItem,
    TextClipItem,
    ms_to_x,
    track_y,
    x_to_ms,
)


class TimelineView(QGraphicsView):
    """QGraphicsView with Ctrl+Wheel and ruler-swipe horizontal zoom."""

    MIN_SCALE = 0.25
    MAX_SCALE = 6.0
    RULER_ZOOM_START_PX = 4
    RULER_ZOOM_K = 0.0052

    def __init__(self, scene: QGraphicsScene, owner: "TimelinePanel") -> None:
        super().__init__(scene, owner)
        self._owner = owner
        self.setFocusPolicy(Qt.StrongFocus)
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self._scale_x = 1.0
        self._ruler_gesture = False
        self._ruler_press_pos = QPoint(0, 0)
        self._ruler_last_x = 0
        self._ruler_did_zoom = False

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.ControlModifier:
            delta = event.angleDelta().y()
            factor = 1.15 if delta > 0 else 1 / 1.15
            new_scale = max(self.MIN_SCALE, min(self.MAX_SCALE, self._scale_x * factor))
            factor = new_scale / self._scale_x
            self._scale_x = new_scale
            self.scale(factor, 1.0)
            event.accept()
            return
        super().wheelEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        self._owner._handle_drag_enter(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        self._owner._handle_drag_move(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._owner._handle_drop(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self._owner._handle_keyboard_trim(event):
            event.accept()
            return
        if event.key() == Qt.Key_A and (event.modifiers() & Qt.ControlModifier):
            self._owner._select_all_clips_on_current_track()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            scene_pos = self.mapToScene(event.pos())
            if scene_pos.y() < RULER_HEIGHT:
                self._ruler_gesture = True
                self._ruler_press_pos = event.pos()
                self._ruler_last_x = event.pos().x()
                self._ruler_did_zoom = False
                self.setCursor(QCursor(Qt.SizeHorCursor))
                event.accept()
                return
            item = self.itemAt(event.pos())
            if item is None and scene_pos.x() >= LEFT_GUTTER:
                self._owner.seek_requested.emit(x_to_ms(scene_pos.x()))
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._ruler_gesture and (event.buttons() & Qt.LeftButton):
            dist = (event.pos() - self._ruler_press_pos).manhattanLength()
            if dist > self.RULER_ZOOM_START_PX:
                if not self._ruler_did_zoom:
                    self._ruler_did_zoom = True
                    self._ruler_last_x = event.pos().x()
                else:
                    dx = event.pos().x() - self._ruler_last_x
                    self._ruler_last_x = event.pos().x()
                    if dx != 0:
                        factor = 1.0 + self.RULER_ZOOM_K * dx
                        factor = max(0.65, min(1.4, factor))
                        new_s = self._scale_x * factor
                        new_s = max(self.MIN_SCALE, min(self.MAX_SCALE, new_s))
                        self.scale(new_s / self._scale_x, 1.0)
                        self._scale_x = new_s
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._ruler_gesture and event.button() == Qt.LeftButton:
            if not self._ruler_did_zoom:
                sp = self.mapToScene(self._ruler_press_pos)
                if sp.x() >= LEFT_GUTTER:
                    self._owner.seek_requested.emit(x_to_ms(sp.x()))
            self._ruler_gesture = False
            self._ruler_did_zoom = False
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class TimelinePanel(PanelFrame):
    seek_requested = Signal(int)
    import_requested = Signal(str, int, str)            # path, at_ms, track_id
    trim_export_requested = Signal(str)                 # clip_id
    delete_requested = Signal(str)                      # clip_id
    split_requested = Signal(str, int)                  # clip_id, at_ms
    transition_set = Signal(str, object, object)        # clip_id, before, after Transition
    transition_dialog_requested = Signal(str)           # clip_id — open TransitionsDialog
    speed_dialog_requested = Signal(str)                # clip_id — SpeedDialog + SpeedWorker
    reframe_dialog_requested = Signal(str)              # clip_id — ReframeDialog + ReframeWorker
    face_track_requested = Signal(str)                  # clip_id — Phase 13.1 FaceTrackWorker
    face_blur_requested = Signal(str)                  # clip_id — Phase 14.3 FaceBlurWorker
    effects_dialog_requested = Signal(str)              # clip_id — EffectsDialog
    chromakey_dialog_requested = Signal(str)           # clip_id — ChromaKeyDialog
    pip_dialog_requested = Signal(str)                  # clip_id — PiP (OVERLAY track)
    sticker_dialog_requested = Signal(str)              # clip_id — GIF/WebP loop (OVERLAY)
    jl_dialog_requested = Signal(str)                   # clip_id — J/L cut offset
    color_reference_set_requested = Signal(str)         # clip_id — Phase 11.3
    color_match_to_reference_requested = Signal(str)    # target clip_id
    drop_feedback = Signal(str)                         # human-readable message
    clip_selection_changed = Signal(object)             # str | None — selected clip id
    # Filmora-style quick add at playhead: TRACK_* or "text" / "subs_import"
    track_quick_add_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Timeline",
            subtitle="＋ Add at playhead; ruler: drag left/right to zoom, click to seek; Ctrl+Wheel=zoom.",
            parent=parent,
        )
        self.body.setContentsMargins(0, 0, 0, 0)

        self._project: ProjectModel | None = None
        self._history: CommandHistory | None = None
        self._clip_items: dict[str, ClipItem] = {}
        self._text_items: dict[str, TextClipItem] = {}
        self._scene = QGraphicsScene(self)
        self._scene.setBackgroundBrush(QBrush(QColor("#0E0E12")))

        tb = QHBoxLayout()
        self._btn_ripple = QToolButton()
        self._btn_ripple.setText("Ripple")
        self._btn_ripple.setToolTip("Ripple trim: shift later clips on the track with the edit")
        self._btn_ripple.setCheckable(True)
        self._btn_ripple.toggled.connect(self._on_ripple_toggled)
        self._btn_roll = QToolButton()
        self._btn_roll.setText("Roll")
        self._btn_roll.setToolTip("Roll edit: trim between two adjacent clips without moving the rest of the timeline")
        self._btn_roll.setCheckable(True)
        self._btn_roll.toggled.connect(self._on_roll_toggled)
        tb.addWidget(self._btn_ripple)
        tb.addWidget(self._btn_roll)

        self._btn_add_menu = QToolButton()
        self._btn_add_menu.setText("+ Add")
        self._btn_add_menu.setToolTip(
            "Add content at the playhead (same idea as Filmora: pick track / type)"
        )
        self._btn_add_menu.setPopupMode(QToolButton.InstantPopup)
        add_menu = QMenu(self)
        add_menu.addAction("Main video (import media on Video track)…").triggered.connect(
            lambda: self.track_quick_add_requested.emit(TRACK_VIDEO)
        )
        add_menu.addAction("Overlay / B-roll (import on Overlay track)…").triggered.connect(
            lambda: self.track_quick_add_requested.emit(TRACK_OVERLAY)
        )
        add_menu.addAction("Audio (import on Audio track)…").triggered.connect(
            lambda: self.track_quick_add_requested.emit(TRACK_AUDIO)
        )
        add_menu.addAction("Text / title (new text block)…").triggered.connect(
            lambda: self.track_quick_add_requested.emit("text")
        )
        add_menu.addAction("Subtitles layer (import media on Subs track)…").triggered.connect(
            lambda: self.track_quick_add_requested.emit(TRACK_SUBS)
        )
        add_menu.addSeparator()
        _tip = add_menu.addAction(
            "Tip: you can also drag from the library or use File → Import"
        )
        _tip.setEnabled(False)
        self._btn_add_menu.setMenu(add_menu)
        tb.addWidget(self._btn_add_menu)

        quick = QHBoxLayout()
        quick.setSpacing(4)
        for tip, tid, label in (
            ("Add video at playhead", TRACK_VIDEO, "+V"),
            ("Add overlay at playhead", TRACK_OVERLAY, "+O"),
            ("Add audio at playhead", TRACK_AUDIO, "+A"),
            ("Add text at playhead", "text", "+T"),
            ("Add on subs track", TRACK_SUBS, "+S"),
        ):
            b = QToolButton()
            b.setText(label)
            b.setToolTip(tip)
            b.clicked.connect(lambda checked=False, x=tid: self.track_quick_add_requested.emit(x))
            quick.addWidget(b)
        tb.addLayout(quick)
        tb.addStretch(1)
        self.body.addLayout(tb)

        self._view = TimelineView(self._scene, self)
        self.body.addWidget(self._view)

        self._playhead = PlayheadItem(scene_height=self._scene_total_height())
        self._playhead.seek_requested.connect(self.seek_requested.emit)
        self._scene.addItem(self._playhead)
        self._scene.selectionChanged.connect(self._on_scene_selection_changed)
        self._beat_line_items: list[BeatMarkLineItem] = []

        self._redraw_background(MIN_TIMELINE_SECONDS * 1000)

    def bind_project(
        self, project: ProjectModel, command_history: CommandHistory | None = None
    ) -> None:
        self._project = project
        self._history = command_history
        self._btn_ripple.setChecked(project.ripple_mode)
        self._btn_roll.setChecked(project.roll_mode)
        project.clip_added.connect(self._on_clip_added)
        project.clip_updated.connect(self._on_clip_updated)
        project.clip_removed.connect(self._on_clip_removed)
        project.text_clip_added.connect(self._on_text_clip_added)
        project.text_clip_updated.connect(self._on_text_clip_updated)
        project.text_clip_removed.connect(self._on_text_clip_removed)
        project.position_changed.connect(self._on_position_changed)
        project.duration_changed.connect(self._on_duration_changed)
        project.beat_markers_changed.connect(self._sync_beat_markers)
        for tc in project.text_clips_snapshot():
            self._on_text_clip_added(tc)
        self._sync_beat_markers()

    def project(self) -> ProjectModel | None:
        return self._project

    def sync_ripple_roll_from_project(self) -> None:
        """Keep Ripple/Roll toggles in sync with the model (e.g. after session restore)."""
        if self._project is None:
            return
        self._btn_ripple.blockSignals(True)
        self._btn_ripple.setChecked(self._project.ripple_mode)
        self._btn_ripple.blockSignals(False)
        self._btn_roll.blockSignals(True)
        self._btn_roll.setChecked(self._project.roll_mode)
        self._btn_roll.blockSignals(False)

    def ripple_edit_enabled(self) -> bool:
        return bool(self._project and self._project.ripple_mode)

    def roll_edit_enabled(self) -> bool:
        return bool(self._project and self._project.roll_mode)

    def _on_ripple_toggled(self, on: bool) -> None:
        if self._project is not None:
            self._project.ripple_mode = on
        if on and self._btn_roll.isChecked():
            self._btn_roll.blockSignals(True)
            self._btn_roll.setChecked(False)
            self._btn_roll.blockSignals(False)
            if self._project is not None:
                self._project.roll_mode = False

    def _on_roll_toggled(self, on: bool) -> None:
        if self._project is not None:
            self._project.roll_mode = on
        if on and self._btn_ripple.isChecked():
            self._btn_ripple.blockSignals(True)
            self._btn_ripple.setChecked(False)
            self._btn_ripple.blockSignals(False)
            if self._project is not None:
                self._project.ripple_mode = False

    def _select_all_clips_on_current_track(self) -> None:
        if self._project is None:
            return
        track_id: str | None = None
        for it in self._scene.selectedItems():
            if isinstance(it, ClipItem):
                track_id = it.clip.track_id
                break
        if track_id is None:
            track_id = TRACK_VIDEO
        self._scene.clearSelection()
        for item in self._clip_items.values():
            if item.clip.track_id == track_id:
                item.setSelected(True)

    def _handle_keyboard_trim(self, event: QKeyEvent) -> bool:
        """Arrow keys: nudge trim (Left = head, Right = tail). Shift=10f, Alt=1s source."""
        if self._project is None:
            return False
        key = event.key()
        if key not in (Qt.Key_Left, Qt.Key_Right):
            return False
        selected = [it for it in self._scene.selectedItems() if isinstance(it, ClipItem)]
        if len(selected) != 1:
            return False
        clip = selected[0].clip
        oi, oo, otl = clip.source_in_ms, clip.source_out_ms, clip.timeline_start_ms
        fps = float(clip.source_fps) if clip.source_fps and clip.source_fps > 0 else 30.0
        fms = max(1, int(round(1000.0 / max(fps, 0.01))))
        mods = event.modifiers()
        if mods & Qt.AltModifier:
            step = 1000
        elif mods & Qt.ShiftModifier:
            step = 10 * fms
        else:
            step = fms
        max_out = clip.source_duration_ms or oo
        if key == Qt.Key_Left:
            new_in = max(0, min(oi + step, oo - 1))
            new_tl = max(0, otl + (new_in - oi))
            self._on_trim_committed(
                clip.id, oi, oo, otl, new_in, oo, new_tl, "left"
            )
        else:
            new_out = max(oi + 1, min(oo - step, max_out))
            self._on_trim_committed(
                clip.id, oi, oo, otl, oi, new_out, otl, "right"
            )
        return True

    def playhead_ms(self) -> int:
        return self._playhead.position_ms()

    def iter_other_clips(self, exclude_id: str):
        for cid, item in self._clip_items.items():
            if cid != exclude_id:
                yield item.clip

    def iter_other_text_clips(self, exclude_id: str):
        for tid, item in self._text_items.items():
            if tid != exclude_id:
                yield item.text_clip

    def _scene_total_height(self) -> float:
        return RULER_HEIGHT + len(TRACK_ORDER) * (TRACK_HEIGHT + TRACK_GAP)

    def _scene_total_width(self, duration_ms: int) -> float:
        seconds = max(MIN_TIMELINE_SECONDS, int(duration_ms / 1000) + 30)
        return LEFT_GUTTER + seconds * PIXELS_PER_SECOND

    def _redraw_background(self, duration_ms: int) -> None:
        for item in list(self._scene.items()):
            if isinstance(
                item, (ClipItem, TextClipItem, PlayheadItem, BeatMarkLineItem)
            ):
                continue
            self._scene.removeItem(item)

        width = self._scene_total_width(duration_ms)
        height = self._scene_total_height()
        self._scene.setSceneRect(0, 0, width, height)
        self._playhead.set_scene_height(height)

        self._draw_ruler(width)
        self._draw_tracks(width)
        self._sync_beat_markers()

    def _sync_beat_markers(self, _=None) -> None:
        for it in self._beat_line_items:
            self._scene.removeItem(it)
        self._beat_line_items.clear()
        if self._project is None:
            return
        h = self._scene_total_height() - 1.0
        for ms in self._project.get_beat_markers():
            x = float(ms_to_x(int(ms)))
            line = BeatMarkLineItem(x, float(RULER_HEIGHT), h)
            self._scene.addItem(line)
            self._beat_line_items.append(line)

    def _draw_ruler(self, width: float) -> None:
        bg = QGraphicsRectItem(QRectF(0, 0, width, RULER_HEIGHT))
        bg.setBrush(QBrush(QColor("#16161C")))
        bg.setPen(QPen(QColor("#262631")))
        bg.setZValue(-10)
        self._scene.addItem(bg)

        pen_major = QPen(QColor("#5EE6D0"))
        pen_major.setWidthF(1.0)
        pen_minor = QPen(QColor("#262631"))
        pen_minor.setWidthF(1.0)

        font = QFont()
        font.setPointSize(8)

        total_seconds = int((width - LEFT_GUTTER) / PIXELS_PER_SECOND) + 1
        for second in range(0, total_seconds + 1):
            x = LEFT_GUTTER + second * PIXELS_PER_SECOND
            is_major = second % 5 == 0
            tick_top = 4 if is_major else 14
            line = self._scene.addLine(x, tick_top, x, RULER_HEIGHT - 2,
                                       pen_major if is_major else pen_minor)
            line.setZValue(-5)
            if is_major:
                minutes, secs = divmod(second, 60)
                label = QGraphicsSimpleTextItem(f"{minutes:02d}:{secs:02d}")
                label.setBrush(QBrush(QColor("#8A8A96")))
                label.setFont(font)
                label.setPos(x + 3, 3)
                label.setZValue(-5)
                self._scene.addItem(label)

    def _draw_tracks(self, width: float) -> None:
        label_font = QFont()
        label_font.setBold(True)
        label_font.setPointSize(9)

        for track_id in TRACK_ORDER:
            y = track_y(track_id)
            accent = TRACK_COLORS[track_id]

            gutter = QGraphicsRectItem(QRectF(0, y, LEFT_GUTTER, TRACK_HEIGHT))
            gutter.setBrush(QBrush(QColor("#1C1C25")))
            gutter.setPen(QPen(QColor("#262631")))
            gutter.setZValue(-5)
            self._scene.addItem(gutter)

            bar = QGraphicsRectItem(QRectF(0, y, 4, TRACK_HEIGHT))
            bar.setBrush(QBrush(accent))
            bar.setPen(QPen(Qt.NoPen))
            bar.setZValue(-4)
            self._scene.addItem(bar)

            label = QGraphicsSimpleTextItem(TRACK_LABELS[track_id])
            label.setBrush(QBrush(QColor("#E6E6EC")))
            label.setFont(label_font)
            label.setPos(14, y + (TRACK_HEIGHT - 14) / 2)
            label.setZValue(-3)
            self._scene.addItem(label)

            lane = QGraphicsRectItem(QRectF(LEFT_GUTTER, y, width - LEFT_GUTTER, TRACK_HEIGHT))
            lane.setBrush(QBrush(QColor("#16161C")))
            lane.setPen(QPen(QColor("#262631")))
            lane.setZValue(-5)
            self._scene.addItem(lane)

    def _on_clip_added(self, clip: Clip) -> None:
        item = ClipItem(clip, self)
        item.move_committed.connect(self._on_move_committed)
        item.trim_committed.connect(self._on_trim_committed)
        item.transition_set.connect(self.transition_set.emit)
        item.context_menu_requested.connect(self._show_clip_menu)
        item.pip_dialog_requested.connect(self.pip_dialog_requested.emit)
        self._scene.addItem(item)
        self._clip_items[clip.id] = item
        self._ensure_width_for(clip.timeline_end_ms)

    def _on_clip_updated(self, clip: Clip) -> None:
        item = self._clip_items.get(clip.id)
        if item is not None:
            item.update_from_model(clip)
            self._ensure_width_for(clip.timeline_end_ms)

    def _on_clip_removed(self, clip_id: str) -> None:
        item = self._clip_items.pop(clip_id, None)
        if item is not None:
            self._scene.removeItem(item)

    def _on_text_clip_added(self, text_clip: object) -> None:
        from engine.text_clip import TextClip

        if not isinstance(text_clip, TextClip):
            return
        item = TextClipItem(text_clip, self)
        item.move_committed.connect(self._on_text_move_committed)
        item.trim_committed.connect(self._on_text_trim_committed)
        item.context_menu_requested.connect(self._show_text_clip_menu)
        self._scene.addItem(item)
        self._text_items[text_clip.id] = item
        self._ensure_width_for(text_clip.timeline_end_ms)

    def _on_text_clip_updated(self, text_clip: object) -> None:
        from engine.text_clip import TextClip

        if not isinstance(text_clip, TextClip):
            return
        item = self._text_items.get(text_clip.id)
        if item is not None:
            item.update_from_model(text_clip)
            self._ensure_width_for(text_clip.timeline_end_ms)

    def _on_text_clip_removed(self, clip_id: str) -> None:
        item = self._text_items.pop(clip_id, None)
        if item is not None:
            self._scene.removeItem(item)

    def _on_text_move_committed(self, clip_id: str, new_start_ms: int) -> None:
        if self._project is not None:
            self._project.move_text_clip(clip_id, new_start_ms)

    def _on_text_trim_committed(
        self, clip_id: str, start_ms: int, duration_ms: int
    ) -> None:
        if self._project is not None:
            self._project.trim_text_clip(clip_id, start_ms, duration_ms)

    def _show_text_clip_menu(self, clip_id: str, scene_pos: QPointF) -> None:
        menu = QMenu(self)
        act_delete = menu.addAction("Delete title")
        global_pos = self._view.mapToGlobal(self._view.mapFromScene(scene_pos))
        chosen = menu.exec(global_pos)
        if chosen is act_delete:
            self.delete_requested.emit(clip_id)

    def _on_position_changed(self, ms: int) -> None:
        self._playhead.set_position_ms(ms)

    def _on_duration_changed(self, ms: int) -> None:
        self._ensure_width_for(ms)

    def _on_scene_selection_changed(self) -> None:
        for it in self._scene.selectedItems():
            if isinstance(it, ClipItem):
                self.clip_selection_changed.emit(it.clip_id)
                return
            if isinstance(it, TextClipItem):
                self.clip_selection_changed.emit(None)
                return
        self.clip_selection_changed.emit(None)

    def _ensure_width_for(self, duration_ms: int) -> None:
        needed = self._scene_total_width(duration_ms)
        if self._scene.sceneRect().width() < needed - 0.5:
            self._redraw_background(duration_ms)

    def _on_move_committed(
        self, clip_id: str, old_start_ms: int, new_start_ms: int
    ) -> None:
        if self._project is None:
            return
        p = self._project
        delta = new_start_ms - old_start_ms
        selected = [
            it
            for it in self._scene.selectedItems()
            if isinstance(it, ClipItem) and it.isSelected()
        ]
        ref = p.get_clip(clip_id)
        if (
            ref is not None
            and delta != 0
            and len(selected) > 1
            and any(it.clip_id == clip_id for it in selected)
        ):
            tid = ref.track_id
            moves: list[tuple[str, int, int]] = []
            for it in selected:
                c = it.clip
                if c.track_id != tid:
                    continue
                o = c.timeline_start_ms
                n = max(0, o + delta)
                if o == n:
                    continue
                moves.append((c.id, o, n))
            if len(moves) > 1:
                for cid, _o, n in moves:
                    p.move_clip(cid, n)
                if self._history is not None:
                    self._history.push(
                        MacroCommand(
                            tuple(
                                MoveClipCommand(cid, o, n)
                                for (cid, o, n) in moves
                            )
                        )
                    )
                return
        p.move_clip(clip_id, new_start_ms)
        if self._history is not None:
            self._history.push(
                MoveClipCommand(clip_id, old_start_ms, new_start_ms)
            )

    def _on_trim_committed(
        self,
        clip_id: str,
        old_in: int,
        old_out: int,
        old_tl: int,
        new_in: int,
        new_out: int,
        new_tl: int,
        trim_side: str = "right",
    ) -> None:
        if self._project is None:
            return
        p = self._project
        if (old_in, old_out, old_tl) == (new_in, new_out, new_tl):
            return

        d_span = (new_out - new_in) - (old_out - old_in)
        if p.roll_mode and trim_side == "right" and d_span != 0:
            roll_cmd = apply_roll_right_trim(
                p, clip_id, old_in, old_out, old_tl, new_in, new_out, new_tl
            )
            if roll_cmd is not None:
                if self._history is not None:
                    self._history.push(roll_cmd)
                return

        p.trim_clip(clip_id, new_in, new_out, new_tl)
        moves: list[tuple[str, int, int]] = []
        if p.ripple_mode:
            moves = ripple_shift_after_trim(p, clip_id, old_in, old_out, old_tl)

        if self._history is None:
            return
        trim_cmd = TrimClipCommand(
            clip_id, old_in, old_out, old_tl, new_in, new_out, new_tl
        )
        if not moves:
            self._history.push(trim_cmd)
            return
        children: list = [trim_cmd]
        for cid, o_s, n_s in moves:
            children.append(MoveClipCommand(cid, o_s, n_s))
        self._history.push(MacroCommand(tuple(children)))

    def _show_clip_menu(self, clip_id: str, scene_pos: QPointF) -> None:
        if self._project is None:
            return
        clip = self._project.get_clip(clip_id)
        if clip is None:
            return

        menu = QMenu(self)
        act_split = menu.addAction("Split at Playhead")
        act_export = menu.addAction("Trim && Export...")
        act_transition = None
        act_effects = None
        act_chroma = None
        if clip.track_id != TRACK_OVERLAY:
            act_transition = menu.addAction("Add Transition…")
            act_effects = menu.addAction("Effects…")
            act_chroma = menu.addAction("Chroma Key…")
        act_speed = menu.addAction("Change Speed…")
        act_jl = None
        if clip.track_id in (TRACK_VIDEO, TRACK_AUDIO, TRACK_SUBS, TRACK_OVERLAY):
            act_jl = menu.addAction("J / L cut (audio offset)…")
        act_reframe = None
        act_face_track = None
        act_face_blur = None
        act_color_ref = None
        act_color_match = None
        if clip.track_id == TRACK_VIDEO:
            act_reframe = menu.addAction("Reframe…")
            act_face_track = menu.addAction("Face track (9:16 export)…")
            act_face_blur = menu.addAction("Face blur (privacy)…")
            act_color_ref = menu.addAction("Set as color reference")
            act_color_match = menu.addAction("Match color to reference…")
            ref_id = (
                self._project.get_color_reference_clip_id()
                if self._project is not None
                else None
            )
            if act_color_match is not None:
                act_color_match.setEnabled(bool(ref_id and ref_id != clip_id))
        act_pip = None
        act_sticker = None
        if clip.track_id == TRACK_OVERLAY:
            act_pip = menu.addAction("Picture in Picture…")
            if path_looks_like_sticker(clip.source_path):
                act_sticker = menu.addAction("Sticker / GIF…")
        menu.addSeparator()
        act_delete = menu.addAction("Delete")

        global_pos = self._view.mapToGlobal(self._view.mapFromScene(scene_pos))
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        if chosen is act_split:
            self.split_requested.emit(clip_id, self._playhead.position_ms())
        elif chosen is act_export:
            self.trim_export_requested.emit(clip_id)
        elif act_transition is not None and chosen is act_transition:
            self.transition_dialog_requested.emit(clip_id)
        elif chosen is act_speed:
            self.speed_dialog_requested.emit(clip_id)
        elif act_jl is not None and chosen is act_jl:
            self.jl_dialog_requested.emit(clip_id)
        elif act_reframe is not None and chosen is act_reframe:
            self.reframe_dialog_requested.emit(clip_id)
        elif act_face_track is not None and chosen is act_face_track:
            self.face_track_requested.emit(clip_id)
        elif act_face_blur is not None and chosen is act_face_blur:
            self.face_blur_requested.emit(clip_id)
        elif act_color_ref is not None and chosen is act_color_ref:
            self.color_reference_set_requested.emit(clip_id)
        elif act_color_match is not None and chosen is act_color_match:
            self.color_match_to_reference_requested.emit(clip_id)
        elif act_effects is not None and chosen is act_effects:
            self.effects_dialog_requested.emit(clip_id)
        elif act_chroma is not None and chosen is act_chroma:
            self.chromakey_dialog_requested.emit(clip_id)
        elif act_pip is not None and chosen is act_pip:
            self.pip_dialog_requested.emit(clip_id)
        elif act_sticker is not None and chosen is act_sticker:
            self.sticker_dialog_requested.emit(clip_id)
        elif chosen is act_delete:
            self.delete_requested.emit(clip_id)

    def _handle_drag_enter(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime.hasUrls():
            log.debug(
                "Timeline dragEnter accepted: {} urls",
                len(mime.urls()),
            )
            event.setDropAction(Qt.CopyAction)
            event.accept()
            return
        log.debug("Timeline dragEnter ignored (no urls). formats={}", mime.formats())
        event.ignore()

    def _handle_drag_move(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def _handle_drop(self, event: QDropEvent) -> None:
        mime = event.mimeData()
        if not mime.hasUrls():
            log.warning("Timeline drop ignored: no URL mime data")
            event.ignore()
            return

        scene_pos = self._view.mapToScene(event.position().toPoint())
        drop_ms = x_to_ms(max(scene_pos.x(), LEFT_GUTTER))
        drop_track = self._track_for_y(scene_pos.y())

        if drop_track == TRACK_TEXT:
            self.drop_feedback.emit("Use the Text / Titles panel to add titles — not file drop.")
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
            log.info(
                "Timeline drop: {} -> track={} at {}ms",
                path.name, drop_track or "auto", drop_ms,
            )
            self.import_requested.emit(str(path), drop_ms, drop_track or "")
            accepted += 1

        if skipped:
            log.warning("Timeline drop skipped: {}", ", ".join(skipped))
            self.drop_feedback.emit(f"Skipped: {', '.join(skipped)}")

        if accepted:
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            if not skipped:
                self.drop_feedback.emit("Nothing to import - drop supported media files")
            event.ignore()

    def _track_for_y(self, y: float) -> str | None:
        for track_id in TRACK_ORDER:
            ty = track_y(track_id)
            if ty <= y <= ty + TRACK_HEIGHT:
                return track_id
        return None
