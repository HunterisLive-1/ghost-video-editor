"""Music beat / downbeat times for Phase 10 beat sync (librosa, optional)."""

from __future__ import annotations

from pathlib import Path


def beat_times_ms(
    path: Path,
    *,
    max_load_seconds: float = 480.0,
) -> list[int]:
    """Return beat times in ms; empty if librosa is unavailable or analysis fails."""
    try:
        import librosa
        import numpy as np
    except ImportError:
        return []
    try:
        y, sr = librosa.load(
            str(path),
            sr=22050,
            mono=True,
            duration=max_load_seconds,
        )
        _tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
        if beat_frames is None or len(beat_frames) == 0:
            return []
        t = np.asarray(
            librosa.frames_to_time(beat_frames, sr=sr), dtype=np.float64
        ).ravel()
        return [int(float(x) * 1000) for x in t.tolist()]
    except Exception:
        return []
