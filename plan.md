# Ghost Editor — Phases 5–8 Execution Plan

> **Road to Filmora-level desktop video editing.**  
> **Maintenance:** Whenever you complete or change a task below, update this file (check boxes, notes) **and** `map.md` per **Rule 1** (modules, signals, changelog).

## How to use this document

1. Work **tasks in listed order** within each phase unless a dependency forces a swap.
2. After **each task**: run its **Test** block; fix issues before the next task.
3. Heavy work runs in **`BaseWorker`** only; FFmpeg via **`engine/ffmpeg_runner.py`**; log with **`utils/logger.py`**.

## Codebase names (do not use outdated aliases)

| Spec / older docs | Actual in repo |
| --- | --- |
| `encode_worker.py` | `engine/encode_export_worker.py` (`EncodeExportWorker`) |
| `export_dialog.py` | `ui/dialogs/export_settings_dialog.py` |

**Long-term backlog (Phase 16, remaining 15.x, product gaps):** see **`FUTURE_ROADMAP.md`**. This `plan.md` remains the main checklist for shipped phases.

---

## Phase 5 — Advanced editing engine

**Goal:** NLE-quality editing (Premiere-lite).

### 5.1 Transitions

- [x] Add `engine/transitions.py` — `TransitionType`, `Transition` dataclass.
- [x] `ui/panels/timeline_items.py` — transition zone + triangle on clip right edge; drag sets duration; signal `transition_set(clip_id, Transition)`.
- [x] `ui/dialogs/transitions_dialog.py` — thumbnail grid; double-click applies to selected clip.
- [x] `engine/encode_export_worker.py` — `TimelineMergeExportWorker` + `xfade` / `acrossfade` when `Clip.transition_out` and clips touch; map types → xfade names.
- [x] `ui/main_window.py` — clip context menu “Add Transition…” → dialog; **File → Export Timeline (Single File)…** runs merged export.

**Test:** Export MP4 with dissolve between two clips; overlap has no black frames.

---

### 5.2 Speed control and ramping

- [x] `engine/project.py` — `Clip.speed: float = 1.0`; `duration_ms` = source span / |speed|; `replace_clip_media()` after bake.
- [x] `ui/dialogs/speed_dialog.py` — slider 0.1–10×, reverse checkbox, OK/Cancel.
- [x] `engine/speed_worker.py` — `BaseWorker`: `setpts` / `reverse` / `minterpolate` (slow &lt;0.5×) / `atempo` chain; temp MP4; probe duration.
- [x] `timeline_items.py` — clip width uses timeline `duration_ms` ( ∝ speed ); speed label on clip.
- [x] `main_window.py` — “Change Speed…” → dialog → `SpeedWorker`; preview timeline mapping uses speed.

**Test:** 0.5× and 2× behave correctly; timeline width matches; audio chain for extreme speeds.

---

### 5.3 Audio mixer panel

- [x] `engine/project.py` — `TrackSettings` (volume, pan, mute, solo); `Dict[track_id, TrackSettings]` on `ProjectModel`.
- [x] `engine/audio_mix.py` — FFmpeg helpers (`volume`/`pan`/`mute`/`solo` → filter chain).
- [x] `ui/panels/audio_mixer.py` — strips, faders, pan, M/S, dB label.
- [x] `encode_export_worker.py` — volume / pan / mute / solo in merge graph + `-af` on `EncodeExportRequest`.
- [x] `main_window.py` — mixer under timeline (vertical splitter); merged + per-clip encode pass mixer snapshot.

**Test:** Mute → silent export; 0.5 volume ≈ −6 dB (ffprobe or meter).

---

### 5.4 Keyframe editor

- [x] `engine/keyframe.py` — `Keyframe`, `KeyframeTrack` with `value_at()`.
- [x] `engine/project.py` — `Clip.keyframe_tracks`; split/speed replace clear or split tracks.
- [x] `ui/panels/keyframe_panel.py` — curve strip, diamonds, property dropdown, add/delete.
- [x] `engine/filter_builder.py` — `build_zoompan_expr` / `build_zoompan_filter`, opacity `geq` chain, `build_keyframe_video_filters`.
- [x] `encode_export_worker.py` — `EncodeExportRequest.clip` + merged single-clip path; multi-clip merge logs if keyframes set.
- [x] `timeline_panel.py` / `main_window.py` — `clip_selection_changed` + `KeyframePanel` under mixer.

**Test:** Opacity 1→0 over 2s exports as visible fade-out.

**Phase 5 gate:** One export combining transition + speed + mixer + keyframes; UI stays responsive.

---

## Phase 6 — Effects and visual polish

### 6.1 Color grading and LUTs

- [x] `engine/project.py` — `ColorSettings` on `Clip`; `set_clip_color_settings`.
- [x] `engine/lut_catalog.py` — `manifest.json` loader + `resolve_lut_path`.
- [x] `ui/panels/color_panel.py` — sliders, LUT list from `assets/luts/`, reset.
- [x] `filter_builder.py` / encode chain — `eq` → `hue` → `lut3d` after scale, before opacity.
- [x] `assets/luts/` — 12 placeholder `.cube` + `manifest.json`; `scripts/generate_placeholder_luts.py`.

**Test:** LUT visibly changes export; sliders reset works.

---

### 6.2 Visual effects library

- [x] `engine/effects.py` — `EFFECTS` id → one or more FFmpeg filters; `build_effects_vf`.
- [x] `engine/project.py` — `Clip.effects: list[str]`; `set_clip_effects`; split copy / speed replace clears.
- [x] `ui/dialogs/effects_dialog.py` — add/remove/reorder; context **Effects…** on timeline clip.
- [x] `filter_builder.py` — effects after color, before opacity; merged multi-clip warns like keyframes/color.

**Test:** e.g. Cinematic Bars + Film Grain both visible in export.

---

### 6.3 Chroma key

- [x] `engine/project.py` — `ChromaKeySettings` on `Clip`; `set_clip_chroma_key_settings`.
- [x] `filter_builder.py` — `chromakey` after scale, before color (`build_chromakey_from_settings`).
- [x] `ui/dialogs/chromakey_dialog.py` — hex key, similarity / blend sliders, FFmpeg PNG preview.
- [x] `main_window.py` / timeline — context menu **Chroma Key…** (video track).

**Test:** Green screen over background; edges acceptable at chosen similarity/blend.

---

### 6.4 Overlay and PiP

- [x] `engine/project.py` — `PipSettings` on `Clip` (`TRACK_OVERLAY`).
- [x] `engine/pip_export.py` — first overlapping overlay → trim + `enable` window.
- [x] `timeline_items.py` / `timeline_panel.py` — OVERLAY lane; PiP dialog (double-click / menu).
- [x] `encode_export_worker.py` — dual-input `scale2ref` + `overlay` + `enable=`; `EncodeExportRequest.pip`.
- [ ] Optional **Ken Burns** on PiP (`zoompan`; `PipSettings.ken_burns` stored, not baked yet).

**Test:** Overlay track clip appears as PiP in exported corner.

**Phase 6 gate:** One project with color + stacked effects + optional chroma or PiP; plays in VLC.

---

## Phase 7 — Titles, templates, motion graphics

### 7.1 Text animation engine

- [x] `engine/text_clip.py` — `TextAnimation`, `TextClip`, `drawtext` chain + timeline→output time mapping.
- [x] `engine/project.py` — `TRACK_TEXT`, `TextClip` CRUD + signals; `duration_ms` includes titles.
- [x] `ui/panels/text_panel.py` — add at playhead, list, size + fade animation fields.
- [x] *(No `text_worker` — bake via FFmpeg only.)*
- [x] `encode_export_worker.py` — `EncodeExportRequest.text_clips` / merge single-clip; after video chain or after PiP.

**Test:** Centered title + fade-in on exported file.

---

### 7.2 Lower thirds

- [x] `assets/templates/lower_thirds/manifest.json` — five templates.
- [x] `engine/lower_third_catalog.py` — load templates + defaults.
- [x] `ui/dialogs/lower_third_dialog.py` — template picker, headline/subtitle, duration → `TextClip` on `TRACK_TEXT`.
- [x] `project.add_text_clip` — layout/style fields (`x_expr`, `y_expr`, colors, box).

**Test:** e.g. “YouTube Card” visible in lower area after export.

---

### 7.3 Intro / outro templates

- [x] `engine/intro_worker.py` — `BaseWorker`; `--generate-all` lavfi stubs → `assets/templates/intros/`.
- [x] `ui/dialogs/intro_dialog.py` — style swatch, title field, outro toggle; **File → Intro / Outro…**.
- [x] Timeline insert at start/end via `ProjectModel` (`shift_timeline_ms`, `insert_intro_outro_bundle`).

**Test:** Intro plays before main content in export.

---

### 7.4 Sticker and GIF overlay

- [x] `engine/project.py` — `StickerSettings` on `Clip`; `guess_track_for` sends `.gif`/`.webp` to OVERLAY.
- [x] `ui/panels/asset_library.py` — gold highlight + tooltip for GIF/WebP; subtitle explains overlay drop.
- [x] `engine/sticker_worker.py` — path + loop predicate; export uses `-stream_loop` + `trim` in PiP path when looping.

**Test:** GIF loops and position for clip duration.

**Phase 7 gate:** Title + lower third + intro smoke test export.

---

## Phase 8 — Platform, AI v2, ecosystem

### 8.1 Platform export presets

- [x] `engine/export_presets.py` — `PLATFORM_PRESETS` (YouTube, Shorts/TikTok vertical, X, WebM) + extra `ResolutionMode`s + aspect / Shorts helpers.
- [x] `export_settings_dialog.py` — **Platform presets** tab (apply to General) + live hints; OK shows warning dialog when needed.
- [x] Warnings: aspect mismatch vs first VIDEO clip; vertical preset + timeline over 60s (Shorts).

**Test:** TikTok preset → 1080×1920 file.

---

### 8.2 Smart Cut v2 (Gemini)

- [x] `ai/gemini_client.py` — `plan_smart_cut` JSON with confidence + category; `plan_smart_cut_transcript_only`.
- [x] `engine/smart_cut_v2_worker.py` — WAV extract → silencedetect + transcribe + `plan_smart_cut`; silence fallback.
- [x] `ui/dialogs/smart_cut_v2_dialog.py` — confidence %, colored kind, apply via existing `_apply_smart_cuts`.
- [x] `ui/panels/ai_sidebar.py` — **Smart Cut v2** automation.

**Test:** ≥3 filler-like suggestions on ~2 min talking head; apply removes segments.

---

### 8.3 AI auto-reframe

- [x] `ui/dialogs/reframe_dialog.py` — aspect presets, long edge, center vs smart (Gemini).
- [x] `engine/reframe_worker.py` — center crop + scale; **smart** uses one JPEG + `suggest_reframe_focal_point`.

**Test:** 16:9 → 9:16 center: no letterbox, correct aspect.

---

### 8.4 Built-in music and B-roll library

- [x] `engine/pexels_client.py`, `engine/pixabay_client.py`, `engine/download_worker.py`, `stock_search_worker.py`.
- [x] `ui/panels/media_library_panel.py` — B-roll, Music, SFX tabs; search + download to `cache/stock`.
- [x] `main_window.py` — **Local | Stock** tabs in the asset column.
- [x] `.env.example` — `PEXELS_API_KEY`, `PIXABAY_API_KEY`.

**Test:** Search → download → asset library → timeline. **Then update `map.md` Open Decision #5** to resolved.

---

### 8.5 Undo / redo (command pattern)

- [x] `engine/command_history.py` — `Command`, `CommandHistory`, coalesced color drags.
- [x] Commands: add/remove/move/trim/split/color; transition/effects/chroma/pip/sticker; text remove; multi-delete macro.
- [x] `main_window.py` — Undo/Redo menu + Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z; `ProjectModel.insert_clip` / `insert_text_clip`; `split_clip_at(..., right_clip_id=)`; trim includes timeline start.

**Test:** Import → trim → split → three undos → original state.

---

### 8.6 Auto-update

- [x] `utils/version.py` — `CURRENT_VERSION`, optional `GH_EDITOR_RELEASES_REPO` (from `.env`).
- [x] `utils/updater.py` — GitHub `releases/latest` vs current (stdlib HTTP + `QThread`).
- [x] `ui/dialogs/update_dialog.py` — notes + open browser.
- [x] `main.py` — delayed background check; `MainWindow` status bar banner + **Help → Check for Updates…**.

**Test:** Set `GH_EDITOR_RELEASES_REPO`, lower `CURRENT_VERSION` below latest tag → banner appears.

---

### 8.7 User preferences

- [x] `utils/prefs.py` — `QSettings` export folder, skip-dialog, window geometry, update toggles / GitHub repo override.
- [x] `ui/dialogs/preferences_dialog.py` — **Edit → Preferences…** (`Ctrl+,`); Export / Editor / AI / Updates tabs.
- [x] `main.py` — optional startup update check from prefs; exports + subtitle `.srt` use default folder / skip-dialog.

**Test:** Set default export folder + “export without file dialog” → export runs with no save dialog (unique names if needed).

**Phase 8 gate:** Preset export + Smart Cut v2 + undo + prefs + optional update banner without UI block — **done**.

---

## Phase 9 — Manual editing pro

- [x] **9.1 Ripple & roll** — `ProjectModel.ripple_mode` / `roll_mode`; `engine/ripple_edit.py` (`RollEditCommand`, `apply_roll_right_trim`, `ripple_shift_after_trim`); timeline **Ripple** / **Roll** toggles; trim handle cursors; roll locates neighbor by pre-trim boundary; ripple uses `MacroCommand` of `TrimClipCommand` + `MoveClipCommand`s.
- [x] **9.2 J / L cut** — `Clip.audio_offset_ms`; `engine/jl_cut.py` + `ui/dialogs/jl_cut_dialog.py`; `encode_export_worker` merges J/L into `-af`; `SetAudioOffsetCommand`.
- [x] **9.3 Frame trim** — `Clip.source_fps` (from probe on import); `trim_clip_by_frames`; timeline view **Arrow** keys + Shift/Alt; focus on view.
- [x] **9.4 Waveform** — `engine/waveform_worker.py` (`BaseWorker`); `Clip.waveform_data`; `main_window` queue; `ClipItem` peak bars.
- [x] **9.5 Multi-select** — Ctrl+click (Qt) + rubber band; **Ctrl+A** all clips on focused/selected track (else VIDEO); bulk move same-track with delta; bulk delete already iterated selected items.

**Test:** Two adjacent clips, Roll on right edge; ripple shortens tail; export with J/L offset; arrow trim; waveform appears; select two + move/delete.

---

## Phase 10 — Audio pro suite

- [x] **10.3 + 10.5 (export chain)** — `TrackSettings`: `noise_reduce` / `noise_strength`, `eq_bass_db` / `eq_mid_db` / `eq_treble_db`, `loudnorm`. `engine/audio_mix.py` builds `afftdn` + 3× `equalizer` + `loudnorm` + volume/pan. `ui/panels/audio_mixer.py` — Video/Audio strips: Denoise, EQ, Loudnorm. **10.2** — `engine/beat_detector.py` (`beat_times_ms` via librosa; empty list if import fails).
- [x] **10.1 Auto ducking** — `TrackSettings` (`duck_against_video`, `duck_threshold` / `duck_ratio` / `duck_attack_ms` / `duck_release_ms`); `encode_export_worker` merge path: `sidechaincompress` on AUX with video bus as sidechain when enabled + audio clips present. **Audio** strip: Duck + Att/Rel/Thr/Ratio. Not applied to single-clip-only export.
- [x] **10.2 Beat UI** — `ProjectModel.beat_markers_ms` + `beat_markers_changed`; `BeatSyncWorker` + `ui/dialogs/beat_sync_dialog.py` (**Edit → Beat sync…** / `Ctrl+Shift+B`); `BeatMarkLineItem` orange lines on timeline. Snapping cuts to beats still optional / future.
- [ ] **10.4 Voiceover** — PyAudio / dialog (deferred).

**Test:** Mixer → enable Denoise + nudge strength → export merged timeline; tick Loudnorm; adjust EQ and confirm louder/softer frequency response in output.

---

## Phase 11 — AI smart edit suite (incremental)

- [x] **11.1 (one-clip Auto Edit)** — `engine/auto_edit_worker.py` (`AutoEditWorker`): extract audio → `transcribe_audio` → `plan_auto_edit` (`ai/gemini_client.py` + `AutoEditKeepRange`) → hull of `keep_ranges` (fallback: transcript time hull) → `trim_clip` + `TrimClipCommand`. `ui/dialogs/auto_edit_dialog.py` (style: vlog / fast / documentary / tutorial). **AI** sidebar + **AI** menu: **AI Auto Edit**; requires clip at playhead + `GEMINI_API_KEY`.
- [x] **11.2 (AI Highlight Reel)** — `engine/highlight_reel_worker.py` + `engine/highlight_reel_ffmpeg.py`: extract audio → `transcribe_audio` → `score_segments_for_highlight` → greedy segment pick to ~target duration → FFmpeg trim+concat to user-picked path. `ui/dialogs/highlight_reel_dialog.py` (length + mood). **AI** sidebar + **AI** menu: **AI Highlight Reel**; uses export preset (forces re-encode if preset is stream-copy).
- [x] **11.3 (Auto Color Match)** — `ProjectModel.color_reference_clip_id` + `color_reference_changed`; timeline **Set as color reference** / **Match color to reference…** (VIDEO); `engine/color_match_worker.py` (`ColorMatchWorker`: mid-frame JPEGs via `reframe_worker._extract_jpeg_frame`, `ai/gemini_client.suggest_color_match_settings`, clamps + preserve `lut_id`); `SetColorSettingsCommand` on apply.
- [x] **11.4 (AI Music Suggest)** — `assets/music/catalog.json` + `README.txt`; `engine/music_library.py`; `ai/gemini_client.suggest_music_moods_from_text`; `engine/music_suggest_worker.py` (extract → `transcribe_audio` → moods → catalog filter); `ui/dialogs/music_suggest_dialog.py`; **AI** menu + sidebar **AI Music Suggest** → import chosen MP3 at playhead on `TRACK_AUDIO`.

**Test (11.1):** Import talking clip → playhead on it → **AI Auto Edit** → style → allow Gemini → clip trims to tighter range; Undo restores.

**Test (11.2):** Playhead on clip → **AI Highlight Reel** → duration + mood → save path → new MP4; timeline unchanged.

**Test (11.3):** Two VIDEO clips → right-click reference → **Set as color reference** → right-click other → **Match color to reference…** (needs `GEMINI_API_KEY`) → target clip color updates; Undo restores.

**Test (11.4):** Add at least one real MP3 listed in `catalog.json` under `assets/music/` → **AI Music Suggest** on a speech clip → transcript + track list → **Import at playhead** → audio clip at playhead on audio lane.

---

## Phase 12 — Motion graphics & templates (incremental)

- [x] **12.1 (Animated title templates)** — `assets/templates/titles/manifest.json` (20 presets: basic layout + motion `template_id`s); `engine/title_animator.py` (`load_manifest`, `build_text_clip_from_preset`, `try_template_drawtext_chain` for slide / typewriter / neon / lower-third / gaming / glitch / dot / zoom); `TextClip.template_id` + `text_clip._drawtext_for_clip` dispatch; `ui/dialogs/animated_title_dialog.py`; **Text / Titles** panel **Title templates…** → `insert_text_clip` at playhead.

- [x] **12.2 (Kinetic / beat text)** — `engine/kinetic_text.py` (`compute_kinetic_layout`, `beats_on_timeline_from_audio` + `beat_times_ms`); `engine/kinetic_text_worker.py` (`KineticTextWorker`); `TextClip.kinetic_words` + `kinetic_style` + export `_kinetic_drawtext_chain` (one `drawtext` per word); `ui/dialogs/kinetic_text_dialog.py` (audio clip + “prefer markers” + style); **Text / Titles** → **Kinetic text…**; manual **Text** edits clear kinetics (same as templates).

- [x] **12.3 (Transition pack — xfade)** — `engine/transitions.py`: 40+ built-in `xfade=transition=` names (wipes, slides, smooth, circle, slice, cover/reveal, wind, etc.); `ZOOM` retained (`zoomin`). Roadmap “glitch / VHS / page-flip” need custom filter graphs, not xfade. `assets/transitions/xfade_pack.json` pointer; **Transitions** dialog 4 columns + tooltips show ffmpeg name.

- [x] **12.4 (YouTube end screen)** — `assets/templates/endscreens/manifest.json` (10 layouts); `engine/end_screen_ffmpeg.py` (lavfi `color` + drawbox/drawtext); `EndScreenWorker`; `ui/dialogs/end_screen_dialog.py`; **File → YouTube end screen…** appends generated 1920×1080 MP4 on `TRACK_VIDEO` at `project.duration_ms`. Windows: `font=Arial` / project-relative `fontfile` + encode `cwd=APP_ROOT` (drive-letter paths break `-filter_complex`). See `map.md`.

**Test (12.1):** Open **Title templates…** → pick e.g. Slide in — left → add on TEXT track → export a single main video clip with that title in range; edit text in **Text** panel clears `template_id` and uses standard fades.

**Test (12.3):** Right-click clip (or use Transitions) → open transition picker → pick e.g. **Reveal Down** or **Slice VU** → export merged timeline with two adjacent clips; FFmpeg should accept `xfade=transition=…`.

**Test (12.2):** Add audio on AUX / AUDIO → **Edit → Beat sync** (or pick audio clip) → place playhead → **Kinetic text…** → enter several words → **Build at playhead** → export; words appear in sequence. Editing the title in the Text panel reverts to a single string (kinetics cleared).

**Test (12.4):** **File → YouTube end screen…** → pick a layout, set `@handle` and duration (5–20s) → **Generate & append**; a new video clip should appear at the end of the timeline. Export merged timeline; the end card should play after main content.

---

## Phase 13 — Multi-platform export & smart resize (incremental)

- [x] **13.1 (Face-centered vertical crop)** — `FaceBox` + `detect_face_box()` in `ai/gemini_client.py`; `engine/face_track.py` (ffmpeg frame samples); `FaceTrackRequest` / `FaceTrackResult` / `FaceTrackWorker`; `Clip.face_focus_x` / `face_focus_y` + `ProjectModel.set_clip_face_focus`; `vertical_short_face_center_crop()` in `export_presets` + `build_keyframe_video_filters` uses it for **1080×1920** / **720×1280** when both focus fields are set; timeline context **Face track (9:16 export)…**; `SetFaceFocusCommand` for undo. Dynamic per-frame `crop` keyframes (vs one median bias) remain future work.

**Test (13.1):** `GEMINI_API_KEY` set → right-click a VIDEO clip → **Face track (9:16 export)…** → wait for completion → **Export with Settings** with resolution **1080×1920** (or 720×1280) — subject should stay in frame better than plain center crop.

- [x] **13.2 (Batch platform export)** — `ResolutionMode.P1080x1080` (Instagram 1:1) + `instagram_square` in `PLATFORM_PRESETS`; `engine/batch_platform_export.py` (`BATCH_PLATFORM_TARGETS`, `build_timeline_merge_batch_jobs`); `engine/batch_platform_export_worker.py` re-export; `ui/dialogs/batch_platform_dialog.py`; **File → Batch platform export…** queues one `TimelineMergeExportWorker` per format via `SequentialRenderRunner` (sequential, same constraints as single-file merged export: PiP/text only with one VIDEO clip). Outputs: `out/youtube/`, `out/shorts/`, `out/instagram/`, `out/x_twitter/`.

**Test (13.2):** **File → Batch platform export…** → pick folder → check e.g. YouTube + Shorts only → `out/youtube/` and `out/shorts/` each get an MP4; status shows **Export 2/2** on the last job. With all four formats, `youtube/`, `shorts/`, `instagram/`, `x_twitter/` are created.

- [x] **13.3 (AI thumbnail — 1280×720 JPEG)** — `ThumbnailLayout` + `suggest_thumbnail_layout()` in `ai/gemini_client.py`; `engine/thumbnail_compose.py` (PIL cover + bar + text); `ThumbnailRequest` / `ThumbnailWorker` (ffmpeg frame grab); `ui/dialogs/thumbnail_dialog.py`; **AI → AI Thumbnail…**; `Pillow` in `requirements.txt`. Optional Gemini layout; off = white text / bottom / shadow only.

**Test (13.3):** **AI → AI Thumbnail…** → pick clip, frame slider, title, **Browse** to `.jpg` → **Generate**; with `GEMINI_API_KEY` and layout on, log should show layout step; file opens as 1280×720 JPEG.

- [x] **13.4 (AI SEO metadata)** — `SEOMetadata` + `generate_seo_metadata()` in `ai/gemini_client.py`; `SeoMetadataRequest` / `SeoMetadataWorker` in `engine/seo_metadata_worker.py`; `ui/dialogs/seo_dialog.py` (transcript, platform YouTube / Shorts / Instagram / X, **Generate from Gemini**, editable title / description / tags / chapters, **Copy** per block, character hints). **AI → AI SEO metadata…**

**Test (13.4):** **AI → AI SEO metadata…** → paste a transcript (50+ chars), pick **YouTube (long-form)** → **Generate from Gemini** → title, description, tags, and chapters fill in; counters update; **Copy** puts the active field on the clipboard.

---

## Phase 14 — Content creator power tools (incremental)

- [x] **14.1 (Long video → multiple Shorts)** — `transcribe_whisper_segments()` in `engine/whisper_worker.py`; `ShortWorthySegment` + `find_short_worthy_segments()` in `ai/gemini_client.py` (index ranges on merged caption lines + JSON); `ContentSplitRequest` / `ContentSplitResult` / `ContentSplitWorker` in `engine/content_splitter.py` (Whisper or Gemini transcribe → Gemini → FFmpeg 1080×1920 per segment); `ui/dialogs/content_split_dialog.py`; **AI → Long video → Shorts…** (clip ≥60s trim, output folder, max Shorts, transcription source).

**Test (14.1):** 60s+ clip at playhead → **AI → Long video → Shorts…** → folder + **Generate**; with `GEMINI_API_KEY` and faster-whisper (or Gemini transcribe), multiple `short_NN-*.mp4` files in the folder.

- [x] **14.2 (Animated caption styles)** — `assets/captions/manifest.json` (7 presets); `engine/caption_animator.py` (`load_caption_manifest`, `build_caption_ass` / `animate_captions` — ASS with karaoke, TikTok outline, fire, gaming box, split line, minimal dot); `engine/caption_style_worker.py` (temp `.ass` + FFmpeg `subtitles=`); `ui/dialogs/caption_style_dialog.py`; **Subtitles** dialog **Animated style…** → pick preset + output MP4 (runs as AI worker).

**Test (14.2):** **AI → Generate Subtitles** → in **AI Subtitles** click **Animated style…** → e.g. **TikTok classic** or **Word-by-word highlight** → save `test.mp4`; playback shows burned-in styled captions.

- [x] **14.3 (Face blur & privacy)** — `detect_all_faces()` in `ai/gemini_client.py` (JSON array of face boxes); `FaceBlurRequest` / `FaceBlurResult` / `FaceBlurWorker` in `engine/face_blur_worker.py` (sample JPEGS via `face_track.extract_sample_jpegs`, median **union** or **largest** box, `crop+boxblur+overlay` re-encode); `ui/dialogs/face_blur_dialog.py`; timeline clip menu **Face blur (privacy)…** (with face track / reframe / speed busy guards).

**Test (14.3):** Right-click a **VIDEO** clip → **Face blur (privacy)…** → **Save as…** + **Start**; with `GEMINI_API_KEY`, a new MP4 should have faces blurred (static region, fixed-camera shots work best).

- [x] **14.4 (Auto chapter timestamps)** — `Chapter` + `generate_chapters()` in `ai/gemini_client.py`; `ChaptersRequest` / `ChaptersWorker` in `engine/chapters_worker.py`; `AddTextClipCommand` in `engine/command_history.py`; `ui/dialogs/chapters_dialog.py` (transcript, table edit, **Copy for YouTube**, **Add chapter labels to timeline** on a chosen video clip); **AI → AI chapter timestamps…**

**Test (14.4):** **AI → AI chapter timestamps…** → paste transcript → **Generate from Gemini** → table has ≥3 rows; **Copy for YouTube** → paste into a text editor shows `0:00 …` lines; pick a clip → **Add chapter labels to timeline** → text strips appear; **Edit → Undo** removes them.

---

## Phase 15 — Reliability (incremental)

- [x] **15.1 In-app tutorial (first launch)** — `ui/onboarding/tutorial_overlay.py` (`TutorialOverlay`: dim + spotlight + Next/Back/Done, Esc/Skip); `ui/onboarding/tutorial_steps.py` (8 skippable steps); `utils/prefs.py` `has_completed_tutorial` / `set_tutorial_completed`; `MainWindow.tutorial_target_rect` + **Help → Interactive tutorial…**; auto-offer ~200ms after first show if not completed.

**Test (15.1):** Clear `onboarding/completed_tutorial` in `QSettings` (or delete `GhostEditor` key in registry) → relaunch → tour appears; complete or skip → relaunch → no auto tour; **Help → Interactive tutorial…** always reopens.

- [x] **15.4 Crash reporter & auto-recovery** — `utils/crash_reporter.py` (`install_crash_reporter`, copy `logs/ghost.log` → `logs/crash-*.log` + deferred `QMessageBox`); `engine/project_io.py` pickle snapshot + `ProjectModel.replace_entire_state`; `engine/project_autosave.py` writes `data/autosave.session` every 5 minutes; `ui/dialogs/recovery_dialog.py` on startup if a recoverable file remains (clean exit deletes it in `closeEvent`).

**Test (15.4):** Build a small timeline, wait ≥5 minutes (or temporarily lower `AUTOSAVE_INTERVAL_MS`), kill the process; relaunch — **Recover session?** loads clips; clean exit removes `data/autosave.session` and next launch skips the prompt. Trigger a Python error in dev — crash copy appears under `logs/` and the dialog shows the path.

---

## Final checklist before release

- [x] `map.md` — modules, signal flows, Open Decisions, changelog current.
- [x] `requirements.txt` — core deps listed; HTTP via stdlib (no `requests` required).
- [x] `README.md` — features, setup, `.env`, layout, packaging pointer.
- [x] No heavy work outside `BaseWorker`; no raw `threading.Thread` for FFmpeg/Gemini (repo scan).
- [x] `.env.example` — `GEMINI_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, optional `GH_EDITOR_RELEASES_REPO`.
- [x] Dialogs — standard `QDialog` / button boxes; Escape closes (no custom `keyPressEvent` overrides).
- [x] Crash path — unhandled exception copies `logs/ghost.log` to `logs/crash-*.log` and prompts to attach it (`utils/crash_reporter.py`).
- [ ] PyInstaller build smoke-tested on clean Windows **if distributing** (manual).

---

## Post–Phase 8 (backlog)

| # | Topic | Notes |
| --- | --- | --- |
| 6 | Plugin system | Third-party FFmpeg filter wrappers in `plugins/` |
| 7 | Cloud sync | `.ghost` to Drive/Dropbox |
| 8 | Beat sync | BPM detect, snap cuts to beats |
| 9 | Motion tracking | Face/object track, attach text/sticker |
| 10 | AI voiceover | Gemini TTS / ElevenLabs |

---

## Document history

| Date | Change |
| --- | --- |
| 2026-04-24 | **Preferences → Credentials** — `utils/credentials.py`, `prefs` `api_keys`, Gemini/Pexels/Pixabay in UI; load order saved keys override `.env` when set. |
| 2026-04-24 | **Docs** — Added `FUTURE_ROADMAP.md`; removed redundant root `ghost_editor_*.plan.md` files (incl. Phase 4 snapshot). |
| 2026-04-24 | **Phase 15.1** — Onboarding: `tutorial_overlay` / `tutorial_steps`, prefs `completed_tutorial`, **Help → Interactive tutorial…**. |
| 2026-04-24 | **Phase 15.4** — `crash_reporter`, `project_io` / `project_autosave`, `recovery_dialog`, `data/autosave.session` + 5‑minute timer. |
| 2026-04-24 | **Phase 14.4** — `generate_chapters` / `Chapter`, `ChaptersWorker`, `ChaptersDialog`, `AddTextClipCommand`, **AI → AI chapter timestamps…**. |
| 2026-04-24 | **Phase 14.3** — `detect_all_faces`, `FaceBlurWorker`, `FaceBlurDialog`, timeline **Face blur (privacy)…**. |
| 2026-04-24 | **Phase 14.2** — `caption_animator` + `manifest.json`, `CaptionStyleWorker`, `CaptionStyleDialog`, **Subtitles → Animated style…**. |
| 2026-04-24 | **Phase 14.1** — `transcribe_whisper_segments`, `find_short_worthy_segments`, `ContentSplitWorker`, `ContentSplitDialog`, **AI → Long video → Shorts…**. |
| 2026-04-24 | **Phase 13.4** — `generate_seo_metadata` / `SEOMetadata`, `SeoMetadataWorker`, `SeoDialog`, **AI → AI SEO metadata…**. |
| 2026-04-24 | **Phase 13.3** — `suggest_thumbnail_layout`, `ThumbnailWorker`, `thumbnail_compose` (Pillow), `ThumbnailDialog`, **AI → AI Thumbnail…**. |
| 2026-04-24 | **Phase 13.2** — `P1080x1080`, `batch_platform_export`, `BatchPlatformDialog`, **File → Batch platform export…** (sequential `TimelineMergeExportWorker` queue). |
| 2026-04-24 | **Phase 13.1** — `detect_face_box` / `FaceTrackWorker` / `Clip.face_focus_*` / `vertical_short_face_center_crop`; timeline **Face track (9:16 export)…**. |
| 2026-04-24 | **Phase 12.4** — `end_screen_ffmpeg` / `end_screen_worker` / `EndScreenDialog`, `assets/templates/endscreens/manifest.json`, **File → YouTube end screen…**; `text_clip._fontfile_param` + `encode_export_worker` `cwd=APP_ROOT` for Windows drawtext. |
| 2026-04-24 | **Phase 12.3** — Expanded `TransitionType` (xfade pack), `transitions_dialog` grid + tooltips, `assets/transitions/xfade_pack.json`. |
| 2026-04-24 | **Phase 12.2** — `kinetic_text` + `KineticTextWorker`, `KineticTextDialog`, `TextClip.kinetic_words` / export chain. |
| 2026-04-24 | **Phase 12.1** — `title_animator`, `assets/templates/titles/manifest.json`, `AnimatedTitleDialog`, `TextClip.template_id`, Text panel **Title templates…**. |
| 2026-04-24 | **Phase 11.3 / 11.4** — `ColorMatchWorker`, `suggest_color_match_settings`; `music_library`, `MusicSuggestWorker`, `MusicSuggestDialog`; `assets/music` catalog. |
| 2026-04-24 | **Phase 11.2** — `HighlightReelWorker`, `highlight_reel_ffmpeg`, `score_segments_for_highlight`, `HighlightReelDialog`, sidebar + **AI** menu. |
| 2026-04-24 | **Phase 11.1** — `AutoEditWorker`, `plan_auto_edit`, `AutoEditDialog`, sidebar + **AI** menu. |
| 2026-04-24 | **Phase 10.1 / 10.2** — `sidechaincompress` ducking; beat markers + `BeatSyncDialog` / `BeatSyncWorker`. |
| 2026-04-24 | **Phase 10 (partial)** — track denoise / EQ / loudnorm on export; `beat_detector.py`; see Phase 10 section. |
| 2026-04-24 | **Phase 9** — ripple/roll, J/L audio offset, keyboard trim, waveforms, multi-select (see checkboxes above). |
| 2026-04-19 | **Release checklist** — README/requirements/crash copy refresh; Phase 8 gate items complete. |
| 2026-04-19 | **5.2 shipped** — `Clip.speed`, `SpeedDialog`, `SpeedWorker`, timeline width + preview mapping, context menu. |
| 2026-04-19 | **5.1 shipped** — transitions module, merged timeline export, timeline UI + dialog. |
| 2026-04-19 | Initial `plan.md` — Phases 5–8 task list + tests; aligned with `encode_export_worker.py` / `export_settings_dialog.py`. |
