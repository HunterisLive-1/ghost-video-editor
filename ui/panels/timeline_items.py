"""Graphics items for the interactive timeline.

``ClipItem`` is a ``QGraphicsObject`` so it can emit Qt signals. The timeline
panel connects to those signals to forward user gestures (move, trim, split,
delete, export) to the ``ProjectModel``.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsObject,
    QGraphicsSceneHoverEvent,
    QGraphicsSceneMouseEvent,
    QStyleOptionGraphicsItem,
    QWidget,
)

from engine.project import Clip, TRACK_AUDIO, TRACK_OVERLAY, TRACK_SUBS, TRACK_TEXT, TRACK_VIDEO
from engine.text_clip import TextClip
from engine.transitions import Transition, TransitionType

if TYPE_CHECKING:
    from .timeline_panel import TimelinePanel


RULER_HEIGHT = 28
TRACK_HEIGHT = 56
TRACK_GAP = 6
LEFT_GUTTER = 96
PIXELS_PER_SECOND = 40.0
PX_PER_MS = PIXELS_PER_SECOND / 1000.0
MIN_TIMELINE_SECONDS = 120
TRIM_HANDLE_PX = 8
TRANS_HANDLE_PX = 20  # zone left of right trim: drag to set transition overlap
SNAP_PX = 8

TRACK_ORDER = (TRACK_VIDEO, TRACK_OVERLAY, TRACK_TEXT, TRACK_AUDIO, TRACK_SUBS)
TRACK_LABELS = {
    TRACK_VIDEO: "VIDEO",
    TRACK_OVERLAY: "OVERLAY",
    TRACK_TEXT: "TEXT",
    TRACK_AUDIO: "AUDIO",
    TRACK_SUBS: "SUBS",
}
TRACK_COLORS = {
    TRACK_VIDEO: QColor("#7C5CFF"),
    TRACK_OVERLAY: QColor("#E87CFF"),
    TRACK_TEXT: QColor("#7AE2FF"),
    TRACK_AUDIO: QColor("#5EE6D0"),
    TRACK_SUBS: QColor("#FFB65E"),
}


def ms_to_x(ms: int) -> float:
    return LEFT_GUTTER + max(0, int(ms)) * PX_PER_MS


def x_to_ms(x: float) -> int:
    return max(0, int(round((x - LEFT_GUTTER) / PX_PER_MS)))


def track_y(track_id: str) -> int:
    idx = TRACK_ORDER.index(track_id)
    return RULER_HEIGHT + idx * (TRACK_HEIGHT + TRACK_GAP)


class BeatMarkLineItem(QGraphicsLineItem):
    """Phase 10.2: orange tick through all tracks; below playhead, above background."""

    def __init__(self, x: float, y0: float, y1: float) -> None:
        super().__init__(x, y0, x, y1)
        pen = QPen(QColor("#E89B3C"))
        pen.setWidthF(1.0)
        pen.setCosmetic(True)
        self.setPen(pen)
        self.setZValue(25)
        self.setAcceptedMouseButtons(Qt.NoButton)


class PlayheadItem(QGraphicsObject):
    """Draggable vertical playhead that spans the entire scene."""

    seek_requested = Signal(int)

    def __init__(self, scene_height: float) -> None:
        super().__init__()
        self._height = scene_height
        self._dragging = False
        self._position_ms = 0
        self.setZValue(1000)
        self.setFlag(QGraphicsItem.ItemIsMovable, False)
        self.setFlag(QGraphicsItem.ItemIgnoresTransformations, False)
        self.setAcceptHoverEvents(True)
        self.setCursor(QCursor(Qt.SizeHorCursor))
        self.set_position_ms(0)

    def boundingRect(self) -> QRectF:
        return QRectF(-6, 0, 12, self._height)

    def set_scene_height(self, h: float) -> None:
        self.prepareGeometryChange()
        self._height = h

    def set_position_ms(self, ms: int) -> None:
        self._position_ms = max(0, int(ms))
        self.setPos(ms_to_x(self._position_ms), 0)

    def position_ms(self) -> int:
        return self._position_ms

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        pen = QPen(QColor("#FF5E7A"))
        pen.setWidthF(2.0)
        painter.setPen(pen)
        painter.drawLine(0, 0, 0, self._height)

        painter.setBrush(QBrush(QColor("#FF5E7A")))
        painter.setPen(Qt.NoPen)
        painter.drawPolygon(QPolygonF([QPointF(-5, 0), QPointF(5, 0), QPointF(0, 8)]))

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._dragging = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._dragging:
            new_ms = x_to_ms(event.scenePos().x())
            self.set_position_ms(new_ms)
            self.seek_requested.emit(new_ms)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._dragging:
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)


class ClipItem(QGraphicsObject):
    """Draggable, trimmable representation of a ``Clip`` on the timeline."""

    move_committed = Signal(str, int, int)                 # clip_id, old_start_ms, new_start_ms
    trim_committed = Signal(
        str, int, int, int, int, int, int, str
    )  # id, old_in, old_out, old_tl, new_in, new_out, new_tl, trim_side
    transition_set = Signal(str, object, object)           # clip_id, before, after Transition
    context_menu_requested = Signal(str, QPointF)          # clip_id, scene_pos
    selected_changed = Signal(str, bool)                   # clip_id, is_selected
    pip_dialog_requested = Signal(str)                   # clip_id — PiP layout (OVERLAY track)

    def __init__(self, clip: Clip, panel: "TimelinePanel") -> None:
        super().__init__()
        self._clip = clip
        self._panel = panel
        self._trim_side: str | None = None
        self._trim_start_x: float = 0.0
        self._trim_start_in_ms: int = 0
        self._trim_start_out_ms: int = 0
        self._trim_start_timeline_ms: int = 0
        self._move_start_pos: QPointF = QPointF()
        self._move_old_timeline_ms: int = 0
        self._move_committed_flag = False
        self._trans_dragging = False
        self._trans_preview_ms: int | None = None

        self.setAcceptHoverEvents(True)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setZValue(10)
        self._sync_pos_from_model()

    @property
    def clip_id(self) -> str:
        return self._clip.id

    @property
    def clip(self) -> Clip:
        return self._clip

    def update_from_model(self, clip: Clip) -> None:
        self._clip = clip
        self.prepareGeometryChange()
        self._sync_pos_from_model()
        self.update()

    def _sync_pos_from_model(self) -> None:
        self.setPos(ms_to_x(self._clip.timeline_start_ms), track_y(self._clip.track_id))

    def _width_px(self) -> float:
        return max(4.0, self._clip.duration_ms * PX_PER_MS)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self._width_px(), TRACK_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        rect = self.boundingRect().adjusted(1, 2, -1, -2)
        accent = TRACK_COLORS.get(self._clip.track_id, QColor("#7C5CFF"))

        gradient = QLinearGradient(0, rect.top(), 0, rect.bottom())
        gradient.setColorAt(0.0, accent.lighter(120))
        gradient.setColorAt(1.0, accent.darker(140))

        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)

        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.fillPath(path, QBrush(gradient))

        outline = QPen(QColor("#FFFFFF") if self.isSelected() else accent.darker(160))
        outline.setWidthF(1.5 if self.isSelected() else 1.0)
        painter.setPen(outline)
        painter.drawPath(path)

        accent_bar = QRectF(rect.left(), rect.top(), 3, rect.height())
        painter.fillRect(accent_bar, QBrush(accent.lighter(140)))

        wd = self._clip.waveform_data
        if wd and len(wd) > 1:
            wf = rect.adjusted(8, 10, -8, -22)
            n = len(wd)
            step = max(1.0, wf.width() / max(1, n - 1))
            pen = QPen(QColor(10, 10, 15, 140))
            pen.setWidthF(1.0)
            painter.setPen(pen)
            mid = wf.center().y()
            half_h = max(2.0, (wf.height() * 0.45))
            for i, p in enumerate(wd):
                x = wf.left() + i * step
                h = half_h * min(1.0, float(p))
                painter.drawLine(
                    QPointF(x, mid - h),
                    QPointF(x, mid + h),
                )

        name = self._clip.name
        font = QFont()
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QPen(QColor("#0E0E12")))
        metrics = QFontMetrics(font)
        text_rect = rect.adjusted(10, 4, -10, -4)
        elided = metrics.elidedText(name, Qt.ElideMiddle, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignTop, elided)

        if self._clip.transition_out is not None or self._trans_dragging:
            tri_x = self._width_px() - TRIM_HANDLE_PX - TRANS_HANDLE_PX / 2
            tri = QPolygonF(
                [
                    QPointF(tri_x, rect.center().y() - 5),
                    QPointF(tri_x + 8, rect.center().y()),
                    QPointF(tri_x, rect.center().y() + 5),
                ]
            )
            painter.setBrush(QBrush(QColor("#FFE066")))
            painter.setPen(QPen(QColor("#B8860B")))
            painter.drawPolygon(tri)

        sub_font = QFont()
        sub_font.setPointSize(8)
        painter.setFont(sub_font)
        painter.setPen(QPen(QColor("#16161C")))
        secs = self._clip.duration_ms / 1000.0
        spd = self._clip.speed
        spd_txt = f"{spd:.2f}×" if abs(spd - 1.0) > 1e-3 else ""
        line = f"{secs:.2f}s" + (f"  ·  {spd_txt}" if spd_txt else "")
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignBottom, line)

    def hoverMoveEvent(self, event: QGraphicsSceneHoverEvent) -> None:
        x = event.pos().x()
        w = self._width_px()
        if x <= TRIM_HANDLE_PX or x >= w - TRIM_HANDLE_PX:
            if self._panel.ripple_edit_enabled():
                self.setCursor(QCursor(Qt.SizeHorCursor))
            elif self._panel.roll_edit_enabled():
                self.setCursor(QCursor(Qt.SizeBDiagCursor))
            else:
                self.setCursor(QCursor(Qt.SplitHCursor))
        elif w - TRIM_HANDLE_PX - TRANS_HANDLE_PX <= x < w - TRIM_HANDLE_PX:
            self.setCursor(QCursor(Qt.SizeHorCursor))
        else:
            self.setCursor(QCursor(Qt.SizeAllCursor))
        super().hoverMoveEvent(event)

    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if (
            event.button() == Qt.LeftButton
            and self._clip.track_id == TRACK_OVERLAY
        ):
            self.pip_dialog_requested.emit(self._clip.id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.RightButton:
            self.context_menu_requested.emit(self._clip.id, event.scenePos())
            event.accept()
            return

        if event.button() == Qt.LeftButton:
            x = event.pos().x()
            w = self._width_px()
            if x <= TRIM_HANDLE_PX:
                self._begin_trim("left", event)
                return
            if x >= w - TRIM_HANDLE_PX:
                self._begin_trim("right", event)
                return
            if w - TRIM_HANDLE_PX - TRANS_HANDLE_PX <= x < w - TRIM_HANDLE_PX:
                self._begin_transition_drag(event)
                return
            self._move_start_pos = self.pos()
            self._move_old_timeline_ms = self._clip.timeline_start_ms
            self._move_committed_flag = False

        super().mousePressEvent(event)

    def _begin_trim(self, side: str, event: QGraphicsSceneMouseEvent) -> None:
        self._trim_side = side
        self._trim_start_x = event.scenePos().x()
        self._trim_start_in_ms = self._clip.source_in_ms
        self._trim_start_out_ms = self._clip.source_out_ms
        self._trim_start_timeline_ms = self._clip.timeline_start_ms
        self.setFlag(QGraphicsItem.ItemIsMovable, False)
        event.accept()

    def _begin_transition_drag(self, event: QGraphicsSceneMouseEvent) -> None:
        self._trans_dragging = True
        self._trans_preview_ms = self._transition_duration_from_local_x(event.pos().x())
        self.setFlag(QGraphicsItem.ItemIsMovable, False)
        event.accept()

    def _transition_duration_from_local_x(self, local_x: float) -> int:
        w = self._width_px()
        inner_right = w - TRIM_HANDLE_PX
        dur = int((inner_right - local_x) / PX_PER_MS)
        return max(50, min(5000, dur))

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._trans_dragging:
            self._trans_preview_ms = self._transition_duration_from_local_x(event.pos().x())
            self.update()
            event.accept()
            return
        if self._trim_side is not None:
            self._apply_trim_preview(event.scenePos().x())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def _apply_trim_preview(self, scene_x: float) -> None:
        delta_ms = int(round((scene_x - self._trim_start_x) / PX_PER_MS))
        clip = self._clip
        max_out = clip.source_duration_ms or self._trim_start_out_ms

        self.prepareGeometryChange()
        if self._trim_side == "left":
            new_in = max(0, min(self._trim_start_in_ms + delta_ms, self._trim_start_out_ms - 50))
            in_delta = new_in - self._trim_start_in_ms
            clip.source_in_ms = new_in
            clip.timeline_start_ms = max(0, self._trim_start_timeline_ms + in_delta)
        else:
            new_out = max(self._trim_start_in_ms + 50, min(self._trim_start_out_ms + delta_ms, max_out))
            clip.source_out_ms = new_out
        self._sync_pos_from_model()
        self.update()

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._trans_dragging:
            self.setFlag(QGraphicsItem.ItemIsMovable, True)
            self._trans_dragging = False
            ms = self._trans_preview_ms or 500
            self._trans_preview_ms = None
            t = self._clip.transition_out
            before = copy.deepcopy(t)
            ttype = t.type if t is not None else TransitionType.FADE
            curve = t.curve if t is not None else "tri"
            after = Transition(type=ttype, duration_ms=ms, curve=curve)
            self.transition_set.emit(self._clip.id, before, after)
            self.update()
            event.accept()
            return

        if self._trim_side is not None:
            self.setFlag(QGraphicsItem.ItemIsMovable, True)
            self.trim_committed.emit(
                self._clip.id,
                self._trim_start_in_ms,
                self._trim_start_out_ms,
                self._trim_start_timeline_ms,
                self._clip.source_in_ms,
                self._clip.source_out_ms,
                self._clip.timeline_start_ms,
                self._trim_side or "right",
            )
            self._trim_side = None
            event.accept()
            return

        if self._move_committed_flag:
            new_start_ms = x_to_ms(self.pos().x())
            self.move_committed.emit(
                self._clip.id, self._move_old_timeline_ms, new_start_ms
            )
            self._move_committed_flag = False

        super().mouseReleaseEvent(event)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value):
        if change == QGraphicsItem.ItemPositionChange and self._trim_side is None:
            new_pos: QPointF = value
            clamped_y = track_y(self._clip.track_id)
            snapped_x = self._snap_x(new_pos.x())
            if abs(new_pos.x() - self._move_start_pos.x()) > 0.5:
                self._move_committed_flag = True
            return QPointF(max(LEFT_GUTTER, snapped_x), clamped_y)

        if change == QGraphicsItem.ItemSelectedChange:
            self.selected_changed.emit(self._clip.id, bool(value))

        return super().itemChange(change, value)

    def _snap_x(self, x: float) -> float:
        candidates: list[float] = []
        for clip in self._panel.iter_other_clips(self._clip.id):
            candidates.append(ms_to_x(clip.timeline_start_ms))
            candidates.append(ms_to_x(clip.timeline_end_ms) - self._width_px())
        candidates.append(ms_to_x(self._panel.playhead_ms()) - 0)
        candidates.append(ms_to_x(self._panel.playhead_ms()) - self._width_px())
        candidates.append(LEFT_GUTTER)

        best = x
        best_delta = float("inf")
        for c in candidates:
            d = abs(c - x)
            if d < best_delta and d <= SNAP_PX:
                best = c
                best_delta = d
        return best


class TextClipItem(QGraphicsObject):
    """Timeline block for a ``TextClip`` (Phase 7.1)."""

    move_committed = Signal(str, int)                    # id, new_start_ms
    trim_committed = Signal(str, int, int)               # id, start_ms, duration_ms
    context_menu_requested = Signal(str, QPointF)

    def __init__(self, text_clip: TextClip, panel: "TimelinePanel") -> None:
        super().__init__()
        self._tc = text_clip
        self._panel = panel
        self._trim_side: str | None = None
        self._trim_start_x: float = 0.0
        self._trim_start_tl: int = 0
        self._trim_start_dur: int = 0
        self._move_start_pos = QPointF()
        self._move_committed_flag = False

        self.setAcceptHoverEvents(True)
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setZValue(11)
        self._sync_pos_from_model()

    @property
    def clip_id(self) -> str:
        return self._tc.id

    @property
    def text_clip(self) -> TextClip:
        return self._tc

    def update_from_model(self, text_clip: TextClip) -> None:
        self._tc = text_clip
        self.prepareGeometryChange()
        self._sync_pos_from_model()
        self.update()

    def _sync_pos_from_model(self) -> None:
        self.setPos(ms_to_x(self._tc.timeline_start_ms), track_y(TRACK_TEXT))

    def _width_px(self) -> float:
        return max(4.0, self._tc.duration_ms * PX_PER_MS)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self._width_px(), TRACK_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        rect = self.boundingRect().adjusted(1, 2, -1, -2)
        accent = TRACK_COLORS[TRACK_TEXT]

        gradient = QLinearGradient(0, rect.top(), 0, rect.bottom())
        gradient.setColorAt(0.0, accent.lighter(115))
        gradient.setColorAt(1.0, accent.darker(150))

        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)

        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.fillPath(path, QBrush(gradient))

        outline = QPen(QColor("#FFFFFF") if self.isSelected() else accent.darker(160))
        outline.setWidthF(1.5 if self.isSelected() else 1.0)
        painter.setPen(outline)
        painter.drawPath(path)

        font = QFont()
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QPen(QColor("#0E0E12")))
        metrics = QFontMetrics(font)
        text_rect = rect.adjusted(10, 4, -10, -4)
        label = self._tc.text.replace("\n", " ") or "Text"
        elided = metrics.elidedText(label, Qt.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignTop, elided)

        sub = QFont()
        sub.setPointSize(8)
        painter.setFont(sub)
        painter.setPen(QPen(QColor("#16161C")))
        painter.drawText(
            text_rect,
            Qt.AlignLeft | Qt.AlignBottom,
            f"{self._tc.duration_ms / 1000.0:.2f}s · {self._tc.animation.kind}",
        )

    def hoverMoveEvent(self, event: QGraphicsSceneHoverEvent) -> None:
        x = event.pos().x()
        w = self._width_px()
        if x <= TRIM_HANDLE_PX or x >= w - TRIM_HANDLE_PX:
            self.setCursor(QCursor(Qt.SplitHCursor))
        else:
            self.setCursor(QCursor(Qt.SizeAllCursor))
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.RightButton:
            self.context_menu_requested.emit(self._tc.id, event.scenePos())
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            x = event.pos().x()
            w = self._width_px()
            if x <= TRIM_HANDLE_PX:
                self._begin_trim("left", event)
                return
            if x >= w - TRIM_HANDLE_PX:
                self._begin_trim("right", event)
                return
            self._move_start_pos = self.pos()
            self._move_committed_flag = False
        super().mousePressEvent(event)

    def _begin_trim(self, side: str, event: QGraphicsSceneMouseEvent) -> None:
        self._trim_side = side
        self._trim_start_x = event.scenePos().x()
        self._trim_start_tl = self._tc.timeline_start_ms
        self._trim_start_dur = self._tc.duration_ms
        self.setFlag(QGraphicsItem.ItemIsMovable, False)
        event.accept()

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._trim_side is not None:
            self._apply_trim_preview(event.scenePos().x())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def _apply_trim_preview(self, scene_x: float) -> None:
        delta_ms = int(round((scene_x - self._trim_start_x) / PX_PER_MS))
        self.prepareGeometryChange()
        if self._trim_side == "left":
            new_tl = max(0, self._trim_start_tl + delta_ms)
            new_dur = self._trim_start_dur - (new_tl - self._trim_start_tl)
            if new_dur < 200:
                new_dur = 200
                new_tl = self._trim_start_tl + self._trim_start_dur - new_dur
            self._tc.timeline_start_ms = new_tl
            self._tc.duration_ms = new_dur
        else:
            self._tc.duration_ms = max(200, self._trim_start_dur + delta_ms)
        self._sync_pos_from_model()
        self.update()

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._trim_side is not None:
            self.setFlag(QGraphicsItem.ItemIsMovable, True)
            self.trim_committed.emit(
                self._tc.id, self._tc.timeline_start_ms, self._tc.duration_ms
            )
            self._trim_side = None
            event.accept()
            return
        if self._move_committed_flag:
            self.move_committed.emit(self._tc.id, x_to_ms(self.pos().x()))
            self._move_committed_flag = False
        super().mouseReleaseEvent(event)

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value):
        if change == QGraphicsItem.ItemPositionChange and self._trim_side is None:
            new_pos: QPointF = value
            clamped_y = track_y(TRACK_TEXT)
            snapped_x = self._snap_x(new_pos.x())
            if abs(new_pos.x() - self._move_start_pos.x()) > 0.5:
                self._move_committed_flag = True
            return QPointF(max(LEFT_GUTTER, snapped_x), clamped_y)
        return super().itemChange(change, value)

    def _snap_x(self, x: float) -> float:
        candidates: list[float] = []
        for tc in self._panel.iter_other_text_clips(self._tc.id):
            candidates.append(ms_to_x(tc.timeline_start_ms))
            candidates.append(ms_to_x(tc.timeline_end_ms) - self._width_px())
        candidates.append(ms_to_x(self._panel.playhead_ms()))
        candidates.append(ms_to_x(self._panel.playhead_ms()) - self._width_px())
        candidates.append(LEFT_GUTTER)
        best = x
        best_delta = float("inf")
        for c in candidates:
            d = abs(c - x)
            if d < best_delta and d <= SNAP_PX:
                best = c
                best_delta = d
        return best
