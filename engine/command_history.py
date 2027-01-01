"""Undo / redo stack (Phase 8.5) — command pattern over ``ProjectModel``."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QObject, Signal

from engine.project import (
    ChromaKeySettings,
    Clip,
    ColorSettings,
    PipSettings,
    StickerSettings,
)
from engine.text_clip import TextClip
from engine.transitions import Transition

if TYPE_CHECKING:
    from engine.project import ProjectModel


def _restore_clip_fields(target: Clip, src: Clip) -> None:
    target.source_path = src.source_path
    target.source_in_ms = src.source_in_ms
    target.source_out_ms = src.source_out_ms
    target.timeline_start_ms = src.timeline_start_ms
    target.track_id = src.track_id
    target.source_duration_ms = src.source_duration_ms
    target.source_fps = src.source_fps
    target.audio_offset_ms = src.audio_offset_ms
    if src.waveform_data is not None:
        target.waveform_data = list(src.waveform_data)
    else:
        target.waveform_data = None
    target.transition_out = copy.deepcopy(src.transition_out)
    target.speed = src.speed
    target.keyframe_tracks = copy.deepcopy(src.keyframe_tracks)
    target.color_settings = copy.deepcopy(src.color_settings)
    target.effects = list(src.effects)
    target.chroma_key_settings = copy.deepcopy(src.chroma_key_settings)
    target.pip_settings = copy.deepcopy(src.pip_settings)
    target.sticker_settings = copy.deepcopy(src.sticker_settings)


class Command(Protocol):
    def undo(self, project: ProjectModel) -> None: ...
    def redo(self, project: ProjectModel) -> None: ...


@dataclass
class MacroCommand:
    children: tuple[Command, ...]

    def undo(self, project: ProjectModel) -> None:
        for c in reversed(self.children):
            c.undo(project)

    def redo(self, project: ProjectModel) -> None:
        for c in self.children:
            c.redo(project)


@dataclass
class AddClipCommand:
    clip: Clip

    def undo(self, project: ProjectModel) -> None:
        project.remove_clip(self.clip.id)

    def redo(self, project: ProjectModel) -> None:
        project.insert_clip(copy.deepcopy(self.clip))


@dataclass
class RemoveClipCommand:
    clip: Clip

    def undo(self, project: ProjectModel) -> None:
        project.insert_clip(copy.deepcopy(self.clip))

    def redo(self, project: ProjectModel) -> None:
        project.remove_clip(self.clip.id)


@dataclass
class RemoveTextClipCommand:
    clip: TextClip

    def undo(self, project: ProjectModel) -> None:
        project.insert_text_clip(copy.deepcopy(self.clip))

    def redo(self, project: ProjectModel) -> None:
        project.remove_text_clip(self.clip.id)


@dataclass
class AddTextClipCommand:
    clip: TextClip

    def undo(self, project: ProjectModel) -> None:
        project.remove_text_clip(self.clip.id)

    def redo(self, project: ProjectModel) -> None:
        project.insert_text_clip(copy.deepcopy(self.clip))


@dataclass
class MoveClipCommand:
    clip_id: str
    old_start_ms: int
    new_start_ms: int

    def undo(self, project: ProjectModel) -> None:
        project.move_clip(self.clip_id, self.old_start_ms)

    def redo(self, project: ProjectModel) -> None:
        project.move_clip(self.clip_id, self.new_start_ms)


@dataclass
class TrimClipCommand:
    clip_id: str
    old_in_ms: int
    old_out_ms: int
    old_timeline_start_ms: int
    new_in_ms: int
    new_out_ms: int
    new_timeline_start_ms: int

    def undo(self, project: ProjectModel) -> None:
        project.trim_clip(
            self.clip_id,
            self.old_in_ms,
            self.old_out_ms,
            self.old_timeline_start_ms,
        )

    def redo(self, project: ProjectModel) -> None:
        project.trim_clip(
            self.clip_id,
            self.new_in_ms,
            self.new_out_ms,
            self.new_timeline_start_ms,
        )


@dataclass
class SplitClipCommand:
    left_id: str
    right_id: str
    left_before: Clip
    split_timeline_ms: int

    def undo(self, project: ProjectModel) -> None:
        project.remove_clip(self.right_id)
        left = project.get_clip(self.left_id)
        if left is None:
            return
        _restore_clip_fields(left, self.left_before)
        project.clip_updated.emit(left)
        project.duration_changed.emit(project.duration_ms)

    def redo(self, project: ProjectModel) -> None:
        project.split_clip_at(
            self.left_id,
            self.split_timeline_ms,
            right_clip_id=self.right_id,
        )


@dataclass
class SetColorSettingsCommand:
    clip_id: str
    before: ColorSettings
    after: ColorSettings

    def undo(self, project: ProjectModel) -> None:
        project.set_clip_color_settings(self.clip_id, copy.deepcopy(self.before))

    def redo(self, project: ProjectModel) -> None:
        project.set_clip_color_settings(self.clip_id, copy.deepcopy(self.after))


@dataclass
class SetTransitionCommand:
    clip_id: str
    before: Transition | None
    after: Transition | None

    def undo(self, project: ProjectModel) -> None:
        project.set_clip_transition(self.clip_id, copy.deepcopy(self.before))

    def redo(self, project: ProjectModel) -> None:
        project.set_clip_transition(self.clip_id, copy.deepcopy(self.after))


@dataclass
class SetEffectsCommand:
    clip_id: str
    before: list[str]
    after: list[str]

    def undo(self, project: ProjectModel) -> None:
        project.set_clip_effects(self.clip_id, list(self.before))

    def redo(self, project: ProjectModel) -> None:
        project.set_clip_effects(self.clip_id, list(self.after))


@dataclass
class SetChromaKeyCommand:
    clip_id: str
    before: ChromaKeySettings
    after: ChromaKeySettings

    def undo(self, project: ProjectModel) -> None:
        project.set_clip_chroma_key_settings(self.clip_id, copy.deepcopy(self.before))

    def redo(self, project: ProjectModel) -> None:
        project.set_clip_chroma_key_settings(self.clip_id, copy.deepcopy(self.after))


@dataclass
class SetPipSettingsCommand:
    clip_id: str
    before: PipSettings
    after: PipSettings

    def undo(self, project: ProjectModel) -> None:
        project.set_clip_pip_settings(self.clip_id, copy.deepcopy(self.before))

    def redo(self, project: ProjectModel) -> None:
        project.set_clip_pip_settings(self.clip_id, copy.deepcopy(self.after))


@dataclass
class SetStickerSettingsCommand:
    clip_id: str
    before: StickerSettings
    after: StickerSettings

    def undo(self, project: ProjectModel) -> None:
        project.set_clip_sticker_settings(self.clip_id, copy.deepcopy(self.before))

    def redo(self, project: ProjectModel) -> None:
        project.set_clip_sticker_settings(self.clip_id, copy.deepcopy(self.after))


@dataclass
class SetAudioOffsetCommand:
    clip_id: str
    before_ms: int
    after_ms: int

    def undo(self, project: ProjectModel) -> None:
        project.set_clip_audio_offset_ms(self.clip_id, self.before_ms)

    def redo(self, project: ProjectModel) -> None:
        project.set_clip_audio_offset_ms(self.clip_id, self.after_ms)


@dataclass
class SetFaceFocusCommand:
    """Phase 13.1 — cache Gemini face track for vertical export."""

    clip_id: str
    before: tuple[float | None, float | None]
    after: tuple[float | None, float | None]

    def undo(self, project: ProjectModel) -> None:
        b = self.before
        project.set_clip_face_focus(self.clip_id, b[0], b[1])

    def redo(self, project: ProjectModel) -> None:
        a = self.after
        project.set_clip_face_focus(self.clip_id, a[0], a[1])


class CommandHistory(QObject):
    """Stacks commands; ``push`` records an edit already applied to ``project``."""

    can_undo_changed = Signal(bool)
    can_redo_changed = Signal(bool)

    def __init__(
        self,
        project: ProjectModel,
        parent: QObject | None = None,
        *,
        max_stack: int = 200,
    ) -> None:
        super().__init__(parent)
        self._project = project
        self._max_stack = max_stack
        self._undo_stack: list[Command] = []
        self._redo_stack: list[Command] = []
        self._suppress = False

    def set_project(self, project: ProjectModel) -> None:
        self._project = project
        self.clear()

    def clear(self) -> None:
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._emit_can()

    def push(self, cmd: Command) -> None:
        if self._suppress:
            return
        if isinstance(cmd, SetColorSettingsCommand) and self._undo_stack:
            top = self._undo_stack[-1]
            if isinstance(top, SetColorSettingsCommand) and top.clip_id == cmd.clip_id:
                merged = SetColorSettingsCommand(cmd.clip_id, top.before, cmd.after)
                self._undo_stack[-1] = merged
                self._redo_stack.clear()
                self._emit_can()
                return
        self._undo_stack.append(cmd)
        self._redo_stack.clear()
        if len(self._undo_stack) > self._max_stack:
            self._undo_stack.pop(0)
        self._emit_can()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._suppress = True
        try:
            cmd = self._undo_stack.pop()
            cmd.undo(self._project)
            self._redo_stack.append(cmd)
        finally:
            self._suppress = False
        self._emit_can()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        self._suppress = True
        try:
            cmd = self._redo_stack.pop()
            cmd.redo(self._project)
            self._undo_stack.append(cmd)
        finally:
            self._suppress = False
        self._emit_can()

    def _emit_can(self) -> None:
        self.can_undo_changed.emit(len(self._undo_stack) > 0)
        self.can_redo_changed.emit(len(self._redo_stack) > 0)
