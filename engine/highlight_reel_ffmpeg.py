"""FFmpeg: concat multiple in-out ranges from one pre-trimmed input (Phase 11.2)."""

from __future__ import annotations

from pathlib import Path

from engine.export_presets import ContainerFormat, ExportPreset, VideoCodec
from engine.ffmpeg_runner import get_ffmpeg_path


def _ms_to_ffmpeg_time(ms: int) -> str:
    ms = max(0, int(ms))
    total_s, frac_ms = divmod(ms, 1000)
    m, s = divmod(total_s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{frac_ms:03d}"


def _append_codec(cmd: list[str], pre: ExportPreset, out: Path) -> None:
    crf = pre.crf()
    if pre.video_codec == VideoCodec.H264:
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                str(crf),
                "-pix_fmt",
                "yuv420p",
            ]
        )
    elif pre.video_codec == VideoCodec.HEVC:
        cmd.extend(
            [
                "-c:v",
                "libx265",
                "-crf",
                str(crf),
                "-tag:v",
                "hvc1",
                "-pix_fmt",
                "yuv420p",
            ]
        )
    else:
        cmd.extend(
            [
                "-c:v",
                "libvpx-vp9",
                "-crf",
                str(crf),
                "-b:v",
                "0",
                "-row-mt",
                "1",
            ]
        )
    if pre.container == ContainerFormat.WEBM:
        cmd.extend(["-c:a", "libopus", "-b:a", "128k"])
    else:
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])
    if pre.container == ContainerFormat.WEBM:
        cmd.extend(["-f", "webm"])
    cmd.extend(["-progress", "pipe:2", str(out)])


def build_highlight_reel_cmd(
    source: Path,
    source_in_ms: int,
    source_out_ms: int,
    ranges_ms: list[tuple[int, int]],
    output: Path,
    preset: ExportPreset,
) -> tuple[list[str], int]:
    """
    Ranges in ms in **[0, span)** where span = source_out - source_in
    (same coordinates as the extracted transcript chunk).
    """
    if not ranges:
        raise ValueError("highlight: no time ranges")
    sp = max(1, int(source_out_ms) - int(source_in_ms))
    t0 = _ms_to_ffmpeg_time(source_in_ms)
    t1 = _ms_to_ffmpeg_time(source_out_ms)
    ff = get_ffmpeg_path()
    parts: list[str] = []
    n = len(ranges)
    out_dur = 0
    for i, (a, b) in enumerate(ranges_ms):
        a0 = max(0, min(int(a), sp))
        b0 = max(a0 + 1, min(int(b), sp))
        ssec, esec = a0 / 1000.0, b0 / 1000.0
        out_dur += b0 - a0
        parts.append(
            f"[0:v]trim=start={ssec:.4f}:end={esec:.4f},setpts=PTS-STARTPTS[v{i}]"
        )
        parts.append(
            f"[0:a]atrim=start={ssec:.4f}:end={esec:.4f},asetpts=PTS-STARTPTS[a{i}]"
        )
    vcat = "".join(f"[v{i}]" for i in range(n))
    acat = "".join(f"[a{i}]" for i in range(n))
    parts.append(f"{vcat}{acat}concat=n={n}:v=1:a=1[outv][outa]")
    vf = preset.video_filter()
    if vf:
        parts.append(f"[outv]{vf}[fv]")
        v_out = "fv"
    else:
        v_out = "outv"
    fc = ";".join(parts)
    cmd: list[str] = [
        str(ff),
        "-y",
        "-hide_banner",
        "-loglevel",
        "info",
        "-ss",
        t0,
        "-to",
        t1,
        "-i",
        str(source),
        "-filter_complex",
        fc,
        "-map",
        f"[{v_out}]",
        "-map",
        "[outa]",
    ]
    _append_codec(cmd, preset, output)
    return cmd, max(1, out_dur)
