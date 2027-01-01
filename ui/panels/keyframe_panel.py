"""Keyframe editor: opacity and zoom tracks (Phase 5.4)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from engine.keyframe import PROP_OPACITY, PROP_ZOOM, Keyframe, KeyframeTrack
from engine.project import TRACK_VIDEO, Clip, ProjectModel

from ._common import PanelFrame


class KeyframeStrip(QWidget):
    """Horizontal 0…source-span strip with diamond keyframes."""

    selection_changed = Signal(object)
    add_at_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(72)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._span_ms: int = 1000
        self._keyframes: list[Keyframe] = []
        self._selected: int | None = None

    def set_data(self, span_ms: int, keyframes: list[Keyframe]) -> None:
        self._span_ms = max(1, int(span_ms))
        self._keyframes = sorted(keyframes, key=lambda k: (k.time_ms, k.value))
        self._selected = None
        self.selection_changed.emit(None)
        self.update()

    def keyframes(self) -> list[Keyframe]:
        return list(self._keyframes)

    def selected_index(self) -> int | None:
        return self._selected

    def add_at(self, time_ms: int, value: float) -> None:
        t = max(0, min(self._span_ms, int(time_ms)))
        self._keyframes.append(Keyframe(time_ms=t, value=float(value)))
        self._keyframes.sort(key=lambda k: (k.time_ms, k.value))
        self.update()

    def set_selected_value(self, value: float) -> None:
        if self._selected is None or not (0 <= self._selected < len(self._keyframes)):
            return
        k = self._keyframes[self._selected]
        self._keyframes[self._selected] = Keyframe(time_ms=k.time_ms, value=float(value))
        self.update()

    def delete_selected(self) -> bool:
        if self._selected is None or not (0 <= self._selected < len(self._keyframes)):
            return False
        del self._keyframes[self._selected]
        self._selected = None
        self.selection_changed.emit(None)
        self.update()
        return True

    def _x_for_time(self, time_ms: int, w: float) -> float:
        return 8 + (w - 16) * (time_ms / float(self._span_ms))

    def _time_for_x(self, x: float, w: float) -> int:
        inner = max(1.0, w - 16)
        t = (x - 8) / inner * self._span_ms
        return int(round(max(0, min(self._span_ms, t))))

    def _hit_index(self, pos: QPointF) -> int | None:
        w = float(self.width())
        h = float(self.height())
        for i, k in enumerate(self._keyframes):
            cx = self._x_for_time(k.time_ms, w)
            cy = h * 0.55
            if (pos.x() - cx) ** 2 + (pos.y() - cy) ** 2 <= 12 ** 2:
                return i
        return None

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        w, h = float(self.width()), float(self.height())
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#12121A"))

        pen_axis = QPen(QColor("#3A3A48"))
        p.setPen(pen_axis)
        mid_y = h * 0.55
        p.drawLine(8, int(mid_y), int(w - 8), int(mid_y))

        if len(self._keyframes) >= 2:
            pen_line = QPen(QColor("#7C5CFF"))
            pen_line.setWidthF(2)
            p.setPen(pen_line)
            for a, b in zip(self._keyframes, self._keyframes[1:]):
                p.drawLine(
                    int(self._x_for_time(a.time_ms, w)),
                    int(mid_y),
                    int(self._x_for_time(b.time_ms, w)),
                    int(mid_y),
                )
        elif len(self._keyframes) == 1:
            pen_line = QPen(QColor("#7C5CFF"))
            pen_line.setWidthF(2)
            p.setPen(pen_line)
            x0 = int(self._x_for_time(self._keyframes[0].time_ms, w))
            p.drawLine(x0, int(mid_y), int(self._x_for_time(self._span_ms, w)), int(mid_y))

        for i, k in enumerate(self._keyframes):
            cx = self._x_for_time(k.time_ms, w)
            cy = mid_y
            selected = i == self._selected
            col = QColor("#FFE066") if selected else QColor("#5EE6D0")
            p.setBrush(QBrush(col))
            p.setPen(QPen(QColor("#0E0E12")))
            d = 10.0
            poly = QPolygonF(
                [
                    QPointF(cx, cy - d),
                    QPointF(cx + d * 0.55, cy),
                    QPointF(cx, cy + d),
                    QPointF(cx - d * 0.55, cy),
                ]
            )
            p.drawPolygon(poly)

        p.setPen(QPen(QColor("#9A9AA8")))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(
            QRectF(8, h - 18, w - 16, 16),
            Qt.AlignLeft | Qt.AlignBottom,
            f"0 — {self._span_ms} ms (source trim); double-click empty to add",
        )

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        idx = self._hit_index(event.position())
        if idx is not None:
            self._selected = idx
            self.selection_changed.emit(idx)
        else:
            self._selected = None
            self.selection_changed.emit(None)
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        if self._hit_index(event.position()) is not None:
            return
        t = self._time_for_x(float(event.position().x()), float(self.width()))
        self.add_at_requested.emit(t)


class KeyframePanel(PanelFrame):
    """Edit keyframes for the selected timeline clip (video track)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            title="Keyframes",
            subtitle="Source-time (trim-relative). Used in single-clip export & merged single-clip.",
            parent=parent,
        )
        self._project: ProjectModel | None = None
        self._clip_id: str | None = None

        row = QHBoxLayout()
        row.addWidget(QLabel("Property"))
        self._prop = QComboBox()
        self._prop.addItem("Opacity", PROP_OPACITY)
        self._prop.addItem("Zoom", PROP_ZOOM)
        self._prop.currentIndexChanged.connect(self._on_property_changed)
        row.addWidget(self._prop, stretch=1)
        self.body.addLayout(row)

        val_row = QHBoxLayout()
        val_row.addWidget(QLabel("Value"))
        self._value = QDoubleSpinBox()
        self._value.setDecimals(3)
        self._value.setRange(0.0, 4.0)
        self._value.setValue(1.0)
        self._value.valueChanged.connect(self._on_value_edited)
        val_row.addWidget(self._value)
        self._btn_add_playhead = QPushButton("Add at playhead")
        self._btn_add_playhead.clicked.connect(self._on_add_playhead)
        val_row.addWidget(self._btn_add_playhead)
        self._btn_del = QPushButton("Delete selected")
        self._btn_del.clicked.connect(self._on_delete)
        val_row.addWidget(self._btn_del)
        self.body.addLayout(val_row)

        self._strip = KeyframeStrip(self)
        self._strip.selection_changed.connect(self._on_strip_selection)
        self._strip.add_at_requested.connect(self._on_add_at_time)
        self.body.addWidget(self._strip)

        self._hint = QLabel("")
        self._hint.setObjectName("PanelSubtitle")
        self._hint.setWordWrap(True)
        self.body.addWidget(self._hint)

        self._apply_prop_ranges()
        self.setEnabled(False)

    def bind_project(self, project: ProjectModel) -> None:
        self._project = project
        project.clip_updated.connect(self._on_clip_updated)
        project.clip_removed.connect(self._on_clip_removed)

    def set_clip_id(self, clip_id: str | None) -> None:
        self._clip_id = clip_id
        self._reload_from_model()

    def _clip(self) -> Clip | None:
        if self._project is None or self._clip_id is None:
            return None
        return self._project.get_clip(self._clip_id)

    def _on_clip_updated(self, clip: Clip) -> None:
        if clip.id == self._clip_id:
            self._reload_from_model()

    def _on_clip_removed(self, clip_id: str) -> None:
        if clip_id == self._clip_id:
            self.set_clip_id(None)

    def _prop_id(self) -> str:
        return self._prop.currentData()

    def _apply_prop_ranges(self) -> None:
        pid = self._prop_id()
        self._value.blockSignals(True)
        if pid == PROP_OPACITY:
            self._value.setRange(0.0, 1.0)
            self._value.setSingleStep(0.05)
            self._value.setValue(1.0)
        else:
            self._value.setRange(1.0, 4.0)
            self._value.setSingleStep(0.05)
            self._value.setValue(1.0)
        self._value.blockSignals(False)

    def _on_property_changed(self, _i: int) -> None:
        self._apply_prop_ranges()
        self._reload_strip_only()

    def _reload_from_model(self) -> None:
        clip = self._clip()
        if clip is None:
            self.setEnabled(False)
            self._hint.setText("Select a video clip on the timeline.")
            self._strip.set_data(1000, [])
            return
        if clip.track_id != TRACK_VIDEO:
            self.setEnabled(False)
            self._hint.setText("Keyframes apply to video clips in export.")
            self._strip.set_data(max(1, clip.source_span_ms), [])
            return

        self.setEnabled(True)
        self._hint.setText(
            f"Editing «{clip.name}». Opacity multiplies luma/chroma; zoom uses center zoompan."
        )
        span = max(1, clip.source_span_ms)
        tr = clip.keyframe_tracks.get(self._prop_id(), KeyframeTrack())
        self._strip.set_data(span, list(tr.keyframes))

    def _reload_strip_only(self) -> None:
        clip = self._clip()
        if clip is None or clip.track_id != TRACK_VIDEO:
            return
        span = max(1, clip.source_span_ms)
        tr = clip.keyframe_tracks.get(self._prop_id(), KeyframeTrack())
        self._strip.set_data(span, list(tr.keyframes))

    def _commit_strip(self) -> None:
        clip = self._clip()
        if self._project is None or clip is None or clip.track_id != TRACK_VIDEO:
            return
        kfs = tuple(self._strip.keyframes())
        self._project.set_clip_keyframe_track(
            clip.id,
            self._prop_id(),
            KeyframeTrack(kfs),
        )

    def _source_ms_at_playhead(self, clip: Clip) -> int:
        if self._project is None:
            return clip.source_in_ms
        t = self._project.position_ms
        if not clip.contains_timeline_ms(t):
            return clip.source_in_ms
        return clip.source_ms_at_timeline(t)

    def _on_add_playhead(self) -> None:
        clip = self._clip()
        if clip is None or self._project is None:
            return
        src = self._source_ms_at_playhead(clip)
        off = max(0, min(clip.source_span_ms, src - clip.source_in_ms))
        self._strip.add_at(off, self._value.value())
        self._commit_strip()

    def _on_add_at_time(self, t_off: int) -> None:
        self._strip.add_at(t_off, self._value.value())
        self._commit_strip()

    def _on_delete(self) -> None:
        if self._strip.delete_selected():
            self._commit_strip()

    def _on_strip_selection(self, idx: object) -> None:
        if idx is None:
            return
        kfs = self._strip.keyframes()
        if isinstance(idx, int) and 0 <= idx < len(kfs):
            self._value.blockSignals(True)
            self._value.setValue(kfs[idx].value)
            self._value.blockSignals(False)

    def _on_value_edited(self, _v: float) -> None:
        if self._strip.selected_index() is not None:
            self._strip.set_selected_value(self._value.value())
            self._commit_strip()
