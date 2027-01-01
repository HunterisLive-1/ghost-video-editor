"""Ripple and roll edit helpers (Phase 9.1)."""

from __future__ import annotations

from dataclasses import dataclass

from engine.project import ProjectModel


@dataclass
class RollEditCommand:
    """Adjacent two-clip roll: A's out and B's in change together; B start stays at A's end."""

    left_id: str
    right_id: str
    old_left_in: int
    old_left_out: int
    old_left_tl: int
    old_right_in: int
    old_right_out: int
    old_right_tl: int
    new_left_in: int
    new_left_out: int
    new_left_tl: int
    new_right_in: int
    new_right_out: int
    new_right_tl: int

    def undo(self, project: ProjectModel) -> None:
        project.trim_clip(
            self.left_id,
            self.old_left_in,
            self.old_left_out,
            self.old_left_tl,
        )
        project.trim_clip(
            self.right_id,
            self.old_right_in,
            self.old_right_out,
            self.old_right_tl,
        )

    def redo(self, project: ProjectModel) -> None:
        project.trim_clip(
            self.left_id,
            self.new_left_in,
            self.new_left_out,
            self.new_left_tl,
        )
        a = project.get_clip(self.left_id)
        if a is None:
            return
        b_tl = a.timeline_start_ms + a.duration_ms
        project.trim_clip(
            self.right_id,
            self.new_right_in,
            self.new_right_out,
            b_tl,
        )


def apply_roll_right_trim(
    project: ProjectModel,
    left_id: str,
    old_l_in: int,
    old_l_out: int,
    old_l_tl: int,
    new_l_in: int,
    new_l_out: int,
    new_l_tl: int,
) -> RollEditCommand | None:
    """After trimming A's right handle: slide B's in by the same source span delta."""
    a0 = project.get_clip(left_id)
    if a0 is None:
        return None
    old_boundary = _compute_old_timeline_end_from_state(
        old_l_in, old_l_out, old_l_tl, a0.speed
    )
    b = _clip_starting_at_on_track(project, a0.track_id, old_boundary, exclude_id=left_id)
    if b is None:
        return None

    old_ri, old_ro, old_rtl = b.source_in_ms, b.source_out_ms, b.timeline_start_ms
    d_span = (new_l_out - new_l_in) - (old_l_out - old_l_in)
    b_in2 = b.source_in_ms + d_span
    if b_in2 < 0:
        b_in2 = 0
    if b_in2 >= b.source_out_ms - 1:
        from utils.logger import log

        log.warning("Roll edit skipped: right clip in point out of range")
        return None
    if (new_l_out - new_l_in) < 1 or (b.source_out_ms - b_in2) < 1:
        from utils.logger import log

        log.warning("Roll edit skipped: span too small")
        return None

    project.trim_clip(left_id, new_l_in, new_l_out, new_l_tl)
    a1 = project.get_clip(left_id)
    if a1 is None:
        return None
    b_tl = a1.timeline_start_ms + a1.duration_ms
    project.trim_clip(b.id, b_in2, b.source_out_ms, b_tl)
    a2 = project.get_clip(left_id)
    b2 = project.get_clip(b.id)
    if a2 is None or b2 is None:
        return None
    return RollEditCommand(
        left_id=left_id,
        right_id=b.id,
        old_left_in=old_l_in,
        old_left_out=old_l_out,
        old_left_tl=old_l_tl,
        old_right_in=old_ri,
        old_right_out=old_ro,
        old_right_tl=old_rtl,
        new_left_in=a2.source_in_ms,
        new_left_out=a2.source_out_ms,
        new_left_tl=a2.timeline_start_ms,
        new_right_in=b2.source_in_ms,
        new_right_out=b2.source_out_ms,
        new_right_tl=b2.timeline_start_ms,
    )


def ripple_shift_after_trim(
    project: ProjectModel,
    edited_id: str,
    old_l_in: int,
    old_l_out: int,
    old_l_tl: int,
) -> list[tuple[str, int, int]]:
    """
    Clips on the same track with start >= old_right_edge move by (new - old) right edge
    of edited clip. Call after the edited clip is already trimmed in the model.
    Returns (clip_id, old_start, new_start) for each moved clip (edited excluded).
    """
    c0 = project.get_clip(edited_id)
    if c0 is None:
        return []
    s = c0.speed
    old_r = _compute_old_timeline_end_from_state(
        old_l_in, old_l_out, old_l_tl, s
    )
    new_r = c0.timeline_start_ms + c0.duration_ms
    delta = new_r - old_r
    if delta == 0:
        return []

    log_moves: list[tuple[str, int, int]] = []
    for c in project.clips_on_track(c0.track_id):
        if c.id == edited_id:
            continue
        if c.timeline_start_ms < old_r:
            continue
        o = c.timeline_start_ms
        n = max(0, o + delta)
        project.move_clip(c.id, n)
        log_moves.append((c.id, o, n))
    return log_moves


def _compute_old_timeline_end_from_state(
    in_ms: int, out_ms: int, timeline_start_ms: int, speed: float
) -> int:
    sp = abs(speed) if abs(speed) > 1e-9 else 1.0
    span = max(0, out_ms - in_ms)
    return timeline_start_ms + int(span / sp)


def _clip_starting_at_on_track(
    project: ProjectModel, track_id: str, boundary_ms: int, *, exclude_id: str
):
    for c in project.clips_on_track(track_id):
        if c.id == exclude_id:
            continue
        if c.timeline_start_ms == boundary_ms:
            return c
    return None
