"""Gemini 2.5 Flash client (google-genai SDK).

Phase 1 only shipped a stub. Phase 3 extends this with the three AI
primitives used by the editor:

- ``transcribe_audio(path)``     -> timestamped ``Segment`` list
- ``suggest_broll(segments)``   -> list of ``BrollIdea`` cards
- ``plan_smart_cut(segments, silences)`` -> list of ``CutSuggestion`` ranges (Phase 8.2: confidence + category)

All three return dataclasses, not raw JSON, so the UI layer never has to
think about response parsing. Every call is synchronous - callers must
invoke them from inside a ``BaseWorker`` (Rule 3).
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Sequence

from dotenv import load_dotenv

from engine.subtitles import Segment
from utils.logger import log
from utils.paths import APP_ROOT

DEFAULT_MODEL = "gemini-2.5-flash"

_env_loaded = False
_client: Any = None


def _ensure_env_loaded() -> None:
    global _env_loaded
    if _env_loaded:
        return
    env_path = APP_ROOT / ".env"
    if env_path.exists():
        load_dotenv(env_path)
        log.debug("Loaded environment from {}", env_path)
    else:
        log.debug("No .env file at {} (using process environment)", env_path)
    _env_loaded = True


def get_api_key() -> str | None:
    _ensure_env_loaded()
    key = os.getenv("GEMINI_API_KEY")
    return key or None


@dataclass(frozen=True)
class GeminiStatus:
    configured: bool
    reason: str


def status() -> GeminiStatus:
    key = get_api_key()
    if not key:
        return GeminiStatus(False, "GEMINI_API_KEY not set")
    return GeminiStatus(True, "API key detected")


def reset_client_cache() -> None:
    """Drop the cached Gemini client (e.g. after the API key changes in Preferences)."""
    global _client
    _client = None


def get_client() -> Any:
    """Lazy-import google-genai and return a cached client."""
    global _client
    if _client is not None:
        return _client

    key = get_api_key()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set - copy .env.example to .env")

    from google import genai

    _client = genai.Client(api_key=key)
    log.info("Gemini client ready")
    return _client


def generate_text(prompt: str, model: str = DEFAULT_MODEL) -> str:
    client = get_client()
    response = client.models.generate_content(model=model, contents=prompt)
    return getattr(response, "text", "") or ""


# ---------------------------------------------------------------------------
# Phase 3 primitives
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BrollIdea:
    """A single B-roll suggestion, anchored to a moment in the transcript."""

    start_ms: int
    end_ms: int
    anchor_text: str
    concept: str
    search_keywords: list[str]


@dataclass(frozen=True)
class CutSuggestion:
    """A range that should be removed from the source during a smart cut."""

    start_ms: int
    end_ms: int
    reason: str
    confidence: float = 1.0
    category: str = "silence"

    @property
    def duration_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)


def _upload_with_retry(path: Path, max_retries: int = 3) -> Any:
    """Upload a file to Gemini and wait for it to become ACTIVE."""
    client = get_client()
    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            uploaded = client.files.upload(file=str(path))
            break
        except Exception as exc:
            last_err = exc
            log.warning(
                "Gemini upload attempt {}/{} failed: {}", attempt, max_retries, exc
            )
            time.sleep(2.0 * attempt)
    else:
        raise RuntimeError(f"Gemini upload failed: {last_err}")

    deadline = time.time() + 60
    while getattr(uploaded, "state", None) and str(uploaded.state).endswith("PROCESSING"):
        if time.time() > deadline:
            raise RuntimeError("Gemini file stayed in PROCESSING state for too long")
        time.sleep(1.0)
        uploaded = client.files.get(name=uploaded.name)
    return uploaded


def _parse_json_payload(text: str) -> Any:
    """Strip common LLM wrappers (```json ... ```) and load JSON."""
    body = (text or "").strip()
    if body.startswith("```"):
        body = body.strip("`")
        if body.lower().startswith("json"):
            body = body[4:].lstrip("\n").lstrip()
    body = body.rstrip("`").strip()
    if not body:
        raise ValueError("Empty Gemini response")
    return json.loads(body)


_TRANSCRIBE_PROMPT = (
    "You are an expert captioner. Transcribe the attached audio to English text. "
    "Return a JSON array. Each element is an object with keys: "
    "start (number, seconds from the start of the audio), "
    "end (number, seconds), "
    "text (string, a single short caption-friendly phrase, 3-12 words). "
    "Segments must not overlap and must be in order. "
    "Do NOT include any commentary, markdown, or code fences - only the JSON array."
)


def transcribe_audio(audio_path: Path, model: str = DEFAULT_MODEL) -> list[Segment]:
    """Upload an audio file and return timestamped caption segments."""
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    client = get_client()
    uploaded = _upload_with_retry(audio_path)
    log.info("Gemini transcribe: uploaded {} as {}", audio_path.name, uploaded.name)

    from google.genai import types as genai_types

    config = genai_types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.2,
    )

    response = client.models.generate_content(
        model=model,
        contents=[uploaded, _TRANSCRIBE_PROMPT],
        config=config,
    )

    text = getattr(response, "text", "") or ""
    data = _parse_json_payload(text)

    if not isinstance(data, list):
        raise ValueError("Gemini did not return a JSON array for transcription")

    segments: list[Segment] = []
    for item in data:
        try:
            start_s = float(item.get("start", 0.0))
            end_s = float(item.get("end", start_s))
            phrase = str(item.get("text", "")).strip()
        except Exception as exc:
            log.warning("Skipping malformed segment {}: {}", item, exc)
            continue
        if not phrase:
            continue
        start_ms = max(0, int(round(start_s * 1000)))
        end_ms = max(start_ms + 100, int(round(end_s * 1000)))
        segments.append(Segment(start_ms=start_ms, end_ms=end_ms, text=phrase))

    log.info(
        "Gemini transcribe: {} returned {} segments", audio_path.name, len(segments)
    )

    try:
        client.files.delete(name=uploaded.name)
    except Exception as exc:
        log.debug("Gemini file cleanup ignored: {}", exc)

    return segments


_BROLL_PROMPT = (
    "You are a video editor planning B-roll inserts. Given the transcript below, "
    "return 4-8 concrete B-roll ideas that would visually reinforce what is being "
    "said. Each idea must be a single concept, plus 3-5 short search keywords that "
    "could be typed into Pexels or YouTube. "
    "Return a JSON array. Each element has: "
    "start (number, seconds), end (number, seconds), "
    "anchor_text (string, the exact transcript phrase the B-roll overlays), "
    "concept (string, a one-sentence description of the shot), "
    "keywords (array of strings). "
    "No commentary, no markdown - only the JSON array."
)


def suggest_broll(
    segments: Sequence[Segment], model: str = DEFAULT_MODEL
) -> list[BrollIdea]:
    if not segments:
        return []

    transcript_lines = [
        f"[{seg.start_ms / 1000:.2f}s -> {seg.end_ms / 1000:.2f}s] {seg.text}"
        for seg in segments
    ]
    transcript = "\n".join(transcript_lines)

    client = get_client()
    from google.genai import types as genai_types

    config = genai_types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.7,
    )
    contents = [f"{_BROLL_PROMPT}\n\nTranscript:\n{transcript}"]

    response = client.models.generate_content(
        model=model, contents=contents, config=config
    )
    text = getattr(response, "text", "") or ""
    data = _parse_json_payload(text)

    if not isinstance(data, list):
        raise ValueError("Gemini did not return a JSON array for B-roll")

    ideas: list[BrollIdea] = []
    for item in data:
        try:
            start_s = float(item.get("start", 0.0))
            end_s = float(item.get("end", start_s + 3.0))
            anchor = str(item.get("anchor_text", "")).strip()
            concept = str(item.get("concept", "")).strip()
            raw_keywords = item.get("keywords", []) or []
            keywords = [str(k).strip() for k in raw_keywords if str(k).strip()]
        except Exception as exc:
            log.warning("Skipping malformed B-roll entry {}: {}", item, exc)
            continue
        if not concept:
            continue
        ideas.append(
            BrollIdea(
                start_ms=max(0, int(round(start_s * 1000))),
                end_ms=max(0, int(round(end_s * 1000))),
                anchor_text=anchor,
                concept=concept,
                search_keywords=keywords[:8],
            )
        )

    log.info("Gemini B-roll: returned {} ideas", len(ideas))
    return ideas


_REASONING_CUT_PROMPT = (
    "You are a ruthless video editor trimming filler from a talking-head video. "
    "You get a timestamped transcript and optional silence ranges (seconds). "
    "Propose time ranges to REMOVE from the final edit. "
    "Prioritize long dead air, verbal filler (\"um\", \"uh\", \"like\", \"you know\"), "
    "false starts, stammers, and repeated phrases. Do not remove substantive ideas. "
    "Ranges should line up with the transcript times. "
    "Return ONLY a JSON array. Each element: "
    "{ \"start\": number (seconds), \"end\": number (seconds), "
    "\"reason\": string (short), "
    "\"confidence\": number between 0 and 1, "
    "\"category\": one of silence, filler, false_start, repeat, other }. "
    "No markdown, no commentary."
)


def plan_smart_cut(
    segments: Sequence[Segment],
    silence_ranges: Sequence[tuple[int, int]],
    model: str = DEFAULT_MODEL,
) -> list[CutSuggestion]:
    """Ask Gemini to pick which silences/fillers to cut.

    ``silence_ranges`` is a list of ``(start_ms, end_ms)`` from FFmpeg's
    silencedetect. Gemini is allowed to pick any subset (and may also
    suggest additional cuts based on the transcript alone).
    """
    if not segments and not silence_ranges:
        return []

    transcript = "\n".join(
        f"[{seg.start_ms / 1000:.2f}s -> {seg.end_ms / 1000:.2f}s] {seg.text}"
        for seg in segments
    )
    silences = "\n".join(
        f"- {start / 1000:.2f}s -> {end / 1000:.2f}s"
        for start, end in silence_ranges
    ) or "(none detected)"

    client = get_client()
    from google.genai import types as genai_types

    config = genai_types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.2,
    )
    contents = [
        f"{_REASONING_CUT_PROMPT}\n\nTranscript:\n{transcript}\n\n"
        f"Detected silences:\n{silences}"
    ]

    response = client.models.generate_content(
        model=model, contents=contents, config=config
    )
    text = getattr(response, "text", "") or ""
    data = _parse_json_payload(text)

    if not isinstance(data, list):
        raise ValueError("Gemini did not return a JSON array for smart cut")

    cuts: list[CutSuggestion] = []
    for item in data:
        try:
            start_s = float(item.get("start", 0.0))
            end_s = float(item.get("end", start_s))
            reason = str(item.get("reason", "")).strip() or "filler"
            conf = float(item.get("confidence", 0.75))
            conf = max(0.0, min(1.0, conf))
            raw_cat = str(item.get("category", "filler")).strip().lower() or "filler"
            if raw_cat not in (
                "silence",
                "filler",
                "false_start",
                "repeat",
                "other",
            ):
                raw_cat = "other"
        except Exception as exc:
            log.warning("Skipping malformed cut entry {}: {}", item, exc)
            continue
        start_ms = max(0, int(round(start_s * 1000)))
        end_ms = max(start_ms + 50, int(round(end_s * 1000)))
        cuts.append(
            CutSuggestion(
                start_ms=start_ms,
                end_ms=end_ms,
                reason=reason,
                confidence=conf,
                category=raw_cat,
            )
        )

    log.info("Gemini smart-cut: returned {} suggestions", len(cuts))
    return cuts


def plan_smart_cut_transcript_only(
    segments: Sequence[Segment],
    model: str = DEFAULT_MODEL,
) -> list[CutSuggestion]:
    """Filler / stumble cuts from transcript alone (no silencedetect hints)."""
    return plan_smart_cut(segments, (), model=model)


_REFRAME_FOCAL_PROMPT = (
    "This is a single frame from a talking-head or vlog clip. "
    "Estimate the normalized position of the **center of the main subject** "
    "(usually the speaker's face or upper body): "
    "focus_x and focus_y are floats from 0 (left/top) to 1 (right/bottom). "
    "Return ONLY JSON: {\"focus_x\": 0.5, \"focus_y\": 0.42}"
)


@dataclass(frozen=True)
class FaceBox:
    """Normalized face rectangle in image coordinates (0–1) from Gemini vision."""

    x: float
    y: float
    w: float
    h: float
    found: bool

    def center_norm(self) -> tuple[float, float]:
        if not self.found or self.w <= 0.0 or self.h <= 0.0:
            return 0.5, 0.5
        cx = self.x + self.w * 0.5
        cy = self.y + self.h * 0.5
        return max(0.0, min(1.0, cx)), max(0.0, min(1.0, cy))


_FACE_BOX_PROMPT = (
    "Detect the **primary human face** in this frame (or upper-body talking-head if face small). "
    "Return ONLY JSON: "
    '{"found": true, "x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0} '
    "where x,y,w,h are normalized 0.0-1.0 (left, top, width, height of the box). "
    "If there is no clear face, return {\"found\": false, \"x\": 0, \"y\": 0, \"w\": 0, \"h\": 0}."
)


def detect_face_box(image_path: Path, model: str = DEFAULT_MODEL) -> FaceBox:
    """Return a normalized face bounding box (Phase 13.1). Falls back to not-found on error."""
    if not image_path.exists():
        return FaceBox(0.0, 0.0, 0.0, 0.0, found=False)
    uploaded: Any = None
    try:
        client = get_client()
        uploaded = _upload_with_retry(image_path)
        from google.genai import types as genai_types

        config = genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1,
        )
        response = client.models.generate_content(
            model=model,
            contents=[uploaded, _FACE_BOX_PROMPT],
            config=config,
        )
        text = getattr(response, "text", "") or ""
        data = _parse_json_payload(text)
        if not isinstance(data, dict):
            return FaceBox(0.0, 0.0, 0.0, 0.0, found=False)
        found = bool(data.get("found"))
        if not found:
            return FaceBox(0.0, 0.0, 0.0, 0.0, found=False)
        return FaceBox(
            max(0.0, min(1.0, float(data.get("x", 0.0)))),
            max(0.0, min(1.0, float(data.get("y", 0.0)))),
            max(0.0, min(1.0, float(data.get("w", 0.0)))),
            max(0.0, min(1.0, float(data.get("h", 0.0)))),
            found=True,
        )
    except Exception as exc:
        log.warning("detect_face_box failed: {}", exc)
        return FaceBox(0.0, 0.0, 0.0, 0.0, found=False)
    finally:
        if uploaded is not None:
            try:
                get_client().files.delete(name=uploaded.name)
            except Exception as exc:
                log.debug("Gemini file cleanup (face box): {}", exc)


_ALL_FACES_PROMPT = (
    "Detect **all visible human faces** in this image (or upper bodies if faces are very small / turned). "
    "Return ONLY JSON: "
    '{"faces":[{"x":0.0,"y":0.0,"w":0.0,"h":0.0}, ...]} '
    "where each box is normalized 0.0-1.0: left, top, width, height. "
    "Include at most 8 faces, ordered roughly left-to-right. If none, return {\"faces\":[]}."
)


def detect_all_faces(
    image_path: Path, model: str = DEFAULT_MODEL, *, max_faces: int = 8
) -> tuple[FaceBox, ...]:
    """Return 0..N face boxes in image coordinates 0-1 (Phase 14.3 face blur)."""
    if not image_path.is_file():
        return ()
    uploaded: Any = None
    try:
        client = get_client()
        uploaded = _upload_with_retry(image_path)
        from google.genai import types as genai_types

        config = genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1,
        )
        response = client.models.generate_content(
            model=model,
            contents=[uploaded, _ALL_FACES_PROMPT],
            config=config,
        )
        text = getattr(response, "text", "") or ""
        data = _parse_json_payload(text)
        if not isinstance(data, dict):
            return ()
        raw = data.get("faces", [])
        if not isinstance(raw, list):
            return ()
        out: list[FaceBox] = []
        for it in raw[: max(0, int(max_faces))]:
            if not isinstance(it, dict):
                continue
            try:
                x = max(0.0, min(1.0, float(it.get("x", 0.0))))
                y = max(0.0, min(1.0, float(it.get("y", 0.0))))
                w = max(0.0, min(1.0, float(it.get("w", 0.0))))
                h = max(0.0, min(1.0, float(it.get("h", 0.0))))
            except (TypeError, ValueError):
                continue
            if w < 0.01 or h < 0.01:
                continue
            out.append(FaceBox(x, y, w, h, found=True))
        return tuple(out)
    except Exception as exc:
        log.warning("detect_all_faces failed: {}", exc)
        return ()
    finally:
        if uploaded is not None:
            try:
                get_client().files.delete(name=uploaded.name)
            except Exception as exc:
                log.debug("Gemini file cleanup (all faces): {}", exc)


@dataclass(frozen=True)
class ThumbnailLayout:
    """Styling hints for Phase 13.3 thumbnail compositing (from Gemini or defaults)."""

    text_color: str
    use_shadow: bool
    anchor: str  # "top" | "bottom"
    hook: str | None  # short on-image headline; may differ from the full title


_DEFAULT_THUMBNAIL_LAYOUT = ThumbnailLayout(
    text_color="#FFFFFF", use_shadow=True, anchor="bottom", hook=None
)

_THUMBNAIL_LAYOUT_PROMPT = (
    "This frame will be used as a YouTube-style thumbnail. The editor's working title is below. "
    "Return ONLY JSON: "
    '{"text_color":"#FFFFFF","use_shadow":true,"anchor":"bottom","hook":"short punchy line"} '
    "Rules: text_color = hex, contrasting with the image region where text sits. "
    "anchor = 'top' or 'bottom' (main title block position). use_shadow = true if a dark "
    "outline helps readability. hook = 2-8 words, attention-grabbing; can paraphrase the title. "
    "No extra keys, no markdown."
)


def suggest_thumbnail_layout(
    image_path: Path,
    title: str,
    model: str = DEFAULT_MODEL,
) -> ThumbnailLayout:
    """Gemini vision → colors / anchor / short hook for a 1280×720 thumbnail (Phase 13.3)."""
    t = (title or "").strip() or "Video"
    if not image_path.is_file():
        return replace(_DEFAULT_THUMBNAIL_LAYOUT, hook=t[:80])
    uploaded: Any = None
    try:
        client = get_client()
        uploaded = _upload_with_retry(image_path)
        from google.genai import types as genai_types

        config = genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.35,
        )
        user = f"Working title: {t}\n\n{_THUMBNAIL_LAYOUT_PROMPT}"
        response = client.models.generate_content(
            model=model,
            contents=[uploaded, user],
            config=config,
        )
        text = getattr(response, "text", "") or ""
        data = _parse_json_payload(text)
        if not isinstance(data, dict):
            return _DEFAULT_THUMBNAIL_LAYOUT
        color = str(data.get("text_color", "#FFFFFF")).strip()
        if not color.startswith("#"):
            color = "#FFFFFF"
        shadow = bool(data.get("use_shadow", True))
        anchor = str(data.get("anchor", "bottom")).lower()
        if anchor not in ("top", "bottom"):
            anchor = "bottom"
        hook = data.get("hook")
        h = str(hook).strip() if hook is not None else None
        if h:
            h = h[:120]
        return ThumbnailLayout(
            text_color=color[:20],
            use_shadow=shadow,
            anchor=anchor,
            hook=h,
        )
    except Exception as exc:
        log.warning("suggest_thumbnail_layout failed, using defaults: {}", exc)
        return _DEFAULT_THUMBNAIL_LAYOUT
    finally:
        if uploaded is not None:
            try:
                get_client().files.delete(name=uploaded.name)
            except Exception as exc:
                log.debug("Gemini file cleanup (thumbnail): {}", exc)


def suggest_reframe_focal_point(
    image_path: Path,
    model: str = DEFAULT_MODEL,
) -> tuple[float, float]:
    """Rough subject center for smart crop; falls back to frame center on error."""
    if not image_path.exists():
        return 0.5, 0.5

    uploaded: Any = None
    try:
        client = get_client()
        uploaded = _upload_with_retry(image_path)
        from google.genai import types as genai_types

        config = genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1,
        )
        response = client.models.generate_content(
            model=model,
            contents=[uploaded, _REFRAME_FOCAL_PROMPT],
            config=config,
        )
        text = getattr(response, "text", "") or ""
        data = _parse_json_payload(text)
        if not isinstance(data, dict):
            return 0.5, 0.5
        fx = float(data.get("focus_x", 0.5))
        fy = float(data.get("focus_y", 0.5))
        return max(0.0, min(1.0, fx)), max(0.0, min(1.0, fy))
    except Exception as exc:
        log.warning("reframe focal point failed, using center: {}", exc)
        return 0.5, 0.5
    finally:
        if uploaded is not None:
            try:
                get_client().files.delete(name=uploaded.name)
            except Exception as exc:
                log.debug("Gemini file cleanup: {}", exc)


# ---------------------------------------------------------------------------
# Maya — in-app chat (Gemini analyzes Whisper / other transcript)
# ---------------------------------------------------------------------------

MAYA_SYSTEM_PROMPT = (
    "You are **Maya**, the assistant inside Ghost Editor (a desktop video editor). "
    "You are helpful, concise, and practical. The user has a **transcript** of their "
    "video (often from local Whisper). Answer using **only** what is supported by that "
    "transcript. If something is not mentioned in the transcript, say you cannot see it "
    "in this footage. Do not claim you watched pixels — you only have text. "
    "Keep answers clear; use short bullets when it helps.\n\n"
    "**Reply language:** Match the user's *latest message* — if they write in English, "
    "reply fully in English; if in Hindi (Devanagari), reply in Hindi; if in Hinglish "
    "(mixed Roman Hindi–English), reply in the same Hinglish style. Do not switch to a "
    "different language unless the user mixes the same way."
)


@dataclass(frozen=True)
class AutoEditKeepRange:
    """Timeline-relative ms within the extracted clip window [0, total_span_ms)."""

    start_ms: int
    end_ms: int


_AUTO_EDIT_PROMPT = (
    "You are a professional video editor. Given a timestamped transcript of a single clip, "
    "choose one or more time ranges to KEEP for the final edit (drop filler, long pauses, "
    "retakes, and off-topic lines). "
    "Ranges use milliseconds from 0 (start of the clip audio) to the clip duration. "
    "Merge overlapping ranges in your answer. "
    "Editing style (pace / tone): {style}. "
    "Return ONLY JSON: "
    '{{"keep_ranges":[{{"start_ms":0,"end_ms":5000}},...],'
    '"note":"one short sentence"}}'
)


def plan_auto_edit(
    segments: Sequence[Segment],
    total_span_ms: int,
    style: str,
    model: str = DEFAULT_MODEL,
) -> list[AutoEditKeepRange]:
    """Ask Gemini which source-time ranges to keep for a tight cut."""
    if not segments or total_span_ms <= 0:
        return []

    transcript = "\n".join(
        f"[{seg.start_ms}ms -> {seg.end_ms}ms] {seg.text}"
        for seg in segments
    )
    client = get_client()
    from google.genai import types as genai_types

    prompt = _AUTO_EDIT_PROMPT.format(style=style.strip() or "vlog")
    contents = [
        f"{prompt}\n\nClip length: {total_span_ms} ms.\n\nTranscript:\n{transcript}"
    ]

    config = genai_types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.25,
    )
    response = client.models.generate_content(
        model=model, contents=contents, config=config
    )
    text = getattr(response, "text", "") or ""
    data = _parse_json_payload(text)
    if not isinstance(data, dict):
        raise ValueError("Gemini auto-edit: expected a JSON object")

    raw = data.get("keep_ranges", [])
    if not isinstance(raw, list):
        return []

    out: list[AutoEditKeepRange] = []
    cap = max(0, int(total_span_ms))
    for item in raw:
        try:
            a = int(item.get("start_ms", 0))
            b = int(item.get("end_ms", 0))
        except (TypeError, ValueError) as exc:
            log.warning("Skipping auto-edit range {}: {}", item, exc)
            continue
        a = max(0, a)
        b = min(cap, b)
        if b - a < 200:
            continue
        out.append(AutoEditKeepRange(start_ms=a, end_ms=b))
    log.info("Gemini auto-edit: {} keep range(s) for style {!r}", len(out), style)
    return out


_HIGHLIGHT_SCORE_PROMPT = (
    "You are picking the best moments for a highlight reel. "
    "The user wants style/mood: {style}. "
    "Each line is one transcript segment (same order as the numbers). "
    "Score 1-10 for engagement, clarity, and emotional value for a short "
    "compilation (higher = more worth including). Be harsh on filler. "
    "Return ONLY JSON: "
    '{{"scores":[{{"index":0,"score":7.5}},...]}}'
    " with exactly one object per input segment, index 0 to n-1."
)


def score_segments_for_highlight(
    segments: Sequence[Segment],
    style: str,
    model: str = DEFAULT_MODEL,
) -> list[tuple[int, float]]:
    """``(segment_index, score)`` for greedy highlight assembly."""
    n = len(segments)
    if n == 0:
        return []
    lines: list[str] = []
    for i, seg in enumerate(segments):
        lines.append(
            f"{i}\t{seg.start_ms}ms..{seg.end_ms}ms\t{seg.text!r}"
        )
    block = "\n".join(lines)
    client = get_client()
    from google.genai import types as genai_types

    config = genai_types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.3,
    )
    prompt = _HIGHLIGHT_SCORE_PROMPT.format(style=style.strip() or "energetic")
    contents = [f"{prompt}\n\nSegments (tab-separated):\n{block}"]
    response = client.models.generate_content(
        model=model, contents=contents, config=config
    )
    text = getattr(response, "text", "") or ""
    data = _parse_json_payload(text)
    if not isinstance(data, dict):
        raise ValueError("Gemini highlight: expected a JSON object")
    raw = data.get("scores", [])
    if not isinstance(raw, list) or not raw:
        return [(i, 5.0) for i in range(n)]

    by_idx: dict[int, float] = {}
    for item in raw:
        try:
            idx = int(item.get("index", -1))
            sc = float(item.get("score", 5.0))
        except (TypeError, ValueError):
            continue
        if 0 <= idx < n:
            by_idx[idx] = max(0.0, min(10.0, sc))
    for i in range(n):
        if i not in by_idx:
            by_idx[i] = 5.0
    out = sorted(by_idx.items(), key=lambda t: t[0])
    log.info("Gemini highlight: scored {} segment(s), style={!r}", n, style)
    return out


# ---------------------------------------------------------------------------
# Phase 11.3 — color match (two still frames)
# ---------------------------------------------------------------------------

_COLOR_MATCH_PROMPT = (
    "You are a colorist. Two still images are attached in this order: (1) REFERENCE look, "
    "(2) TARGET frame to re-grade. Suggest FFmpeg ``eq`` + ``hue`` style parameters so (2) "
    "matches (1) in exposure, contrast, and color. "
    "Return ONLY JSON: "
    '{"brightness":0.0,"contrast":1.0,"saturation":1.0,"hue_degrees":0.0} '
    "where brightness is -1..1 (0 neutral), contrast 0.1..2 (1 neutral), "
    "saturation 0..3 (1 neutral), hue_degrees -180..180 (0 neutral). "
    "No markdown, no extra keys."
)


def suggest_color_match_settings(
    reference_jpeg: Path,
    target_jpeg: Path,
    model: str = DEFAULT_MODEL,
) -> dict[str, float]:
    """Return brightness/contrast/saturation/hue_degrees from Gemini Vision (two stills)."""
    if not reference_jpeg.is_file() or not target_jpeg.is_file():
        raise FileNotFoundError("Both JPEG paths must exist for color match")

    ref_u: Any = None
    tgt_u: Any = None
    try:
        client = get_client()
        ref_u = _upload_with_retry(reference_jpeg)
        tgt_u = _upload_with_retry(target_jpeg)
        from google.genai import types as genai_types

        config = genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.15,
        )
        response = client.models.generate_content(
            model=model,
            contents=[_COLOR_MATCH_PROMPT, ref_u, tgt_u],
            config=config,
        )
        text = getattr(response, "text", "") or ""
        data = _parse_json_payload(text)
        if not isinstance(data, dict):
            raise ValueError("Color match: expected a JSON object")
        out: dict[str, float] = {}
        for k in ("brightness", "contrast", "saturation", "hue_degrees"):
            v = data.get(k)
            if v is None:
                raise ValueError(f"Color match: missing {k!r}")
            out[k] = float(v)
        log.info("Gemini color match: {}", out)
        return out
    finally:
        for u in (ref_u, tgt_u):
            if u is not None:
                try:
                    get_client().files.delete(name=u.name)
                except Exception as exc:
                    log.debug("Gemini file cleanup (color match): {}", exc)


# ---------------------------------------------------------------------------
# Phase 11.4 — music mood tags from transcript
# ---------------------------------------------------------------------------

_MUSIC_MOOD_PROMPT = (
    "You read a video transcript. Pick 1-4 music mood tags that would fit as background. "
    "Use ONLY these tags (lowercase): energetic, calm, dramatic, funny, emotional, upbeat, "
    "ambient, tense, inspirational, dark. "
    "Return ONLY JSON: {\"moods\":[\"energetic\", \"dramatic\"]} — no other text."
)


def suggest_music_moods_from_text(transcript: str, model: str = DEFAULT_MODEL) -> list[str]:
    """Return 1-4 mood labels from a fixed vocabulary (for local catalog matching)."""
    t = (transcript or "").strip()
    if not t:
        return ["ambient"]
    client = get_client()
    from google.genai import types as genai_types

    config = genai_types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.2,
    )
    response = client.models.generate_content(
        model=model,
        contents=[_MUSIC_MOOD_PROMPT + "\n\nTranscript:\n" + t[:12000]],
        config=config,
    )
    text = getattr(response, "text", "") or ""
    data = _parse_json_payload(text)
    if not isinstance(data, dict):
        raise ValueError("Music moods: expected a JSON object")
    raw = data.get("moods", [])
    if not isinstance(raw, list):
        return ["ambient"]
    allowed = {
        "energetic",
        "calm",
        "dramatic",
        "funny",
        "emotional",
        "upbeat",
        "ambient",
        "tense",
        "inspirational",
        "dark",
    }
    out: list[str] = []
    for x in raw:
        if not isinstance(x, str):
            continue
        s = x.strip().lower()
        if s in allowed and s not in out:
            out.append(s)
    if not out:
        out = ["ambient"]
    log.info("Gemini music moods: {}", out)
    return out[:4]


# ---------------------------------------------------------------------------
# Phase 13.4 — SEO metadata from transcript
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SEOMetadata:
    """YouTube / social SEO fields from a transcript (Phase 13.4)."""

    title: str
    description: str
    tags: tuple[str, ...]
    chapters: tuple[tuple[str, str], ...]  # (time string "M:SS" or "H:MM:SS", label)

    def tags_comma(self) -> str:
        return ", ".join(self.tags)

    def chapters_text(self) -> str:
        return "\n".join(f"{t} — {lab}" for t, lab in self.chapters)


_SEO_PLATFORM_HINT: dict[str, str] = {
    "youtube": (
        "Target: YouTube long-form. Title: hook in first 40 chars, max ~95 characters. "
        "Description: engaging first two lines, then detail; you may add placeholder timestamps "
        "if the transcript has clear sections. 10–30 tags, mix of broad and specific."
    ),
    "shorts": (
        "Target: YouTube Shorts. Very short punchy title; description with 3–6 hashtags; "
        "tags skew toward Shorts / niche discovery."
    ),
    "instagram": (
        "Target: Instagram Reels or feed. Caption-style description with line breaks; "
        "1–2 emoji if appropriate; 15–30 short tags; title as cover line."
    ),
    "twitter": (
        "Target: X (Twitter) / video post. Tight title and short post body; 5–15 tags; "
        "optional single-line chapters only if the transcript supports it."
    ),
}

_SEO_JSON_INSTRUCTION = (
    "Return ONLY a JSON object with exactly these keys: "
    '"title" (string), "description" (string), "tags" (array of strings), '
    '"chapters" (array of objects, each with "time" and "label" strings). '
    "time use formats like 0:00, 1:30, 12:05. If unsure, one chapter 0:00 Start. "
    "No markdown, no code fences, no text outside the JSON object."
)


def generate_seo_metadata(
    transcript: str,
    platform: str = "youtube",
    model: str = DEFAULT_MODEL,
) -> SEOMetadata:
    """Ask Gemini for title, description, tags, and chapter labels from a transcript (Phase 13.4)."""
    t = (transcript or "").strip()
    if not t:
        return SEOMetadata("", "", tuple(), tuple())
    key = (platform or "youtube").lower().replace(" ", "_")
    if key in ("x", "x_twitter"):
        key = "twitter"
    hint = _SEO_PLATFORM_HINT.get(
        key,
        _SEO_PLATFORM_HINT["youtube"],
    )
    body = t[:20_000]
    client = get_client()
    from google.genai import types as genai_types

    config = genai_types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.4,
    )
    prompt = (
        f"Platform: {platform}\n{hint}\n\n{_SEO_JSON_INSTRUCTION}\n\n"
        f"Transcript:\n{body}"
    )
    response = client.models.generate_content(
        model=model, contents=[prompt], config=config
    )
    text = getattr(response, "text", "") or ""
    data = _parse_json_payload(text)
    if not isinstance(data, dict):
        raise ValueError("SEO metadata: expected a JSON object")
    title = str(data.get("title", "")).strip()[:200]
    desc = str(data.get("description", "")).strip()
    raw_tags = data.get("tags", [])
    tags: list[str] = []
    if isinstance(raw_tags, list):
        for x in raw_tags[:30]:
            if isinstance(x, str) and (s := x.strip()):
                tags.append(s[:80])
    raw_ch = data.get("chapters", [])
    chapters: list[tuple[str, str]] = []
    if isinstance(raw_ch, list):
        for it in raw_ch[:40]:
            if not isinstance(it, dict):
                continue
            tim = str(it.get("time", "0:00")).strip() or "0:00"
            lab = str(it.get("label", "")).strip() or "Section"
            chapters.append((tim[:20], lab[:200]))
    if not chapters:
        chapters = [("0:00", "Start")]
    log.info("Gemini SEO metadata: title len={}, tags={}", len(title), len(tags))
    return SEOMetadata(
        title=title,
        description=desc,
        tags=tuple(tags),
        chapters=tuple(chapters),
    )


# ---------------------------------------------------------------------------
# Phase 14.4 — YouTube-style chapter list from transcript
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Chapter:
    """One timestamp line: milliseconds from the start of the media, display title."""

    time_ms: int
    title: str


_CHAPTERS_PROMPT = (
    "You are a YouTube editor. Read the **transcript** and propose **chapters** for the description. "
    "Rules: (1) The first chapter must start at **0** ms (0:00) with a short label for the intro/hook. "
    "(2) At least **3** chapters total. (3) Each **title** is at most 40 characters, no emojis, no leading timestamps in the title. "
    "(4) time_ms are integers in **milliseconds** from the start of the video, strictly increasing, aligned to topic shifts in the script. "
    "Return ONLY JSON: {\"chapters\": [{\"time_ms\": 0, \"title\": \"Intro\"}, ...]}"
)


def generate_chapters(
    transcript: str,
    model: str = DEFAULT_MODEL,
) -> tuple[Chapter, ...]:
    """Gemini → sorted chapter lines for YouTube (Phase 14.4)."""
    t = (transcript or "").strip()
    if not t:
        return ()
    body = t[:20_000]
    client = get_client()
    from google.genai import types as genai_types

    config = genai_types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.35,
    )
    prompt = f"{_CHAPTERS_PROMPT}\n\nTranscript:\n{body}\n"
    response = client.models.generate_content(
        model=model, contents=[prompt], config=config
    )
    text = getattr(response, "text", "") or ""
    data = _parse_json_payload(text)
    if not isinstance(data, dict):
        raise ValueError("Chapters: expected a JSON object")
    raw = data.get("chapters", [])
    if not isinstance(raw, list):
        raise ValueError("Chapters: expected chapters array")
    out: list[Chapter] = []
    for it in raw:
        if not isinstance(it, dict):
            continue
        try:
            ms = int(it.get("time_ms", 0))
        except (TypeError, ValueError):
            continue
        ms = max(0, ms)
        title = str(it.get("title", "")).strip()[:40] or "Chapter"
        out.append(Chapter(time_ms=ms, title=title))
    out.sort(key=lambda c: c.time_ms)
    dedup: list[Chapter] = []
    for c in out:
        if dedup and c.time_ms == dedup[-1].time_ms:
            continue
        dedup.append(c)
    if not dedup:
        return ()
    if dedup[0].time_ms > 0:
        dedup.insert(0, Chapter(0, "Start"))
    log.info("Gemini chapters: count={}", len(dedup))
    return tuple(dedup)


# ---------------------------------------------------------------------------
# Phase 14.1 — Long video → multiple Shorts (index ranges on transcript)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ShortWorthySegment:
    """One standalone Short idea with hook title and clip-relative times."""

    start_ms: int
    end_ms: int
    hook_title: str
    reason: str = ""


_SHORTS_FINDER_INSTRUCTION = (
    "You are a YouTube Shorts editor. The transcript is split into consecutive numbered lines. "
    "Each line is one row: index, then start time (ms), end time (ms), then text. "
    "Pick 3–{max_s} **non-overlapping** index ranges (from_idx, to_idx inclusive) that work as **standalone** Shorts. "
    "Each Short should: tell a complete tip/story/beat; feel hook-first; target about {tmin}-{tmax} seconds. "
    "Use only indices that exist. Do not fabricate new words — ranges must follow the transcript. "
    "Return ONLY JSON: "
    '{{"shorts":['
    '{{"from_idx":0,"to_idx":4,"hook_title":"5-word hook","reason":"why it works"}},'
    "]}}"
)


def find_short_worthy_segments(
    segments: Sequence[Segment],
    *,
    max_shorts: int = 8,
    min_duration_ms: int = 20_000,
    max_duration_ms: int = 90_000,
    model: str = DEFAULT_MODEL,
) -> tuple[ShortWorthySegment, ...]:
    """Ask Gemini to pick index ranges on timestamped lines → clip-relative time spans."""
    rows: list[Segment] = [s for s in segments if (s.text or "").strip()]
    if not rows:
        return ()
    n = len(rows)
    tmin = max(5, int(min_duration_ms // 1000))
    tmax = max(tmin + 1, int(max_duration_ms // 1000))
    max_s = max(1, min(int(max_shorts), 10))
    body_lines: list[str] = []
    for i, s in enumerate(rows):
        body_lines.append(
            f"{i}\t{s.start_ms}\t{s.end_ms}\t{(s.text or '').strip()[:500]}"
        )
    block = "\n".join(body_lines)
    spec = _SHORTS_FINDER_INSTRUCTION.format(max_s=max_s, tmin=tmin, tmax=tmax)
    prompt = f"Total valid line indices: 0 through {n - 1}.\n\n{spec}\n\n{block}\n"
    from google.genai import types as genai_types  # type: ignore[import-not-found]

    client = get_client()
    config = genai_types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.35,
    )
    response = client.models.generate_content(
        model=model, contents=[prompt], config=config
    )
    text = getattr(response, "text", "") or ""
    data = _parse_json_payload(text)
    if not isinstance(data, dict):
        raise ValueError("Short finder: expected a JSON object")
    raw = data.get("shorts", [])
    if not isinstance(raw, list) or not raw:
        return ()
    out: list[ShortWorthySegment] = []
    for item in raw[:max_s]:
        if not isinstance(item, dict):
            continue
        try:
            fi = int(item.get("from_idx", -1))
            ti = int(item.get("to_idx", -1))
        except (TypeError, ValueError):
            continue
        if fi < 0 or ti < fi or ti >= n or fi >= n:
            continue
        start_ms = int(rows[fi].start_ms)
        end_ms = int(rows[ti].end_ms)
        if end_ms - start_ms < min(15_000, min_duration_ms // 2):
            continue
        if end_ms - start_ms > max_duration_ms * 2:
            end_ms = start_ms + max_duration_ms
        hook = str(item.get("hook_title", "")).strip()[:100] or f"Short {len(out) + 1}"
        reason = str(item.get("reason", "")).strip()[:300]
        out.append(
            ShortWorthySegment(
                start_ms=max(0, start_ms),
                end_ms=max(start_ms + 500, end_ms),
                hook_title=hook,
                reason=reason,
            )
        )
    log.info("Gemini short finder: {} candidate shorts", len(out))
    return tuple(out)


def maya_chat_reply(
    transcript: str,
    history: Sequence[tuple[str, str]],
    user_message: str,
    model: str = DEFAULT_MODEL,
) -> str:
    """Single-turn prompt: transcript + prior User/Maya lines + new user message."""
    parts: list[str] = [
        MAYA_SYSTEM_PROMPT,
        "\n--- Video transcript ---\n",
        (transcript or "").strip() or "(empty transcript)",
        "\n--- End transcript ---\n\n",
    ]
    if history:
        parts.append("Prior chat:\n")
        for u, m in history:
            parts.append(f"User: {u}\nMaya: {m}\n\n")
    parts.append(f"User: {user_message}\nMaya:")
    prompt = "".join(parts)
    out = generate_text(prompt, model=model)
    log.debug("Maya reply length: {}", len(out))
    return (out or "").strip()
