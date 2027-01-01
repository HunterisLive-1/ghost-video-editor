"""Phase 14.2 — build ASS (Advanced SubStation) for TikTok-style captions from ``Segment`` rows."""

from __future__ import annotations

import json
import re
from typing import Any, Sequence

from engine.kinetic_text import split_words
from engine.subtitles import Segment
from utils.paths import APP_ROOT

_MANIFEST_PATH = APP_ROOT / "assets" / "captions" / "manifest.json"


def load_caption_manifest() -> dict[str, Any]:
    if not _MANIFEST_PATH.is_file():
        return {"version": 1, "play_res": [1920, 1080], "styles": []}
    with open(_MANIFEST_PATH, encoding="utf-8") as f:
        return json.load(f)


def list_caption_style_ids() -> list[tuple[str, str, str]]:
    """(id, name, description) for UI."""
    m = load_caption_manifest()
    out: list[tuple[str, str, str]] = []
    for s in m.get("styles", []):
        if not isinstance(s, dict):
            continue
        sid = str(s.get("id", ""))
        if sid:
            out.append(
                (sid, str(s.get("name", sid)), str(s.get("description", "")))
            )
    return out


def _get_style_entry(style_id: str) -> dict[str, Any] | None:
    m = load_caption_manifest()
    for s in m.get("styles", []):
        if isinstance(s, dict) and str(s.get("id", "")) == style_id:
            return s
    return None


def ms_to_ass_time(ms: int) -> str:
    """ASS timestamp h:mm:ss.cc (centiseconds)."""
    ms = max(0, int(ms))
    h, r = divmod(ms, 3_600_000)
    m, r = divmod(r, 60_000)
    s, r = divmod(r, 1_000)
    cs = r // 10
    return f"{int(h)}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("\n", "\\N").replace("{", "\\{").replace("}", "\\}")


def _play_res() -> tuple[int, int]:
    m = load_caption_manifest()
    pr = m.get("play_res", [1920, 1080])
    if (
        isinstance(pr, list)
        and len(pr) >= 2
        and isinstance(pr[0], (int, float))
        and isinstance(pr[1], (int, float))
    ):
        return int(pr[0]), int(pr[1])
    return 1920, 1080


def _ass_header(play_x: int, play_y: int, style_lines: list[str]) -> str:
    styles_block = "\n".join(style_lines)
    return f"""[Script Info]
Title: Ghost Editor captions
ScriptType: v4.00+
PlayResX: {play_x}
PlayResY: {play_y}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{styles_block}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


# Colours &H AABBGGRR
_STYLE_DEFAULT = "Style: Default,Arial,48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,18,18,50,1"
# Karaoke: secondary = warm yellow
_STYLE_KARAOKE = "Style: Karaoke,Arial,54,&H00FFFFFF,&H0000F0FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3,0,2,18,18,50,1"
_STYLE_TIKTOK = "Style: TikTok,Arial,56,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,4,0,2,20,20,64,1"
_STYLE_FIRE = "Style: Fire,Arial,56,&H000080FF,&H000080FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,4,0,2,20,20,64,1"
# BorderStyle 3 = Opaque box
_STYLE_GAMING = "Style: Gaming,Arial,48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,3,0,0,2,20,20,64,1"
_STYLE_SPLIT_TOP = "Style: SplitTop,Arial,46,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,20,20,80,1"
_STYLE_SPLIT_EMPH = "Style: SplitEmph,Arial,50,&H00D0B0FF,&H00D0B0FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,20,20,48,1"
_STYLE_DOT = "Style: Dot,Arial,44,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,20,20,58,1"


def _k_line_distributed(seg: Segment) -> str:
    words = split_words(seg.text)
    if not words:
        return _ass_escape((seg.text or "").strip() or " ")
    t0, t1 = int(seg.start_ms), int(seg.end_ms)
    total_cs = max(1, (t1 - t0) // 10)
    n = len(words)
    base, rem = divmod(total_cs, n)
    parts: list[str] = []
    for i, w in enumerate(words):
        k = base + (1 if i < rem else 0)
        k = max(1, k)
        parts.append(f"{{\\K{k}}}{_ass_escape(w)}")
    return " ".join(parts)


def _split_two_lines(raw: str) -> tuple[str, str]:
    s = raw.strip()
    m = re.search(r"[,;:\u2014-]\s+", s, flags=re.U)
    if m:
        j = m.start()
        a, b = s[:j].strip(), s[j + 1 :].strip()
        if a and b:
            return a, b
    words = split_words(s)
    if len(words) < 2:
        return s, ""
    mid = max(1, len(words) // 2)
    return " ".join(words[:mid]), " ".join(words[mid:])


def _norm_renderer(style_id: str) -> str:
    e = _get_style_entry(style_id)
    r = str(e.get("renderer", "tiktok")) if e else "tiktok"
    if style_id in ("word_highlight", "pop_in") or r == "pop_in":
        return "karaoke"
    if r in ("karaoke", "tiktok", "fire", "gaming", "minimal_dot", "split"):
        return r
    return "tiktok"


def _style_block(renderer: str) -> list[str]:
    if renderer == "karaoke":
        return [_STYLE_KARAOKE, _STYLE_DEFAULT]
    if renderer == "tiktok":
        return [_STYLE_TIKTOK, _STYLE_DEFAULT]
    if renderer == "fire":
        return [_STYLE_FIRE, _STYLE_DEFAULT]
    if renderer == "gaming":
        return [_STYLE_GAMING, _STYLE_DEFAULT]
    if renderer == "minimal_dot":
        return [_STYLE_DOT, _STYLE_DEFAULT]
    if renderer == "split":
        return [_STYLE_SPLIT_TOP, _STYLE_SPLIT_EMPH, _STYLE_DEFAULT]
    return [_STYLE_TIKTOK, _STYLE_DEFAULT]


def _dialogues(
    renderer: str, seg: Segment, cx: int, y_base: int
) -> list[str]:
    st = ms_to_ass_time(int(seg.start_ms))
    et = ms_to_ass_time(int(seg.end_ms))
    t = (seg.text or "").strip()
    if not t:
        return []
    if renderer == "karaoke":
        ktxt = _k_line_distributed(seg)
        if not ktxt:
            return []
        return [
            f"Dialogue: 0,{st},{et},Karaoke,,0,0,0,,"
            f"{{\\an2\\pos({cx},{y_base})}}{ktx}"
        ]
    if renderer == "tiktok":
        return [
            f"Dialogue: 0,{st},{et},TikTok,,0,0,0,,"
            f"{{\\an2\\pos({cx},{y_base})}}{_ass_escape(t)}"
        ]
    if renderer == "fire":
        return [
            f"Dialogue: 0,{st},{et},Fire,,0,0,0,,"
            f"{{\\an2\\pos({cx},{y_base})}}{_ass_escape(t)}"
        ]
    if renderer == "gaming":
        return [
            f"Dialogue: 0,{st},{et},Gaming,,0,0,0,,"
            f"{{\\an2\\pos({cx},{y_base})\\fsp1}}{_ass_escape(t)}"
        ]
    if renderer == "minimal_dot":
        return [
            f"Dialogue: 0,{st},{et},Dot,,0,0,0,,"
            f"{{\\an2\\pos({cx},{y_base})}}{{\\fs32}}•{{\\N\\fs44}}{_ass_escape(t)}"
        ]
    if renderer == "split":
        a, b = _split_two_lines(t)
        if not b or a == t:
            return [
                f"Dialogue: 0,{st},{et},SplitTop,,0,0,0,,"
                f"{{\\an2\\pos({cx},{y_base})}}{_ass_escape(t)}"
            ]
        y1, y2 = y_base - 36, y_base + 8
        return [
            f"Dialogue: 0,{st},{et},SplitTop,,0,0,0,,"
            f"{{\\an2\\pos({cx},{y1})}}{_ass_escape(a)}",
            f"Dialogue: 0,{st},{et},SplitEmph,,0,0,0,,"
            f"{{\\an2\\pos({cx},{y2})\\b1}}{_ass_escape(b)}",
        ]
    return []


def build_caption_ass(segments: Sequence[Segment], style_id: str) -> str:
    """Full .ass file body for ``style_id`` and timed ``segments``."""
    rows = [s for s in segments if (s.text or "").strip()]
    if not rows:
        return ""
    renderer = _norm_renderer(style_id)
    play_x, play_y = _play_res()
    cx, y_base = play_x // 2, int(play_y * 0.86)
    header = _ass_header(play_x, play_y, _style_block(renderer))
    dlines: list[str] = []
    for seg in rows:
        dlines.extend(_dialogues(renderer, seg, cx, y_base))
    if not dlines:
        return ""
    return header + "\n" + "\n".join(dlines)


def animate_captions(
    segments: Sequence[Segment], style_id: str
) -> str:
    """Public alias: ASS script text for FFmpeg ``subtitles=``."""
    return build_caption_ass(segments, style_id)
