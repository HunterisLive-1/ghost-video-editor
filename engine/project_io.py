"""Binary project snapshots for autosave and recovery (Phase 15.4).

Uses :mod:`pickle` of a deep-copied :class:`engine.project._Project` plus
``ripple_mode`` / ``roll_mode`` — same process only; not a public project file format.
"""

from __future__ import annotations

import copy
import pickle

from engine.project import (
    PROJECT_SNAPSHOT_VERSION,
    ProjectModel,
    TRACK_IDS,
    TrackSettings,
    _Project,
)

_SNAPSHOT_MAGIC = b"GHSTPRJ1"


def pack_project_snapshot(model: ProjectModel) -> bytes:
    """Serialize current project to bytes for the autosave file."""
    state = copy.deepcopy(model._state)
    payload: tuple[int, _Project, bool, bool] = (
        PROJECT_SNAPSHOT_VERSION,
        state,
        model.ripple_mode,
        model.roll_mode,
    )
    return _SNAPSHOT_MAGIC + pickle.dumps(payload, protocol=5)


def _unpack_payload(data: bytes) -> tuple[int, _Project, bool, bool] | None:
    if len(data) < len(_SNAPSHOT_MAGIC) or not data.startswith(_SNAPSHOT_MAGIC):
        return None
    raw = data[len(_SNAPSHOT_MAGIC) :]
    try:
        got = pickle.loads(raw)
    except Exception:
        return None
    if not isinstance(got, tuple) or len(got) != 4:
        return None
    ver, state, ripple, roll = got
    if not isinstance(ver, int) or not isinstance(state, _Project):
        return None
    if not isinstance(ripple, bool) or not isinstance(roll, bool):
        return None
    if ver > PROJECT_SNAPSHOT_VERSION:
        return None
    return ver, state, ripple, roll


def snapshot_data_has_recoverable_timeline(data: bytes) -> bool:
    """True if the snapshot is valid and the timeline is non-empty or has markers worth restoring."""
    unpacked = _unpack_payload(data)
    if unpacked is None:
        return False
    _v, state, _r, _m = unpacked
    if state.clips or state.text_clips:
        return True
    if state.beat_markers_ms:
        return True
    if state.color_reference_clip_id is not None:
        return True
    return False


def apply_snapshot_to_model(model: ProjectModel, data: bytes) -> bool:
    """Replace ``model`` from snapshot bytes. Returns False if data is invalid."""
    unpacked = _unpack_payload(data)
    if unpacked is None:
        return False
    _v, state, ripple, roll = unpacked
    for tid in TRACK_IDS:
        if tid not in state.track_settings:
            state.track_settings[tid] = TrackSettings()
    model.replace_entire_state(state, ripple_mode=ripple, roll_mode=roll)
    return True
