"""Phase 13.3 — 1280×720 JPEG from a frame + title using Pillow."""

from __future__ import annotations

import os
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from ai.gemini_client import ThumbnailLayout

OUT_W, OUT_H = 1280, 720
_PADDING = 48


def _load_font(size: int) -> ImageFont.FreeTypeImageFont | ImageFont.ImageFont:
    for p in (
        os.path.join(os.environ.get("SYSTEMROOT", ""), "Fonts", "arialbd.ttf"),
        os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", "arialbd.ttf")
        if os.environ.get("WINDIR")
        else "",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if p and Path(p).is_file():
            try:
                return ImageFont.truetype(p, size=size)
            except OSError:
                pass
    return ImageFont.load_default()


def _cover_resize(img: Image.Image, w: int, h: int) -> Image.Image:
    iw, ih = img.size
    if iw <= 0 or ih <= 0:
        return Image.new("RGB", (w, h), (20, 20, 24))
    scale = max(w / iw, h / ih)
    nw, nh = int(iw * scale + 0.5), int(ih * scale + 0.5)
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x = max(0, (nw - w) // 2)
    y = max(0, (nh - h) // 2)
    return img.crop((x, y, x + w, y + h))


def render_thumbnail_1280x720(
    frame: Image.Image,
    title: str,
    layout: ThumbnailLayout,
) -> Image.Image:
    """Composite to 16:9 1280×720, slight contrast, title + gradient bar."""
    base = frame.convert("RGB")
    base = _cover_resize(base, OUT_W, OUT_H)
    base = ImageEnhance.Contrast(base).enhance(1.06)

    line = (layout.hook or title or " ").strip() or " "
    if len(line) > 120:
        line = line[:117] + "…"

    anchor = (layout.anchor or "bottom").lower()
    if anchor not in ("top", "bottom"):
        anchor = "bottom"

    rgba = base.convert("RGBA")
    overlay = Image.new("RGBA", (OUT_W, OUT_H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(overlay)
    bar_h = 200
    if anchor == "bottom":
        y0 = OUT_H - bar_h
        for row in range(bar_h):
            t = row / max(1, bar_h)
            a = int(200 * t**0.9)
            dr.line(
                [(0, y0 + row), (OUT_W, y0 + row)],
                fill=(0, 0, 0, min(200, a)),
            )
    else:
        y0 = 0
        for row in range(bar_h):
            t = 1.0 - row / max(1, bar_h)
            a = int(190 * t**1.1)
            dr.line(
                [(0, row), (OUT_W, row)],
                fill=(0, 0, 0, min(200, a)),
            )

    out = Image.alpha_composite(rgba, overlay)
    d2 = ImageDraw.Draw(out)
    try:
        c = (layout.text_color or "#FFFFFF").lstrip("#")
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except (ValueError, IndexError):
        r, g, b = 255, 255, 255
    fill = (r, g, b, 255)
    font = _load_font(52)
    max_chars = max(18, (OUT_W - 2 * _PADDING) // 26)
    lines = textwrap.wrap(line, width=max_chars)[:3]
    line_h = 58
    if anchor == "bottom":
        ty = OUT_H - _PADDING - len(lines) * line_h
    else:
        ty = _PADDING

    for i, ln in enumerate(lines):
        y = ty + i * line_h
        x = _PADDING
        if layout.use_shadow:
            for dx, dy in ((2, 2), (3, 3)):
                d2.text(
                    (x + dx, y + dy),
                    ln,
                    font=font,
                    fill=(0, 0, 0, 230),
                )
        d2.text((x, y), ln, font=font, fill=fill)

    return out.convert("RGB")
