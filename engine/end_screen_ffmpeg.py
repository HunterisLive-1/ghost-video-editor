"""Phase 12.4 — build a full-frame end-card MP4 (lavfi + drawbox/drawtext)."""

from __future__ import annotations

import json
import platform
import subprocess
from pathlib import Path

from engine.ffmpeg_runner import get_ffmpeg_path
from engine.text_clip import _fontfile_param, default_font_file, escape_drawtext_value
from utils.paths import APP_ROOT
from utils.paths import APP_ROOT

MANIFEST = APP_ROOT / "assets" / "templates" / "endscreens" / "manifest.json"


def load_endscreen_layouts() -> list[dict]:
    if not MANIFEST.is_file():
        return []
    with open(MANIFEST, encoding="utf-8") as f:
        data = json.load(f)
    return list(data.get("layouts", []))


def layout_def_by_id(layout_id: str) -> dict | None:
    for d in load_endscreen_layouts():
        if d.get("id") == layout_id:
            return d
    return None


def _no_window_flags() -> int:
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


W, H = 1920, 1080


def _ff(font_path: str | None) -> str:
    p = font_path or default_font_file()
    if p:
        return _fontfile_param(p)
    return "font=Arial"


def _vf_classic_2up(channel: str, light: bool) -> str:
    fc = "black" if light else "white"
    fsub = "black@0.75" if light else "white"
    box = "black@0.12" if light else "white@0.10"
    ch = escape_drawtext_value(channel)
    sub = escape_drawtext_value("SUBSCRIBE")
    v1 = escape_drawtext_value("Next video")
    v2 = escape_drawtext_value("Next video")
    pr = f"{_ff(default_font_file())}"
    parts = [
        f"drawbox=x=640:y=96:w=640:h=96:color=red@0.45:t=fill",
        f"drawtext={pr}:text='{sub}':fontsize=54:fontcolor={fsub}:x=(w-text_w)/2:y=110",
        f"drawbox=x=100:y=700:w=800:h=260:color={box}:t=5",
        f"drawbox=x=1020:y=700:w=800:h=260:color={box}:t=5",
        f"drawtext={pr}:text='{v1}':fontsize=34:fontcolor={fc}@0.85:x=140:y=750",
        f"drawtext={pr}:text='{v2}':fontsize=34:fontcolor={fc}@0.85:x=1060:y=750",
        f"drawtext={pr}:text='{ch}':fontsize=30:fontcolor={fc}@0.6:x=w-text_w-56:y=h-72",
    ]
    return ",".join(parts)


def _vf_minimal(channel: str, light: bool) -> str:
    fc = "black" if light else "white"
    ch = escape_drawtext_value(channel)
    t1 = escape_drawtext_value("Thanks for watching")
    t2 = escape_drawtext_value("SUBSCRIBE for more")
    pr = f"{_ff(default_font_file())}"
    return ",".join(
        [
            f"drawtext={pr}:text='{t1}':fontsize=44:fontcolor={fc}@0.9:x=(w-text_w)/2:y=380",
            f"drawbox=x=500:y=500:w=920:h=120:color=red@0.35:t=fill",
            f"drawtext={pr}:text='{t2}':fontsize=48:fontcolor=white:x=(w-text_w)/2:y=530",
            f"drawtext={pr}:text='{ch}':fontsize=30:fontcolor={fc}@0.65:x=(w-text_w)/2:y=h-100",
        ]
    )


def _vf_triple(channel: str, light: bool) -> str:
    fc = "black" if light else "white"
    box = "black@0.10" if light else "white@0.09"
    ch = escape_drawtext_value(channel)
    ph = escape_drawtext_value("Video")
    pr = f"{_ff(default_font_file())}"
    yb, hb = 720, 220
    xs = (80, 680, 1280)
    parts = []
    for x in xs:
        parts.append(
            f"drawbox=x={x}:y={yb}:w=560:h={hb}:color={box}:t=4"
        )
        parts.append(
            f"drawtext={pr}:text='{ph}':fontsize=30:fontcolor={fc}@0.8:x={x+24}:y={yb+32}"
        )
    parts.append(
        f"drawtext={pr}:text='{ch}':fontsize=28:fontcolor={fc}@0.6:x=w-text_w-48:y=h-64"
    )
    return ",".join(parts)


def _vf_single(channel: str, light: bool) -> str:
    fc = "black" if light else "white"
    ch = escape_drawtext_value(channel)
    pr = f"{_ff(default_font_file())}"
    t = escape_drawtext_value("Featured / playlist")
    return ",".join(
        [
            f"drawbox=x=180:y=300:w=1560:h=420:color={'black@0.08' if light else 'white@0.12'}:t=6",
            f"drawtext={pr}:text='{t}':fontsize=40:fontcolor={fc}@0.9:x=240:y=360",
            f"drawbox=x=700:y=120:w=520:h=100:color=red@0.4:t=fill",
            f"drawtext={pr}:text='{escape_drawtext_value('SUBSCRIBE')}':fontsize=48:fontcolor=white:x=(w-text_w)/2:y=130",
            f"drawtext={pr}:text='{ch}':fontsize=30:fontcolor={fc}@0.65:x=w-text_w-56:y=h-72",
        ]
    )


def _vf_cinema(channel: str, light: bool) -> str:
    fc = "black" if light else "white"
    ch = escape_drawtext_value(channel)
    pr = f"{_ff(default_font_file())}"
    return ",".join(
        [
            f"drawbox=x=0:y=0:w=iw:h=100:color=black@0.92:t=fill",
            f"drawbox=x=0:y=ih-100:w=iw:h=100:color=black@0.92:t=fill",
            f"drawbox=x=200:y=420:w=1520:h=200:color=white@0.10:t=4",
            f"drawtext={pr}:text='{escape_drawtext_value('End screen / links')}':fontsize=36:fontcolor={fc}@0.9:x=240:y=480",
            f"drawtext={pr}:text='{ch}':fontsize=28:fontcolor={fc}@0.55:x=w-text_w-48:y=h-130",
        ]
    )


def build_vf(
    variant: str,
    channel: str,
    *,
    light: bool = False,
) -> str:
    c = (channel or "@yourchannel").strip() or "@yourchannel"
    if not c.startswith("@"):
        c = "@" + c
    v = (variant or "classic_2up").lower()
    if v == "light":
        return _vf_classic_2up(c, light=True)
    if v == "minimal":
        return _vf_minimal(c, light)
    if v == "triple":
        return _vf_triple(c, light)
    if v == "single":
        return _vf_single(c, light)
    if v == "cinema":
        return _vf_cinema(c, light)
    return _vf_classic_2up(c, light=light)


def render_end_screen_mp4(
    output: Path,
    layout_id: str,
    channel_handle: str,
    duration_s: float,
) -> None:
    """Synthesize a 1920x1080 H.264 end card (no audio)."""
    ld = layout_def_by_id(layout_id)
    if ld is None:
        raise KeyError(f"Unknown end screen layout: {layout_id!r}")
    bg = str(ld.get("bg", "0x121218"))
    if not bg.startswith("0x"):
        bg = "0x" + bg.lstrip("#")
    variant = str(ld.get("variant", "classic_2up"))
    light = variant == "light" or (ld.get("id") == "contrast_light")
    vf = build_vf(variant, channel_handle, light=light)

    ffmpeg = get_ffmpeg_path()
    if not ffmpeg.is_file():
        raise FileNotFoundError(f"ffmpeg not found: {ffmpeg}")
    c = bg if bg.startswith("0x") else f"0x{bg}"
    d = max(0.5, float(duration_s))
    output.parent.mkdir(parents=True, exist_ok=True)

    fc = f"[0:v]{vf}[vout]"
    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={c}:s={W}x{H}:r=30",
        "-filter_complex",
        fc,
        "-map",
        "[vout]",
        "-t",
        f"{d:.3f}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "20",
        str(output),
    ]
    p = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
        creationflags=_no_window_flags(),
        cwd=str(APP_ROOT),
    )
    if p.returncode != 0:
        err = (p.stderr or p.stdout or "").strip() or "ffmpeg failed"
        raise RuntimeError(err[:800])
