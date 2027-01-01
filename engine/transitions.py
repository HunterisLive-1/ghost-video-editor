"""Timeline transition definitions (Phase 5.1, expanded Phase 12.3).

Each :class:`TransitionType` value is the name accepted by FFmpeg ``xfade=transition=``
(``ffmpeg -h filter=xfade``). “Glitch / VHS / page-flip” style effects from the roadmap need
a future custom filter path — this pack is all built-in xfade transitions.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TransitionType(Enum):
    """``value`` is the string passed to ``xfade=transition=``."""

    FADE = "fade"
    DISSOLVE = "distance"
    # Wipes
    WIPE_LEFT = "wipeleft"
    WIPE_RIGHT = "wiperight"
    WIPE_UP = "wipeup"
    WIPE_DOWN = "wipedown"
    # Slides
    SLIDE_LEFT = "slideleft"
    SLIDE_RIGHT = "slideright"
    SLIDE_UP = "slideup"
    SLIDE_DOWN = "slidedown"
    # Zoom (ZOOM is kept for earlier builds; same ffmpeg name as ZOOM_IN)
    ZOOM = "zoomin"
    ZOOM_IN = "zoomin"
    ZOOM_OUT = "zoomout"
    # Smooth
    SMOOTH_LEFT = "smoothleft"
    SMOOTH_RIGHT = "smoothright"
    SMOOTH_UP = "smoothup"
    SMOOTH_DOWN = "smoothdown"
    # Circles / rects
    CIRCLE_CROP = "circlecrop"
    RECT_CROP = "rectcrop"
    CIRCLE_OPEN = "circleopen"
    CIRCLE_CLOSE = "circleclose"
    # Vertical / horizontal
    VERT_OPEN = "vertopen"
    VERT_CLOSE = "vertclose"
    HORZ_OPEN = "horzopen"
    HORZ_CLOSE = "horzclose"
    # Diagonals
    DIAG_BL = "diagbl"
    DIAG_BR = "diagbr"
    DIAG_TL = "diagtl"
    DIAG_TR = "diagtr"
    # Blur / radial
    HBLUR = "hblur"
    VBLUR = "vblur"
    RADIAL = "radial"
    # Slices
    HL_SLICE = "hlslice"
    HR_SLICE = "hrslice"
    VU_SLICE = "vuslice"
    VD_SLICE = "vdslice"
    # Squeeze
    SQUEEZE_H = "squeezeh"
    SQUEEZE_V = "squeezev"
    # Wind
    HL_WIND = "hlwind"
    HR_WIND = "hrwind"
    VU_WIND = "vuwind"
    VD_WIND = "vdwind"
    # Cover / reveal
    COVER_LEFT = "coverleft"
    COVER_RIGHT = "coverright"
    COVER_UP = "coverup"
    COVER_DOWN = "coverdown"
    REVEAL_LEFT = "revealleft"
    REVEAL_RIGHT = "revealright"
    REVEAL_UP = "revealup"
    REVEAL_DOWN = "revealdown"


@dataclass
class Transition:
    type: TransitionType
    duration_ms: int = 500
    curve: str = "tri"

    def xfade_transition_name(self) -> str:
        """Name for ``xfade=transition=`` (same as enum value for this pack)."""
        return self.type.value
