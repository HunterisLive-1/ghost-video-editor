"""Generate lavfi intro/outro MP4 stubs into ``assets/templates/intros`` (Phase 7.3)."""

from __future__ import annotations

import argparse
import platform
import subprocess
from pathlib import Path

from engine.ffmpeg_runner import get_ffmpeg_path
from engine.intro_catalog import intro_template_dir, load_intro_styles
from engine.worker import BaseWorker
from utils.logger import log


def _no_window_flags() -> int:
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def _lavfi_color_mp4(ffmpeg: Path, out: Path, color_hex: str, duration_s: float) -> None:
    """Solid color H.720p clip (no audio). ``color_hex`` like ``0x1e1e28``."""
    c = color_hex if color_hex.startswith("0x") else f"0x{color_hex.lstrip('#')}"
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={c}:s=1280x720:r=30",
        "-t",
        f"{duration_s:.3f}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "20",
        str(out),
    ]
    subprocess.run(
        cmd,
        check=True,
        creationflags=_no_window_flags(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )


# Intro / outro colors per style id (intros slightly lighter than outros).
_STYLE_COLORS: dict[str, tuple[str, str]] = {
    "graphite": ("0x1e1e28", "0x121218"),
    "amber": ("0x2a1a10", "0x1a1008"),
    "ocean": ("0x0d2138", "0x081428"),
    "paper": ("0xe6e2d8", "0xc8c4bc"),
    "violet": ("0x241835", "0x140c20"),
}


def generate_intro_assets(dest: Path | None = None) -> Path:
    """Write all intro/outro MP4s from manifest + color table. Returns output directory."""
    root = dest or intro_template_dir()
    root.mkdir(parents=True, exist_ok=True)
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg.is_file():
        raise RuntimeError(f"ffmpeg not found at {ffmpeg}")

    styles = load_intro_styles()
    if not styles:
        log.warning("intro manifest empty; nothing to generate")
        return root

    for s in styles:
        colors = _STYLE_COLORS.get(s.id)
        if not colors:
            log.warning("No color pair for intro style {!r}; skip", s.id)
            continue
        intro_c, outro_c = colors
        d_s = s.duration_ms / 1000.0
        intro_path = root / s.intro_file
        outro_path = root / s.outro_file
        log.info("Intro asset: {} -> {}", s.id, intro_path.name)
        _lavfi_color_mp4(ffmpeg, intro_path, intro_c, d_s)
        _lavfi_color_mp4(ffmpeg, outro_path, outro_c, d_s)
    return root


class IntroGenerateWorker(BaseWorker):
    """Background job: (re)build bundled intro/outro MP4 stubs."""

    def do_work(self) -> Path:
        self.emit_log("Generating intro/outro templates…")
        self.emit_progress(10)
        path = generate_intro_assets()
        self.emit_progress(100)
        self.emit_log(f"Done: {path}")
        return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Ghost Editor intro/outro lavfi stubs.")
    parser.add_argument(
        "--generate-all",
        action="store_true",
        help="Write MP4s into assets/templates/intros",
    )
    args = parser.parse_args()
    if args.generate_all:
        out = generate_intro_assets()
        print(f"Wrote templates to {out}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
