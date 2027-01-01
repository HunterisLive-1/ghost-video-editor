"""Single-source-of-truth project model.

The timeline panel and preview engine both observe one ``ProjectModel``. All
edits are logical mutations to the model; FFmpeg only runs when the user
explicitly exports. That keeps editing instant and matches how every real
NLE works.
"""

from __future__ import annotations

import uuid
import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from PySide6.QtCore import QObject, Signal

from engine.keyframe import KeyframeTrack
from engine.text_clip import TextAnimation, TextClip
from engine.transitions import Transition
from utils.logger import log

TRACK_VIDEO = "video"
TRACK_OVERLAY = "overlay"
TRACK_TEXT = "text"
TRACK_AUDIO = "audio"
TRACK_SUBS = "subs"
TRACK_IDS = (TRACK_VIDEO, TRACK_OVERLAY, TRACK_TEXT, TRACK_AUDIO, TRACK_SUBS)

_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
_AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg"}
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
SUPPORTED_EXTS = _VIDEO_EXTS | _AUDIO_EXTS | _IMAGE_EXTS

# Binary autosave in ``engine.project_io`` (``pickle`` of ``_Project``); bump if snapshot shape changes.
PROJECT_SNAPSHOT_VERSION: int = 1


def guess_track_for(path: Path) -> str:
    """Pick a sensible default lane for a media file."""
    ext = path.suffix.lower()
    if ext in _AUDIO_EXTS:
        return TRACK_AUDIO
    if ext in (".gif", ".webp"):
        return TRACK_OVERLAY
    return TRACK_VIDEO


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTS


@dataclass
class ColorSettings:
    """FFmpeg ``eq`` / ``hue`` / ``lut3d`` (Phase 6.1). ``lut_id`` matches ``assets/luts/manifest.json``."""

    brightness: float = 0.0
    contrast: float = 1.0
    saturation: float = 1.0
    hue_degrees: float = 0.0
    lut_id: str | None = None

    def is_default(self) -> bool:
        return (
            abs(self.brightness) < 1e-6
            and abs(self.contrast - 1.0) < 1e-6
            and abs(self.saturation - 1.0) < 1e-6
            and abs(self.hue_degrees) < 1e-3
            and self.lut_id is None
        )


@dataclass
class PipSettings:
    """PiP layout for clips on ``TRACK_OVERLAY`` (Phase 6.4)."""

    anchor: str = "br"  # tl, tr, bl, br
    scale: float = 0.28  # PiP width as fraction of main frame width
    margin: int = 16
    ken_burns: bool = False


@dataclass
class StickerSettings:
    """GIF/WebP on OVERLAY: loop animation for the full overlap window in export (Phase 7.4)."""

    loop: bool = True


class ChromaKeySettings:
    """FFmpeg ``chromakey`` (Phase 6.3). ``key_hex`` is six hex digits ``RRGGBB`` (screen / key color)."""

    enabled: bool = False
    key_hex: str = "00ff00"
    similarity: float = 0.12
    blend: float = 0.06

    def is_default(self) -> bool:
        return not self.enabled


@dataclass
class TrackSettings:
    volume: float = 1.0  # 0.0 to 2.0 linear gain
    pan: float = 0.0  # -1.0 (L) to 1.0 (R)
    muted: bool = False
    solo: bool = False
    # Phase 10 — export-time audio (FFmpeg afftdn / EQ / loudnorm)
    noise_reduce: bool = False
    noise_strength: float = 50.0  # 0–100 → afftdn noise floor
    eq_bass_db: float = 0.0  # roughly 100 Hz
    eq_mid_db: float = 0.0  # ~1 kHz
    eq_treble_db: float = 0.0  # ~10 kHz
    loudnorm: bool = False  # EBU R128 single-pass linear
    # Phase 10.1 — sidechain-compress AUX (music) against video bus (dialogue) on merge
    duck_against_video: bool = False
    duck_threshold: float = 0.04  # sidechain level (0..1)
    duck_ratio: float = 4.0
    duck_attack_ms: int = 50
    duck_release_ms: int = 300


@dataclass
class Clip:
    id: str
    source_path: Path
    source_in_ms: int
    source_out_ms: int
    timeline_start_ms: int
    track_id: str
    source_duration_ms: int = 0
    source_fps: float | None = None
    # Phase 9.2: export-time audio vs video (ms). + = L-cut delay, − = J-cut style pull.
    audio_offset_ms: int = 0
    # Phase 9.4: cached peak array for timeline waveform (0..1), optional.
    waveform_data: list[float] | None = field(default=None)
    # When set, merged export uses xfade with the next adjacent clip on this track.
    transition_out: Transition | None = None
    # Playback rate for timeline + preview (1.0 = normal). Baked exports reset to 1.0.
    speed: float = 1.0
    # Phase 5.4: property name → keyframe track (`engine.keyframe.PROP_*`).
    keyframe_tracks: dict[str, KeyframeTrack] = field(default_factory=dict)
    color_settings: ColorSettings = field(default_factory=ColorSettings)
    # Phase 6.2: ordered ``engine.effects.EFFECTS`` ids applied on export.
    effects: list[str] = field(default_factory=list)
    chroma_key_settings: ChromaKeySettings = field(default_factory=ChromaKeySettings)
    pip_settings: PipSettings = field(default_factory=PipSettings)
    sticker_settings: StickerSettings = field(default_factory=StickerSettings)
    #: Phase 13.1 — median face center (0..1) for vertical (`9:16`) export crop; ``None`` = center.
    face_focus_x: float | None = None
    face_focus_y: float | None = None

    @property
    def source_span_ms(self) -> int:
        return max(0, self.source_out_ms - self.source_in_ms)

    @property
    def duration_ms(self) -> int:
        """Timeline length in ms (source span / |speed|)."""
        span = self.source_span_ms
        if span <= 0:
            return 0
        s = abs(self.speed)
        if s < 1e-9:
            s = 1.0
        return max(0, int(span / s))

    @property
    def timeline_end_ms(self) -> int:
        return self.timeline_start_ms + self.duration_ms

    @property
    def name(self) -> str:
        return self.source_path.name

    def contains_timeline_ms(self, t: int) -> bool:
        return self.timeline_start_ms <= t < self.timeline_end_ms

    def source_ms_at_timeline(self, timeline_ms: int) -> int:
        t_rel = timeline_ms - self.timeline_start_ms
        if t_rel < 0:
            return self.source_in_ms
        s = self.speed
        if abs(s) < 1e-9:
            s = 1.0
        if s > 0:
            src = self.source_in_ms + t_rel * s
        else:
            abs_s = abs(s)
            src = self.source_out_ms - t_rel * abs_s
        lo, hi = self.source_in_ms, max(self.source_in_ms, self.source_out_ms - 1)
        return int(max(lo, min(hi, src)))


@dataclass
class _Project:
    clips: dict[str, Clip] = field(default_factory=dict)
    text_clips: dict[str, TextClip] = field(default_factory=dict)
    position_ms: int = 0
    track_settings: dict[str, TrackSettings] = field(default_factory=dict)
    # Phase 10.2 — absolute timeline times (ms) for optional beat lines
    beat_markers_ms: list[int] = field(default_factory=list)
    # Phase 11.3 — optional video clip whose look is the color-match reference
    color_reference_clip_id: str | None = None


class ProjectModel(QObject):
    """Observable project state."""

    clip_added = Signal(object)          # Clip
    clip_updated = Signal(object)        # Clip
    clip_removed = Signal(str)           # clip_id
    text_clip_added = Signal(object)     # TextClip
    text_clip_updated = Signal(object)   # TextClip
    text_clip_removed = Signal(str)      # text_clip_id
    position_changed = Signal(int)       # ms
    duration_changed = Signal(int)       # ms
    track_settings_changed = Signal(str)  # track_id
    beat_markers_changed = Signal(object)  # list[int] (copy)
    color_reference_changed = Signal(object)  # str | None — reference clip id

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._state = _Project()
        self.ripple_mode: bool = False
        self.roll_mode: bool = False
        self._state.track_settings = {
            TRACK_VIDEO: TrackSettings(),
            TRACK_OVERLAY: TrackSettings(),
            TRACK_TEXT: TrackSettings(),
            TRACK_AUDIO: TrackSettings(),
            TRACK_SUBS: TrackSettings(),
        }

    def get_track_settings(self, track_id: str) -> TrackSettings:
        return self._state.track_settings.get(track_id, TrackSettings())

    def set_track_settings(self, track_id: str, settings: TrackSettings) -> None:
        if track_id not in TRACK_IDS:
            return
        self._state.track_settings[track_id] = settings
        self.track_settings_changed.emit(track_id)

    def get_beat_markers(self) -> list[int]:
        return list(self._state.beat_markers_ms)

    def set_beat_markers(self, times_ms: Iterable[int]) -> None:
        self._state.beat_markers_ms = sorted({max(0, int(t)) for t in times_ms})
        self.beat_markers_changed.emit(list(self._state.beat_markers_ms))

    def clear_beat_markers(self) -> None:
        self._state.beat_markers_ms = []
        self.beat_markers_changed.emit([])

    def get_color_reference_clip_id(self) -> str | None:
        return self._state.color_reference_clip_id

    def set_color_reference_clip_id(self, clip_id: str | None) -> None:
        if clip_id is not None and clip_id not in self._state.clips:
            return
        if self._state.color_reference_clip_id == clip_id:
            return
        self._state.color_reference_clip_id = clip_id
        self.color_reference_changed.emit(clip_id)

    def track_settings_snapshot(self) -> tuple[tuple[str, TrackSettings], ...]:
        """Immutable copy for export workers."""
        return tuple((tid, copy.deepcopy(self._state.track_settings[tid])) for tid in TRACK_IDS)

    def any_track_solo(self) -> bool:
        v = self._state.track_settings.get(TRACK_VIDEO)
        a = self._state.track_settings.get(TRACK_AUDIO)
        return bool(v and v.solo) or bool(a and a.solo)

    @property
    def clips(self) -> list[Clip]:
        return list(self._state.clips.values())

    def clips_on_track(self, track_id: str) -> list[Clip]:
        return [c for c in self._state.clips.values() if c.track_id == track_id]

    def get_clip(self, clip_id: str) -> Clip | None:
        return self._state.clips.get(clip_id)

    def next_adjacent_on_track(self, clip_id: str) -> Clip | None:
        """Clip that starts exactly where ``clip_id`` ends on the same track, if any."""
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return None
        end = clip.timeline_end_ms
        found: Clip | None = None
        for c in self.clips_on_track(clip.track_id):
            if c.id == clip_id:
                continue
            if c.timeline_start_ms != end:
                continue
            if found is None or c.timeline_start_ms < found.timeline_start_ms:
                found = c
        return found

    def previous_adjacent_on_track(self, clip_id: str) -> Clip | None:
        """Clip on the same track that ends exactly where ``clip_id`` starts, if any."""
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return None
        start = clip.timeline_start_ms
        found: Clip | None = None
        for c in self.clips_on_track(clip.track_id):
            if c.id == clip_id:
                continue
            if c.timeline_end_ms != start:
                continue
            if found is None or c.timeline_start_ms < found.timeline_start_ms:
                found = c
        return found

    def set_clip_transition(self, clip_id: str, transition: Transition | None) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.transition_out = transition
        self.clip_updated.emit(clip)
        self.duration_changed.emit(self.duration_ms)

    @property
    def position_ms(self) -> int:
        return self._state.position_ms

    @property
    def duration_ms(self) -> int:
        ends: list[int] = [c.timeline_end_ms for c in self._state.clips.values()]
        ends.extend(t.timeline_end_ms for t in self._state.text_clips.values())
        if not ends:
            return 0
        return max(ends)

    def set_position(self, ms: int) -> None:
        ms = max(0, int(ms))
        if ms == self._state.position_ms:
            return
        self._state.position_ms = ms
        self.position_changed.emit(ms)

    def add_clip(
        self,
        source_path: Path,
        track_id: str,
        source_duration_ms: int,
        at_ms: int | None = None,
        source_in_ms: int = 0,
        source_out_ms: int | None = None,
        source_fps: float | None = None,
    ) -> Clip:
        if track_id not in TRACK_IDS:
            raise ValueError(f"Unknown track_id: {track_id!r}")

        out_ms = source_out_ms if source_out_ms is not None else source_duration_ms
        in_ms = max(0, min(source_in_ms, out_ms))

        if at_ms is None:
            at_ms = self._next_free_start(track_id)

        clip = Clip(
            id=uuid.uuid4().hex,
            source_path=Path(source_path),
            source_in_ms=in_ms,
            source_out_ms=out_ms,
            timeline_start_ms=max(0, int(at_ms)),
            track_id=track_id,
            source_duration_ms=source_duration_ms,
            source_fps=source_fps,
        )
        self._state.clips[clip.id] = clip
        log.info(
            "Clip added: {} on {} @ {}ms (dur={}ms)",
            clip.name, clip.track_id, clip.timeline_start_ms, clip.duration_ms,
        )
        self.clip_added.emit(clip)
        self.duration_changed.emit(self.duration_ms)
        return clip

    def insert_clip(self, clip: Clip) -> None:
        """Re-insert a clip (e.g. undo of delete). ``clip`` is copied."""
        c = copy.deepcopy(clip)
        self._state.clips[c.id] = c
        self.clip_added.emit(c)
        self.duration_changed.emit(self.duration_ms)

    def insert_text_clip(self, text_clip: TextClip) -> None:
        """Re-insert a text clip (e.g. undo of delete). ``text_clip`` is copied."""
        tc = copy.deepcopy(text_clip)
        self._state.text_clips[tc.id] = tc
        self.text_clip_added.emit(tc)
        self.duration_changed.emit(self.duration_ms)

    def set_clip_keyframe_track(
        self, clip_id: str, property_id: str, track: KeyframeTrack
    ) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.keyframe_tracks[property_id] = track
        self.clip_updated.emit(clip)

    def set_clip_color_settings(self, clip_id: str, settings: ColorSettings) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.color_settings = settings
        self.clip_updated.emit(clip)

    def set_clip_effects(self, clip_id: str, effect_ids: list[str]) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.effects = list(effect_ids)
        self.clip_updated.emit(clip)

    def set_clip_chroma_key_settings(self, clip_id: str, settings: ChromaKeySettings) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.chroma_key_settings = settings
        self.clip_updated.emit(clip)

    def set_clip_pip_settings(self, clip_id: str, settings: PipSettings) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.pip_settings = settings
        self.clip_updated.emit(clip)

    def set_clip_sticker_settings(self, clip_id: str, settings: StickerSettings) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.sticker_settings = settings
        self.clip_updated.emit(clip)

    def set_clip_face_focus(
        self, clip_id: str, fx: float | None, fy: float | None
    ) -> None:
        """Phase 13.1 — cache subject center for vertical (9:16) re-encode crop."""
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.face_focus_x = fx
        clip.face_focus_y = fy
        self.clip_updated.emit(clip)

    def set_clip_audio_offset_ms(self, clip_id: str, offset_ms: int) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.audio_offset_ms = max(-10_000, min(10_000, int(offset_ms)))
        self.clip_updated.emit(clip)

    def set_clip_waveform_data(self, clip_id: str, peaks: list[float] | None) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.waveform_data = list(peaks) if peaks else None
        self.clip_updated.emit(clip)

    def move_clip(self, clip_id: str, new_start_ms: int) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        clip.timeline_start_ms = max(0, int(new_start_ms))
        self.clip_updated.emit(clip)
        self.duration_changed.emit(self.duration_ms)

    def trim_clip_by_frames(
        self,
        clip_id: str,
        side: str,
        *,
        frames: int = 1,
    ) -> None:
        """Nudge trim by N frames (positive = shorten clip at that edge). ``side`` is ``left`` or ``right``."""
        clip = self._state.clips.get(clip_id)
        if clip is None or frames == 0:
            return
        fps = float(clip.source_fps) if clip.source_fps and clip.source_fps > 0 else 30.0
        fms = max(1, int(round(1000.0 / max(fps, 0.01))))
        step = fms * frames
        oi, oo, otl = clip.source_in_ms, clip.source_out_ms, clip.timeline_start_ms
        max_out = clip.source_duration_ms or oo
        if side == "left":
            new_in = max(0, min(oi + step, oo - 1))
            in_d = new_in - oi
            new_tl = max(0, otl + in_d)
            self.trim_clip(clip_id, new_in, None, new_tl)
        else:
            new_out = max(oi + 1, min(oo - step, max_out))
            self.trim_clip(clip_id, None, new_out, None)

    def trim_clip(
        self,
        clip_id: str,
        new_source_in_ms: int | None = None,
        new_source_out_ms: int | None = None,
        new_timeline_start_ms: int | None = None,
    ) -> None:
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        in_ms = clip.source_in_ms if new_source_in_ms is None else new_source_in_ms
        out_ms = clip.source_out_ms if new_source_out_ms is None else new_source_out_ms
        in_ms = max(0, min(in_ms, clip.source_duration_ms or out_ms))
        out_ms = max(in_ms + 1, min(out_ms, clip.source_duration_ms or out_ms))
        clip.source_in_ms = in_ms
        clip.source_out_ms = out_ms
        if new_timeline_start_ms is not None:
            clip.timeline_start_ms = max(0, int(new_timeline_start_ms))
        self.clip_updated.emit(clip)
        self.duration_changed.emit(self.duration_ms)

    def split_clip_at(
        self,
        clip_id: str,
        timeline_ms: int,
        *,
        right_clip_id: str | None = None,
    ) -> Clip | None:
        clip = self._state.clips.get(clip_id)
        if clip is None or not clip.contains_timeline_ms(timeline_ms):
            return None
        split_source_ms = clip.source_ms_at_timeline(timeline_ms)
        if split_source_ms <= clip.source_in_ms or split_source_ms >= clip.source_out_ms:
            return None

        original_out = clip.source_out_ms
        clip.source_out_ms = split_source_ms
        self.clip_updated.emit(clip)

        split_off = split_source_ms - clip.source_in_ms
        right_kf: dict[str, KeyframeTrack] = {}
        left_kf: dict[str, KeyframeTrack] = {}
        for prop, tr in clip.keyframe_tracks.items():
            left_t, right_t = tr.split_at(split_off)
            if left_t.keyframes:
                left_kf[prop] = left_t
            if right_t.keyframes:
                right_kf[prop] = right_t
        clip.keyframe_tracks = left_kf

        rid = right_clip_id or uuid.uuid4().hex
        right = Clip(
            id=rid,
            source_path=clip.source_path,
            source_in_ms=split_source_ms,
            source_out_ms=original_out,
            timeline_start_ms=timeline_ms,
            track_id=clip.track_id,
            source_duration_ms=clip.source_duration_ms,
            source_fps=clip.source_fps,
            audio_offset_ms=clip.audio_offset_ms,
            waveform_data=None,
            transition_out=clip.transition_out,
            speed=clip.speed,
            keyframe_tracks=right_kf,
            color_settings=copy.deepcopy(clip.color_settings),
            effects=list(clip.effects),
            chroma_key_settings=copy.deepcopy(clip.chroma_key_settings),
            pip_settings=copy.deepcopy(clip.pip_settings),
            sticker_settings=copy.deepcopy(clip.sticker_settings),
            face_focus_x=clip.face_focus_x,
            face_focus_y=clip.face_focus_y,
        )
        clip.transition_out = None
        self._state.clips[right.id] = right
        log.info("Split clip {} at {}ms -> new clip {}", clip.name, timeline_ms, right.id)
        self.clip_added.emit(right)
        return right

    def remove_clip(self, clip_id: str) -> None:
        if clip_id in self._state.clips:
            del self._state.clips[clip_id]
            if self._state.color_reference_clip_id == clip_id:
                self._state.color_reference_clip_id = None
                self.color_reference_changed.emit(None)
            self.clip_removed.emit(clip_id)
            self.duration_changed.emit(self.duration_ms)

    def clip_at_position(self, track_id: str, timeline_ms: int) -> Clip | None:
        for c in self.clips_on_track(track_id):
            if c.contains_timeline_ms(timeline_ms):
                return c
        return None

    def _next_free_start(self, track_id: str) -> int:
        track_clips = self.clips_on_track(track_id)
        if not track_clips:
            return 0
        return max(c.timeline_end_ms for c in track_clips)

    def iter_clips(self) -> Iterable[Clip]:
        return self._state.clips.values()

    def iter_text_clips(self) -> Iterable[TextClip]:
        return self._state.text_clips.values()

    def text_clips_snapshot(self) -> tuple[TextClip, ...]:
        return tuple(self._state.text_clips.values())

    def get_text_clip(self, clip_id: str) -> TextClip | None:
        return self._state.text_clips.get(clip_id)

    def add_text_clip(
        self,
        *,
        text: str,
        timeline_start_ms: int,
        duration_ms: int = 3500,
        font_size: int = 52,
        font_family: str = "Arial",
        font_color: str = "white",
        box: int = 1,
        box_color: str = "black@0.45",
        x_expr: str = "(w-text_w)/2",
        y_expr: str = "(h-text_h)/2",
        animation: TextAnimation | None = None,
        template_id: str | None = None,
        kinetic_words: list[tuple[str, int, int]] | None = None,
        kinetic_style: str = "fade",
    ) -> TextClip:
        tid = str(template_id).strip() if isinstance(template_id, str) and template_id.strip() else None
        kw = list(kinetic_words) if kinetic_words else None
        kst = (kinetic_style or "fade").strip() or "fade"
        tc = TextClip(
            id=uuid.uuid4().hex,
            text=text,
            timeline_start_ms=max(0, int(timeline_start_ms)),
            duration_ms=max(200, int(duration_ms)),
            font_size=font_size,
            font_family=font_family,
            font_color=font_color,
            box=1 if int(box) != 0 else 0,
            box_color=box_color,
            x_expr=x_expr,
            y_expr=y_expr,
            animation=copy.deepcopy(animation) if animation else TextAnimation(),
            template_id=tid,
            kinetic_words=kw,
            kinetic_style=kst,
        )
        self._state.text_clips[tc.id] = tc
        log.info(
            "Text clip added: {!r} @ {}ms ({}ms)",
            tc.text[:40], tc.timeline_start_ms, tc.duration_ms,
        )
        self.text_clip_added.emit(tc)
        self.duration_changed.emit(self.duration_ms)
        return tc

    def replace_text_clip(self, clip: TextClip) -> None:
        if clip.id not in self._state.text_clips:
            return
        self._state.text_clips[clip.id] = copy.deepcopy(clip)
        self.text_clip_updated.emit(self._state.text_clips[clip.id])
        self.duration_changed.emit(self.duration_ms)

    def move_text_clip(self, clip_id: str, new_start_ms: int) -> None:
        tc = self._state.text_clips.get(clip_id)
        if tc is None:
            return
        tc.timeline_start_ms = max(0, int(new_start_ms))
        self.text_clip_updated.emit(tc)
        self.duration_changed.emit(self.duration_ms)

    def set_text_clip_duration(self, clip_id: str, duration_ms: int) -> None:
        tc = self._state.text_clips.get(clip_id)
        if tc is None:
            return
        tc.duration_ms = max(200, int(duration_ms))
        self.text_clip_updated.emit(tc)
        self.duration_changed.emit(self.duration_ms)

    def trim_text_clip(self, clip_id: str, timeline_start_ms: int, duration_ms: int) -> None:
        tc = self._state.text_clips.get(clip_id)
        if tc is None:
            return
        tc.timeline_start_ms = max(0, int(timeline_start_ms))
        tc.duration_ms = max(200, int(duration_ms))
        self.text_clip_updated.emit(tc)
        self.duration_changed.emit(self.duration_ms)

    def remove_text_clip(self, clip_id: str) -> None:
        if clip_id in self._state.text_clips:
            del self._state.text_clips[clip_id]
            self.text_clip_removed.emit(clip_id)
            self.duration_changed.emit(self.duration_ms)

    def replace_entire_state(
        self,
        new_state: _Project,
        *,
        ripple_mode: bool,
        roll_mode: bool,
    ) -> None:
        """Replace all clips and settings (e.g. autosave recovery). Emits remove/add signals for UI sync."""
        for cid in list(self._state.clips.keys()):
            self.clip_removed.emit(cid)
        for tid in list(self._state.text_clips.keys()):
            self.text_clip_removed.emit(tid)
        self._state = copy.deepcopy(new_state)
        for tid in TRACK_IDS:
            if tid not in self._state.track_settings:
                self._state.track_settings[tid] = TrackSettings()
        self.ripple_mode = bool(ripple_mode)
        self.roll_mode = bool(roll_mode)
        for c in self._state.clips.values():
            self.clip_added.emit(c)
        for tc in self._state.text_clips.values():
            self.text_clip_added.emit(tc)
        self.position_changed.emit(self._state.position_ms)
        self.duration_changed.emit(self.duration_ms)
        self.beat_markers_changed.emit(list(self._state.beat_markers_ms))
        self.color_reference_changed.emit(self._state.color_reference_clip_id)
        for tid in TRACK_IDS:
            self.track_settings_changed.emit(tid)

    def shift_timeline_ms(self, delta_ms: int) -> None:
        """Move every clip and text clip right by ``delta_ms``; nudge playhead the same amount."""
        d = max(0, int(delta_ms))
        if d == 0:
            return
        for c in list(self._state.clips.values()):
            c.timeline_start_ms += d
            self.clip_updated.emit(c)
        for tc in list(self._state.text_clips.values()):
            tc.timeline_start_ms += d
            self.text_clip_updated.emit(tc)
        self.set_position(self.position_ms + d)
        self.duration_changed.emit(self.duration_ms)

    def insert_intro_outro_bundle(
        self,
        *,
        intro_path: Path,
        intro_duration_ms: int,
        title: str | None = None,
        title_font_color: str = "white",
        add_outro: bool = False,
        outro_path: Path | None = None,
        outro_duration_ms: int | None = None,
    ) -> None:
        """Shift existing timeline right, add intro at 0, optional title, optional outro at new tail."""
        d_intro = max(1, int(intro_duration_ms))
        self.shift_timeline_ms(d_intro)
        ip = Path(intro_path)
        self.add_clip(
            ip,
            TRACK_VIDEO,
            source_duration_ms=d_intro,
            at_ms=0,
            source_in_ms=0,
            source_out_ms=d_intro,
        )
        t = (title or "").strip()
        if t:
            self.add_text_clip(
                text=t,
                timeline_start_ms=0,
                duration_ms=d_intro,
                font_size=56,
                font_color=title_font_color,
                box=0,
                x_expr="(w-text_w)/2",
                y_expr="(h-text_h)/2",
                animation=TextAnimation(kind="fade_in", fade_in_ms=500, fade_out_ms=400),
            )
        if add_outro and outro_path is not None and outro_duration_ms:
            d_out = max(1, int(outro_duration_ms))
            tail = self.duration_ms
            self.add_clip(
                Path(outro_path),
                TRACK_VIDEO,
                source_duration_ms=d_out,
                at_ms=tail,
                source_in_ms=0,
                source_out_ms=d_out,
            )

    def replace_clip_media(
        self,
        clip_id: str,
        new_path: Path,
        source_duration_ms: int,
    ) -> None:
        """Point a clip at a new file (e.g. after SpeedWorker). Resets trim to full file, speed to 1.0."""
        clip = self._state.clips.get(clip_id)
        if clip is None:
            return
        dur = max(1, int(source_duration_ms))
        clip.source_path = Path(new_path)
        clip.source_in_ms = 0
        clip.source_out_ms = dur
        clip.source_duration_ms = dur
        clip.speed = 1.0
        clip.keyframe_tracks = {}
        clip.color_settings = ColorSettings()
        clip.effects = []
        clip.chroma_key_settings = ChromaKeySettings()
        clip.pip_settings = PipSettings()
        clip.sticker_settings = StickerSettings()
        clip.waveform_data = None
        clip.face_focus_x = None
        clip.face_focus_y = None
        self.clip_updated.emit(clip)
        self.duration_changed.emit(self.duration_ms)
