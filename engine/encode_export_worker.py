"""Re-encode a trimmed range from a source file using ``ExportPreset``.

Unlike ``TrimExportWorker`` (``-c copy``), this worker scales (optional)
and re-encodes video/audio. Progress uses ffmpeg ``-progress pipe:2``.
"""

from __future__ import annotations

import platform
import re
import subprocess
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from engine.audio_mix import any_solo_active, effective_muted, track_audio_filter
from engine.jl_cut import merge_jl_with_track_audio
from engine.cut_worker import TrimExportRequest
from engine.filter_builder import (
    build_keyframe_video_filters,
    clip_has_export_look_warnings,
)
from engine.export_presets import ContainerFormat, ExportPreset, VideoCodec
from engine.ffmpeg_runner import get_ffmpeg_path
from engine.pip_export import PipExportBundle
from engine.sticker_worker import overlay_clip_should_loop_for_export
from engine.project import TRACK_AUDIO, TRACK_OVERLAY, TRACK_VIDEO, Clip, TrackSettings
from engine.text_clip import TextClip, build_text_draw_vf_chain
from engine.worker import BaseWorker
from utils.logger import log
from utils.paths import APP_ROOT


@dataclass(frozen=True)
class EncodeExportRequest:
    trim: TrimExportRequest
    preset: ExportPreset
    audio_filter: str | None = None
    clip: Clip | None = None
    pip: PipExportBundle | None = None
    text_clips: tuple[TextClip, ...] = ()


@dataclass(frozen=True)
class TimelineMergeExportRequest:
    """Ordered VIDEO-track clips; optional AUDIO-track clips; per-track mixer."""

    clips: tuple[Clip, ...]
    preset: ExportPreset
    output_path: Path
    audio_clips: tuple[Clip, ...] = ()
    timeline_duration_ms: int = 0
    track_settings: tuple[tuple[str, TrackSettings], ...] = ()
    pip: PipExportBundle | None = None
    text_clips: tuple[TextClip, ...] = ()


_PROGRESS_RE = re.compile(r"^([A-Za-z_]+)=(.+)$")


def _no_window_flags() -> int:
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def _ms_to_ffmpeg_time(ms: int) -> str:
    ms = max(0, int(ms))
    total_s, frac_ms = divmod(ms, 1000)
    m, s = divmod(total_s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{frac_ms:03d}"


def _pip_overlay_xy(pip: PipExportBundle) -> tuple[str, str]:
    ps = pip.overlay_clip.pip_settings
    m = max(0, int(ps.margin))
    anchor = (ps.anchor or "br").lower()
    if anchor == "tl":
        return str(m), str(m)
    if anchor == "tr":
        return f"main_w-overlay_w-{m}", str(m)
    if anchor == "bl":
        return str(m), f"main_h-overlay_h-{m}"
    return f"main_w-overlay_w-{m}", f"main_h-overlay_h-{m}"


def _labeled_vf_chain(in_label: str, vf: str | None, out_label: str) -> str:
    if vf:
        return f"[{in_label}]{vf}[{out_label}]"
    return f"[{in_label}]format=yuv420p[{out_label}]"


def _join_vf_nodes(*parts: str | None) -> str | None:
    nodes = [p for p in parts if p]
    if not nodes:
        return None
    return ",".join(nodes)


def _vf_plus_text(
    base_vf: str | None,
    main_clip: Clip | None,
    text_clips: tuple[TextClip, ...],
) -> str | None:
    extra = build_text_draw_vf_chain(main_clip, text_clips)
    if extra:
        if base_vf:
            return f"{base_vf},{extra}"
        return extra
    return base_vf


def _build_cmd(req: EncodeExportRequest) -> list[str]:
    if req.pip is not None:
        return _build_pip_cmd(req)
    t = req.trim
    pre = req.preset
    ffmpeg = str(get_ffmpeg_path())

    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "info",
        "-ss",
        _ms_to_ffmpeg_time(t.source_in_ms),
        "-to",
        _ms_to_ffmpeg_time(t.source_out_ms),
        "-i",
        str(t.source_path),
    ]

    vf = _vf_plus_text(
        build_keyframe_video_filters(req.clip, pre),
        req.clip,
        req.text_clips,
    )
    if vf:
        cmd.extend(["-vf", vf])

    af = merge_jl_with_track_audio(req.audio_filter, req.clip)
    if af:
        cmd.extend(["-af", af])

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
    else:  # VP9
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

    cmd.extend(["-progress", "pipe:2", str(t.output_path)])
    return cmd


def _build_pip_cmd(req: EncodeExportRequest) -> list[str]:
    t = req.trim
    pre = req.preset
    pip = req.pip
    assert pip is not None
    ffmpeg = str(get_ffmpeg_path())
    ovl = pip.overlay_clip
    scale_f = max(0.05, min(0.95, float(ovl.pip_settings.scale)))
    x_expr, y_expr = _pip_overlay_xy(pip)
    en = (
        f"between(t\\,{pip.enable_start_s:.4f}\\,{pip.enable_end_s:.4f})"
    )

    main_vf = build_keyframe_video_filters(req.clip, pre, apply_preset_resolution=True)
    pip_vf = build_keyframe_video_filters(ovl, pre, apply_preset_resolution=False)

    loop_sticker = overlay_clip_should_loop_for_export(ovl)
    ov_need_s = max(0.05, pip.enable_end_s - pip.enable_start_s)
    loop_trim: str | None = None
    if loop_sticker:
        loop_trim = f"trim=duration={ov_need_s:.6f},setpts=PTS-STARTPTS"
    pip_src_vf = _join_vf_nodes(loop_trim, pip_vf)

    text_vf = build_text_draw_vf_chain(req.clip, req.text_clips)
    v_out = "outv"
    parts = [
        _labeled_vf_chain("0:v", main_vf, "bgm"),
        _labeled_vf_chain("1:v", pip_src_vf, "pippre"),
        f"[pippre][bgm]scale2ref=w=iw*{scale_f:.6f}:h=-1[pips][bg2]",
        f"[bg2][pips]overlay=x={x_expr}:y={y_expr}:enable='{en}'[{v_out}]",
    ]
    if text_vf:
        nxt = "outvtxt"
        parts.append(f"[{v_out}]{text_vf}[{nxt}]")
        v_out = nxt
    fc = ";".join(parts)

    cmd: list[str] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "info",
        "-ss",
        _ms_to_ffmpeg_time(t.source_in_ms),
        "-to",
        _ms_to_ffmpeg_time(t.source_out_ms),
        "-i",
        str(t.source_path),
    ]
    if loop_sticker:
        cmd.extend(["-stream_loop", "-1"])
    cmd.extend(
        [
            "-ss",
            _ms_to_ffmpeg_time(pip.overlay_source_in_ms),
            "-to",
            _ms_to_ffmpeg_time(pip.overlay_source_out_ms),
            "-i",
            str(ovl.source_path),
            "-filter_complex",
            fc,
            "-map",
            f"[{v_out}]",
            "-map",
            "0:a?",
        ]
    )

    af = merge_jl_with_track_audio(req.audio_filter, req.clip)
    if af:
        cmd.extend(["-af", af])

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

    cmd.extend(["-progress", "pipe:2", str(t.output_path)])
    return cmd


def _clip_duration_sec(c: Clip) -> float:
    return max(0.001, (c.source_out_ms - c.source_in_ms) / 1000.0)


def _adjacent_touching(a: Clip, b: Clip) -> bool:
    return a.timeline_end_ms == b.timeline_start_ms


def _ts_map(ts_tuple: tuple[tuple[str, TrackSettings], ...]) -> dict[str, TrackSettings]:
    if not ts_tuple:
        return {TRACK_VIDEO: TrackSettings(), TRACK_AUDIO: TrackSettings()}
    return {k: v for k, v in ts_tuple}


def _append_codec_and_progress(
    cmd: list[str], pre: ExportPreset, output_path: Path
) -> None:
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

    cmd.extend(["-progress", "pipe:2", str(output_path)])


def _build_timeline_merge_cmd(req: TimelineMergeExportRequest) -> tuple[list[str], int]:
    """Returns argv and estimated output duration in ms for progress."""
    clips = list(req.clips)
    aclips = list(req.audio_clips)
    pre = req.preset
    ts_d = _ts_map(req.track_settings)
    v_ts = ts_d.get(TRACK_VIDEO, TrackSettings())
    a_ts = ts_d.get(TRACK_AUDIO, TrackSettings())
    o_ts = ts_d.get(TRACK_OVERLAY, TrackSettings())
    solo = any_solo_active(v_ts, a_ts, o_ts)

    if pre.stream_copy:
        log.warning("Timeline merge forces re-encode; ignoring stream copy on preset")

    if len(clips) == 1:
        c = clips[0]
        af = track_audio_filter(v_ts, solo)
        inner = EncodeExportRequest(
            trim=TrimExportRequest(
                source_path=c.source_path,
                source_in_ms=c.source_in_ms,
                source_out_ms=c.source_out_ms,
                output_path=req.output_path,
            ),
            preset=pre,
            audio_filter=af,
            clip=c,
            pip=req.pip,
            text_clips=req.text_clips,
        )
        return _build_cmd(inner), c.source_out_ms - c.source_in_ms

    if clip_has_export_look_warnings(clips):
        log.warning(
            "Merged export with multiple clips ignores per-clip keyframes and color; "
            "use single-clip export to full bake."
        )

    ffmpeg = str(get_ffmpeg_path())
    cmd: list[str] = [ffmpeg, "-y", "-hide_banner", "-loglevel", "info"]

    for c in clips:
        cmd.extend(
            [
                "-ss",
                _ms_to_ffmpeg_time(c.source_in_ms),
                "-to",
                _ms_to_ffmpeg_time(c.source_out_ms),
                "-i",
                str(c.source_path),
            ]
        )
    for c in aclips:
        cmd.extend(
            [
                "-ss",
                _ms_to_ffmpeg_time(c.source_in_ms),
                "-to",
                _ms_to_ffmpeg_time(c.source_out_ms),
                "-i",
                str(c.source_path),
            ]
        )

    n = len(clips)
    parts: list[str] = []
    T_ms = int(round(_clip_duration_sec(clips[0]) * 1000))
    vcur = "0:v"
    acur = "0:a"

    for i in range(1, n):
        prev_c, cur_c = clips[i - 1], clips[i]
        vn = f"{i}:v"
        an = f"{i}:a"
        use_xfade = (
            prev_c.transition_out is not None and _adjacent_touching(prev_c, cur_c)
        )
        if use_xfade:
            assert prev_c.transition_out is not None
            tr = prev_c.transition_out
            Lprev = T_ms / 1000.0
            Li = _clip_duration_sec(cur_c)
            D = min(tr.duration_ms / 1000.0, Lprev * 0.95, Li * 0.95)
            D = max(0.05, D)
            offset = Lprev - D
            xname = tr.xfade_transition_name()
            outv = f"vx{i}"
            outa = f"ax{i}"
            parts.append(
                f"[{vcur}][{vn}]xfade=transition={xname}:duration={D:.4f}:offset={offset:.4f}[{outv}]"
            )
            parts.append(
                f"[{acur}][{an}]acrossfade=d={D:.4f}:c1=tri:c2=tri[{outa}]"
            )
            vcur, acur = outv, outa
            T_ms = int(round(T_ms + Li * 1000 - D * 1000))
        else:
            outv = f"cx{i}"
            outa = f"ca{i}"
            parts.append(
                f"[{vcur}][{acur}][{vn}][{an}]concat=n=2:v=1:a=1[{outv}][{outa}]"
            )
            vcur, acur = outv, outa
            T_ms += int(round(_clip_duration_sec(cur_c) * 1000))

    vf_tail = pre.video_filter()
    if vf_tail:
        parts.append(f"[{vcur}]{vf_tail}[fvout]")
        v_out_label = "fvout"
    else:
        v_out_label = vcur

    vid_af = track_audio_filter(v_ts, solo)
    if vid_af is None:
        parts.append(f"[{acur}]aformat=channel_layouts=stereo[a_vid_bus]")
    else:
        parts.append(f"[{acur}]{vid_af}[a_vid_bus]")

    V = len(clips)
    A = len(aclips)
    if A == 0:
        a_map_label = "a_vid_bus"
    else:
        if A == 1:
            j = 0
            idx = V + j
            d = max(0, int(aclips[j].timeline_start_ms))
            parts.append(
                f"[{idx}:a]aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[ar{j}];"
                f"[ar{j}]adelay={d}|{d}[a_aux_mix]"
            )
        else:
            mix_ins: list[str] = []
            for j in range(A):
                idx = V + j
                d = max(0, int(aclips[j].timeline_start_ms))
                parts.append(
                    f"[{idx}:a]aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[ar{j}];"
                    f"[ar{j}]adelay={d}|{d}[ad{j}]"
                )
                mix_ins.append(f"[ad{j}]")
            parts.append(
                f"{''.join(mix_ins)}amix=inputs={A}:normalize=0:duration=longest[a_aux_mix]"
            )
        aud_af = track_audio_filter(a_ts, solo)
        if aud_af is None:
            parts.append("[a_aux_mix]aformat=channel_layouts=stereo[a_aux_t]")
        else:
            parts.append(f"[a_aux_mix]{aud_af}[a_aux_t]")

        use_duck = (
            a_ts.duck_against_video
            and A > 0
            and not effective_muted(a_ts, solo)
        )
        if use_duck:
            thr = max(0.001, min(1.0, float(a_ts.duck_threshold)))
            # FFmpeg acompressor/sidechaincompress ratio is typically 1..20
            ratio = max(0.1, min(20.0, float(a_ts.duck_ratio)))
            att = max(0.1, min(2000.0, float(a_ts.duck_attack_ms)))
            rel = max(0.1, min(9000.0, float(a_ts.duck_release_ms)))
            parts.append(
                f"[a_aux_t][a_vid_bus]sidechaincompress=threshold={thr:.4f}:ratio={ratio:.2f}"
                f":attack={att:.1f}:release={rel:.1f}[a_aux_for_mix]"
            )
            aux_label = "a_aux_for_mix"
        else:
            aux_label = "a_aux_t"

        parts.append(
            f"[a_vid_bus][{aux_label}]amix=inputs=2:normalize=0:duration=first[a_out]"
        )
        a_map_label = "a_out"

    fc = ";".join(parts)
    cmd.extend(["-filter_complex", fc])
    cmd.extend(["-map", f"[{v_out_label}]", "-map", f"[{a_map_label}]"])

    _append_codec_and_progress(cmd, pre, req.output_path)
    return cmd, max(1, T_ms)


class TimelineMergeExportWorker(BaseWorker):
    """Export the VIDEO track as one file, using ``xfade`` / ``acrossfade`` where set."""

    def __init__(self, request: TimelineMergeExportRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request
        self._process: subprocess.Popen | None = None

    def request_cancel(self) -> None:
        super().request_cancel()
        proc = self._process
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def do_work(self) -> Path:
        req = self._request
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg.exists():
            raise RuntimeError(f"ffmpeg binary missing at {ffmpeg}")
        for c in req.clips:
            if not c.source_path.exists():
                raise FileNotFoundError(f"Source file not found: {c.source_path}")
        if req.pip is not None and not req.pip.overlay_clip.source_path.exists():
            raise FileNotFoundError(
                f"PiP source file not found: {req.pip.overlay_clip.source_path}"
            )
        for c in req.audio_clips:
            if not c.source_path.exists():
                raise FileNotFoundError(f"Source file not found: {c.source_path}")

        req.output_path.parent.mkdir(parents=True, exist_ok=True)

        cmd, duration_ms = _build_timeline_merge_cmd(req)
        log.info("TimelineMergeExport -> {}", req.output_path)
        log.debug("ffmpeg cmd: {}", " ".join(cmd))
        self.emit_log(f"Merging {len(req.clips)} clip(s) to {req.output_path.name}")

        self._process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_no_window_flags(),
            cwd=str(APP_ROOT),
        )

        tail: deque[str] = deque(maxlen=50)
        assert self._process.stderr is not None
        for raw in self._process.stderr:
            line = raw.rstrip("\r\n")
            if not line:
                continue

            match = _PROGRESS_RE.match(line)
            if match:
                key, value = match.group(1), match.group(2).strip()
                if key == "out_time_ms":
                    try:
                        out_us = int(value)
                        pct = int(100 * (out_us / 1000) / duration_ms)
                        self.emit_progress(min(99, pct))
                    except ValueError:
                        pass
                elif key == "progress" and value == "end":
                    self.emit_progress(100)
            else:
                tail.append(line)
                log.debug("ffmpeg: {}", line)

            if self.is_cancel_requested:
                try:
                    self._process.terminate()
                except Exception:
                    pass
                raise RuntimeError("Encode cancelled")

        return_code = self._process.wait()
        if return_code != 0:
            snippet = "\n".join(list(tail)[-10:]) or "ffmpeg failed with no stderr"
            raise RuntimeError(f"ffmpeg exited with code {return_code}\n{snippet}")

        if not req.output_path.exists() or req.output_path.stat().st_size == 0:
            raise RuntimeError(f"Output file was not created: {req.output_path}")

        self.emit_progress(100)
        log.info("TimelineMergeExport done: {}", req.output_path)
        return req.output_path


class EncodeExportWorker(BaseWorker):
    """Re-encode a time range with scaling and codec from ``ExportPreset``."""

    def __init__(self, request: EncodeExportRequest, parent=None) -> None:
        super().__init__(parent)
        self._request = request
        self._process: subprocess.Popen | None = None

    def request_cancel(self) -> None:
        super().request_cancel()
        proc = self._process
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def do_work(self) -> Path:
        req = self._request
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg.exists():
            raise RuntimeError(f"ffmpeg binary missing at {ffmpeg}")
        t = req.trim
        if not t.source_path.exists():
            raise FileNotFoundError(f"Source file not found: {t.source_path}")
        if req.pip is not None and not req.pip.overlay_clip.source_path.exists():
            raise FileNotFoundError(
                f"PiP source file not found: {req.pip.overlay_clip.source_path}"
            )

        t.output_path.parent.mkdir(parents=True, exist_ok=True)

        cmd = _build_cmd(req)
        log.info("EncodeExport -> {}", t.output_path)
        log.debug("ffmpeg cmd: {}", " ".join(cmd))
        self.emit_log(f"Encoding {t.source_path.name} ({req.preset.video_codec.value})")

        self._process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_no_window_flags(),
            cwd=str(APP_ROOT),
        )

        tail: deque[str] = deque(maxlen=50)
        duration_ms = t.duration_ms

        assert self._process.stderr is not None
        for raw in self._process.stderr:
            line = raw.rstrip("\r\n")
            if not line:
                continue

            match = _PROGRESS_RE.match(line)
            if match:
                key, value = match.group(1), match.group(2).strip()
                if key == "out_time_ms":
                    try:
                        out_us = int(value)
                        pct = int(100 * (out_us / 1000) / duration_ms)
                        self.emit_progress(pct)
                    except ValueError:
                        pass
                elif key == "progress" and value == "end":
                    self.emit_progress(100)
            else:
                tail.append(line)
                log.debug("ffmpeg: {}", line)

            if self.is_cancel_requested:
                try:
                    self._process.terminate()
                except Exception:
                    pass
                raise RuntimeError("Encode cancelled")

        return_code = self._process.wait()
        if return_code != 0:
            snippet = "\n".join(list(tail)[-10:]) or "ffmpeg failed with no stderr"
            raise RuntimeError(f"ffmpeg exited with code {return_code}\n{snippet}")

        if not t.output_path.exists() or t.output_path.stat().st_size == 0:
            raise RuntimeError(f"Output file was not created: {t.output_path}")

        self.emit_progress(100)
        log.info("EncodeExport done: {}", t.output_path)
        return t.output_path
