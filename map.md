# Ghost Editor - Project Map

> Living architecture document. Per **Rule 1**, update this file whenever the
> structure, a feature, or a module contract changes.

## 1. Vision

Ghost Editor is a standalone desktop AI video editor that blends manual
non-linear editing (cuts, tracks, transitions) with AI automation
(auto-subtitles, smart silence cuts, B-roll suggestions). Built with
PySide6 and FFmpeg, targeting Windows first.

## 2. Mandatory Rules

1. **Documentation** - keep this `map.md` current on every feature or
   structural change. For Phases **5–9**, also update `plan.md` (task
   checkboxes and notes) in the same pass. For **major future initiatives**
   (not every commit), also refresh `FUTURE_ROADMAP.md`.
2. **Safety / Modularity** - no god files. Split by concern: `ui/`, `engine/`,
   `ai/`, `utils/`.
3. **Threading** - every heavy task (FFmpeg, Gemini, Whisper) runs inside a
   `QThread` (see `engine/worker.py::BaseWorker`). The GUI must never block.
4. **Logging** - all runtime events, especially FFmpeg errors, go through
   `utils/logger.py` (loguru, rotated at `logs/ghost.log`).

## 3. Current Tech Stack

- Python 3.10+ (64-bit on Windows)
- PySide6 >= 6.7 (Qt for Python)
- FFmpeg + FFprobe (bundled in `ffmpeg/`)
- python-vlc >= 3.0 (preview playback; requires matching-arch VLC installed)
- google-genai >= 1.0 (Gemini 2.5 Flash; new unified SDK)
- faster-whisper >= 1.0 (local Whisper weights for **Maya** transcript + chat)
- python-dotenv, loguru

## 4. File Structure

```text
Ghost editor/
|-- main.py                     # App entrypoint (bootstrap + MainWindow)
|-- map.md                      # This document
|-- plan.md                     # Phases 5–8 execution plan + test checkpoints
|-- FUTURE_ROADMAP.md            # Long-term / backlog (Phase 16, 15.2/15.3/15.5, product gaps)
|-- requirements.txt          # runtime + PyInstaller (see scripts/build_pyinstaller.ps1)
|-- README.md
|-- .env.example                # GEMINI_API_KEY template
|-- ffmpeg/                     # Bundled ffmpeg.exe + ffprobe.exe
|
|-- ui/
|   |-- __init__.py
|   |-- main_window.py          # QMainWindow + window-level drops + AI dispatcher
|   |-- theme.py                # Palette + Fusion style + QSS loader
|   |-- onboarding/             # Phase 15.1: first-run / Help interactive tutorial
|   |   |-- tutorial_overlay.py # Dim + spotlight; Next / Back / Done / Skip / Esc
|   |   `-- tutorial_steps.py   # Eight `TutorialStep` definitions (skippable)
|   |-- resources/
|   |   `-- style.qss           # Dark "neon-ghost" stylesheet
|   |-- dialogs/
|   |   |-- __init__.py
|   |   |-- subtitles_dialog.py # Review / export / burn-in generated subtitles
|   |   |-- smart_cut_dialog.py # Review + approve silence cut suggestions
|   |   |-- broll_dialog.py     # B-roll idea cards + search links
|   |   |-- export_settings_dialog.py # Phase 4 presets (codec, res, quality)
|   |   |-- transitions_dialog.py # Phase 5.1 transition type picker
|   |   |-- update_dialog.py    # Phase 8.6 release notes + open browser
|   |   |-- preferences_dialog.py # Phase 8.7 Preferences (export, editor, updates)
|   |   |-- speed_dialog.py       # Phase 5.2 playback speed + reverse
|   |   |-- beat_sync_dialog.py   # Phase 10.2: beats → timeline markers
|   |   |-- auto_edit_dialog.py   # Phase 11.1: style for AI Auto Edit
|   |   |-- highlight_reel_dialog.py # Phase 11.2: target length + mood for highlight reel
|   |   |-- music_suggest_dialog.py  # Phase 11.4: transcript + local music catalog import
|   |   |-- animated_title_dialog.py # Phase 12.1: manifest title presets → TextClip
|   |   |-- kinetic_text_dialog.py # Phase 12.2: beat-sync word timings → TextClip
|   |   |-- batch_platform_dialog.py # Phase 13.2: multi-format merged export queue
|   |   |-- thumbnail_dialog.py    # Phase 13.3: frame + title + save path
|   |   |-- seo_dialog.py         # Phase 13.4: transcript → SEO fields + copy
|   |   |-- content_split_dialog.py  # Phase 14.1: folder + transcribe mode for → Shorts
|   |   |-- caption_style_dialog.py  # Phase 14.2: ASS caption preset + save path
|   |   |-- face_blur_dialog.py     # Phase 14.3: region mode + blur + output MP4
|   |   |-- chapters_dialog.py      # Phase 14.4: chapters + YouTube copy + text clips
|   |   |-- end_screen_dialog.py   # Phase 12.4: YouTube end card → VIDEO at timeline tail
|   |   |-- recovery_dialog.py     # Phase 15.4: recover unsaved session from autosave
|   |   `-- jl_cut_dialog.py      # Phase 9.2 J/L audio offset (export)
|   |-- gaming/
|   |   `-- gaming_panel.py     # QDock: URL download (yt-dlp) — Gaming roadmap
|   `-- panels/
|       |-- __init__.py
|       |-- _common.py          # PanelFrame (rounded card with header)
|       |-- asset_library.py    # Top-left file browser (drag + Choose Folder)
|       |-- preview_panel.py    # VLC-backed preview + transport
|       |-- timeline_panel.py   # Model-driven multi-track QGraphicsView
|       |-- timeline_items.py   # ClipItem + PlayheadItem + BeatMarkLineItem
|       |-- ai_sidebar.py       # AI + Whisper download + Maya chat toggle
|       `-- maya_chat_panel.py  # QDockWidget: Whisper transcribe + Maya (Gemini) chat
|
|-- engine/
|   |-- __init__.py
|   |-- ffmpeg_runner.py        # Bundled ffmpeg path + version probe
|   |-- media_probe.py          # ffprobe JSON -> MediaInfo
|   |-- preview_engine.py       # VlcPreviewEngine (safe import, hwnd bind)
|   |-- project.py              # ProjectModel, Clip, track IDs; `replace_entire_state` (15.4)
|   |-- project_io.py           # Phase 15.4: pickle snapshot pack/apply + `snapshot_data_has_recoverable_timeline`
|   |-- project_autosave.py     # Phase 15.4: `data/autosave.session` write/read/clear; `AUTOSAVE_INTERVAL_MS` (5 min)
|   |-- cut_worker.py           # TrimExportWorker (ffmpeg -ss/-to -c copy)
|   |-- audio_extract.py        # ffmpeg -> 16 kHz mono WAV helper
|   |-- silence_detect.py       # ffmpeg silencedetect parser
|   |-- subtitles.py            # Segment dataclass + SRT writer
|   |-- subtitle_worker.py      # SubtitleWorker: extract + Gemini transcribe
|   |-- smart_cut_worker.py     # SmartCutWorker: silencedetect -> CutSuggestion[]
|   |-- broll_worker.py         # BrollWorker: transcript -> Gemini B-roll ideas
|   |-- burnin_worker.py        # BurnInWorker: ffmpeg subtitles filter re-encode
|   |-- export_presets.py       # ExportPreset (container, resolution, codec, CRF)
|   |-- transitions.py          # TransitionType / Transition → FFmpeg xfade names
|   |-- speed_worker.py         # SpeedWorker — setpts / atempo / minterpolate, temp MP4
|   |-- encode_export_worker.py # Encode + TimelineMergeExportWorker (xfade / concat)
|   |-- ripple_edit.py          # Phase 9.1 roll / ripple trim helpers + RollEditCommand
|   |-- jl_cut.py               # Phase 9.2 merge J/L into audio filter chain
|   |-- waveform_worker.py      # Phase 9.4 FFmpeg → peak array (BaseWorker)
|   |-- beat_detector.py        # Phase 10.2: `beat_times_ms` (librosa, optional)
|   |-- beat_sync_worker.py     # Phase 10.2: map file beats → timeline `ProjectModel`
|   |-- auto_edit_worker.py     # Phase 11.1: Gemini transcribe + plan → trim one clip
|   |-- highlight_reel_ffmpeg.py # Phase 11.2: filter_complex trim+concat for ranges
|   |-- highlight_reel_worker.py # Phase 11.2: transcribe → score → greedy pick → ffmpeg
|   |-- color_match_worker.py   # Phase 11.3: JPEG pair → Gemini → ColorSettings
|   |-- music_library.py        # Phase 11.4: assets/music/catalog.json loader
|   |-- music_suggest_worker.py # Phase 11.4: extract → transcribe → moods → catalog
|   |-- title_animator.py       # Phase 12.1: title manifest + template drawtext chains
|   |-- kinetic_text.py         # Phase 12.2: beat → per-word relative timings
|   |-- kinetic_text_worker.py  # Phase 12.2: background layout for kinetic titles
|   |-- face_track.py           # Phase 13.1: sample JPEGs for Gemini face boxes
|   |-- face_track_worker.py    # Phase 13.1: `FaceTrackWorker` → median focus for vertical crop
|   |-- batch_platform_export.py    # Phase 13.2: `build_timeline_merge_batch_jobs`
|   |-- batch_platform_export_worker.py  # Phase 13.2: re-export of batch targets + builder
|   |-- thumbnail_compose.py      # Phase 13.3: PIL 1280×720 thumbnail
|   |-- thumbnail_worker.py       # Phase 13.3: frame grab + optional Gemini + JPEG out
|   |-- seo_metadata_worker.py    # Phase 13.4: transcript → `SEOMetadata` via Gemini
|   |-- content_splitter.py       # Phase 14.1: transcribe + Gemini short ideas + 9:16 encodes
|   |-- caption_animator.py        # Phase 14.2: `build_caption_ass` / manifest presets
|   |-- caption_style_worker.py    # Phase 14.2: temp ASS + burn-in re-encode
|   |-- face_blur_worker.py        # Phase 14.3: multi-face Gemini samples → median blur+overlay
|   |-- chapters_worker.py        # Phase 14.4: transcript → `Chapter` via Gemini
|   |-- end_screen_ffmpeg.py    # Phase 12.4: lavfi end-card MP4 (drawbox/drawtext)
|   |-- end_screen_worker.py    # Phase 12.4: `EndScreenWorker` → `render_end_screen_mp4`
|   |-- render_queue.py         # SequentialRenderRunner — queued BaseWorker exports
|   |-- whisper_worker.py       # WhisperDownloadWorker / WhisperTranscribeWorker; `transcribe_whisper_segments` (14.1)
|   |-- maya_chat_worker.py     # MayaChatWorker — Gemini replies as **Maya**
|   |-- gaming/
|   |   `-- video_downloader.py # VideoDownloadWorker — yt-dlp → file (Gaming)
|   `-- worker.py               # BaseWorker(QThread) contract
|
|-- ai/
|   |-- __init__.py
|   `-- gemini_client.py        # …; `generate_seo_metadata` (13.4); `find_short_worthy_segments` (14.1); `detect_all_faces` (14.3); `generate_chapters` (14.4)
|
|-- utils/
|   |-- __init__.py
|   |-- paths.py                # APP_ROOT, FFMPEG_DIR, LOGS_DIR, DATA_DIR, AUTOSAVE_PATH
|   |-- crash_reporter.py       # Phase 15.4: `install_crash_reporter` (excepthook → crash-*.log + QMessageBox)
|   |-- version.py              # CURRENT_VERSION, GITHUB_RELEASES_REPO (.env)
|   |-- updater.py              # GitHub releases/latest (stdlib) + UpdateCheckThread
|   |-- prefs.py                # Phase 8.7 QSettings + `api_keys` (Credentials)
|   |-- credentials.py          # `apply_stored_api_keys_to_environ` after .env
|   `-- logger.py               # loguru setup (stderr + rotating file)
|
|-- assets/
|   |-- luts/                   # Phase 6 — *.cube + manifest.json
|   |-- music/                  # Phase 11.4: optional MP3s + catalog.json (+ README)
|   |-- transitions/
|   |   `-- xfade_pack.json     # Phase 12.3: xfade reference (names in `engine/transitions.py`)
|   `-- templates/
|       |-- intros/             # Phase 7.3 manifest
|       |-- endscreens/         # Phase 12.4: end card layouts + `bg` colors
|       |   `-- manifest.json
|       |-- lower_thirds/       # Phase 7.2 manifest
|       |-- titles/
|       |   `-- manifest.json   # Phase 12.1: animated title presets
|       `-- captions/
|           `-- manifest.json  # Phase 14.2: TikTok-style ASS caption presets
|
|-- data/                       # Runtime autosave (`autosave.session`; gitignored)
`-- logs/                       # Runtime logs (created on first launch)
```

## 5. Module Responsibilities

| Module | Responsibility |
| --- | --- |
| `main.py` | QApplication bootstrap, `ensure_runtime_dirs`, `install_crash_reporter`, theme, show `MainWindow`; delayed update check if prefs allow. |
| `ui/theme.py` | Build QPalette, apply Fusion style, load `style.qss`. |
| `ui/main_window.py` | Owns `ProjectModel` + `VlcPreviewEngine`; panels, Maya + **Gaming** docks, **Edit → Beat sync…** (`Ctrl+Shift+B`), shortcuts, export worker, **Edit → Preferences…** (`Ctrl+,`), update banner, export path helpers from `utils/prefs`. **File → YouTube end screen…** (`EndScreenDialog`). **File → Batch platform export…** (`BatchPlatformDialog`, `SequentialRenderRunner`). **Phase 15.1:** `TutorialOverlay`, `tutorial_target_rect`, first-run + **Help → Interactive tutorial…**. **Phase 15.4:** 5‑minute `data/autosave.session` timer, startup `recovery_dialog`, `closeEvent` clears autosave. |
| `ui/onboarding/tutorial_overlay.py` | Phase 15.1: full-window dim, rounded spotlight hole, card with Markdown body; `Esc` = skip. |
| `ui/onboarding/tutorial_steps.py` | Phase 15.1: `default_tutorial_steps()` (8 skippable steps). |
| `ui/panels/asset_library.py` | Filesystem browser + QDrag of media URLs. |
| `ui/panels/preview_panel.py` | VLC video surface + transport bar + fallback card. |
| `ui/panels/timeline_panel.py` | Model-driven scene: drops, click-to-seek, clip lifecycle; VIDEO context **Set as color reference** / **Match color to reference…** (`color_reference_set_requested`, `color_match_to_reference_requested`); `sync_ripple_roll_from_project` (15.4). |
| `ui/panels/timeline_items.py` | `ClipItem` / `PlayheadItem` / `BeatMarkLineItem` (Phase 10.2). |
| `ui/dialogs/transitions_dialog.py` | 4-column grid of `TransitionType`; tooltips show ffmpeg xfade name. |
| `engine/transitions.py` | `Transition` / `TransitionType` (Phase 12.3: 40+ FFmpeg xfade names); `xfade_transition_name()`. |
| `ui/dialogs/speed_dialog.py` | Slider 0.1–10× + reverse; drives `SpeedWorker`. |
| `ui/dialogs/jl_cut_dialog.py` | Phase 9.2: J/L audio offset (ms) for encode. |
| `engine/speed_worker.py` | `SpeedWorker(BaseWorker)` — FFmpeg speed change to temp file + probe. |
| `engine/ripple_edit.py` | Phase 9.1: roll + ripple trim helpers; `RollEditCommand`. |
| `engine/jl_cut.py` | Phase 9.2: `merge_jl_with_track_audio` for `-af`. |
| `engine/waveform_worker.py` | Phase 9.4: FFmpeg decode → `Clip.waveform_data`. |
| `engine/audio_mix.py` | `track_audio_filter` — Phase 10 `afftdn` / 3× `equalizer` / `loudnorm` + volume/pan. |
| `engine/beat_detector.py` | `beat_times_ms` — librosa beat frames → ms (for future beat sync). |
| `ui/panels/audio_mixer.py` | Per-track strip; Video+Audio: denoise, EQ, loudnorm; subs strip export-only. |
| `ui/panels/ai_sidebar.py` | AI action buttons (`auto_edit`, `music_suggest`, …); emits `action_requested(id, label)`. |
| `engine/ffmpeg_runner.py` | Single source of truth for FFmpeg/FFprobe paths + version probe. |
| `engine/media_probe.py` | Synchronous ffprobe wrapper -> `MediaInfo`. |
| `engine/preview_engine.py` | `VlcPreviewEngine` - safe libvlc import, hwnd bind, position polling. |
| `engine/project.py` | `ProjectModel` (ripple/roll flags, `previous_adjacent_on_track`, **color_reference_clip_id** + `color_reference_changed`), `TrackSettings` (Phase 10: denoise / EQ / loudnorm), `Clip` (speed, `source_fps`, `audio_offset_ms`, `waveform_data`, transitions), `replace_clip_media()`, `replace_entire_state` (15.4 recovery), signals. |
| `engine/project_io.py` | Phase 15.4: `pickle` snapshot of `_Project` + ripple/roll; `pack_project_snapshot` / `apply_snapshot_to_model` / `snapshot_data_has_recoverable_timeline`. |
| `engine/project_autosave.py` | Phase 15.4: `write_session_autosave` / `read_session_autosave` / `clear_session_autosave` → `data/autosave.session`. |
| `utils/crash_reporter.py` | Phase 15.4: `install_crash_reporter` — unhandled exception copies `logs/ghost.log` to `logs/crash-*.log` and shows path in a `QMessageBox` (moved from inline `main.py`). |
| `engine/cut_worker.py` | `TrimExportWorker(BaseWorker)` - ffmpeg -ss/-to/-c copy with `-progress` parsing. |
| `engine/audio_extract.py` | Synchronous ffmpeg helper to produce a 16 kHz mono WAV. |
| `engine/silence_detect.py` | ffmpeg `silencedetect` wrapper returning `SilenceRange[]`. |
| `engine/subtitles.py` | `Segment` dataclass + `.srt` writer + short-segment merger. |
| `engine/subtitle_worker.py` | `SubtitleWorker(BaseWorker)` - extract audio + Gemini transcribe. |
| `engine/smart_cut_worker.py` | `SmartCutWorker(BaseWorker)` - silencedetect -> `CutSuggestion[]`. |
| `engine/broll_worker.py` | `BrollWorker(BaseWorker)` - transcript -> `BrollIdea[]`. |
| `engine/burnin_worker.py` | `BurnInWorker(BaseWorker)` - re-encode with ffmpeg `subtitles` filter. |
| `engine/worker.py` | `BaseWorker(QThread)` with `progress/log/finished_ok/failed` signals. |
| `ai/gemini_client.py` | Gemini 2.5 Flash: `transcribe_audio`, `suggest_broll`, `plan_smart_cut`, `plan_auto_edit` (Phase 11.1), `score_segments_for_highlight` (Phase 11.2), `suggest_color_match_settings` (11.3), `suggest_music_moods_from_text` (11.4), `maya_chat_reply` (persona **Maya**), `detect_face_box` / `FaceBox` (Phase 13.1). |
| `engine/auto_edit_worker.py` | `AutoEditWorker` — extract → transcribe → `plan_auto_edit` → hull trim; `AutoEditResult`. |
| `engine/highlight_reel_worker.py` | `HighlightReelWorker` — transcribe → `score_segments_for_highlight` → greedy ranges → `build_highlight_reel_cmd`. |
| `engine/color_match_worker.py` | `ColorMatchWorker` — ref+target mid-frame JPEGs → `suggest_color_match_settings` → clamped `ColorSettings` (keeps `lut_id`). |
| `engine/music_library.py` | `load_catalog`, `list_tracks_for_moods`, `path_for_track` — `assets/music/catalog.json`. |
| `engine/music_suggest_worker.py` | `MusicSuggestWorker` — segment extract → transcribe → Gemini moods → catalog entries. |
| `ui/dialogs/music_suggest_dialog.py` | Transcript + matching tracks; **Import at playhead** → `TRACK_AUDIO`. |
| `engine/text_clip.py` | `TextClip` / `TextAnimation` / optional `template_id` (12.1) / `kinetic_words` + `kinetic_style` (12.2); `build_text_draw_vf_chain` → `_kinetic_drawtext_chain` or `title_animator` or single `drawtext`. |
| `engine/title_animator.py` | `assets/templates/titles/manifest.json` — `build_text_clip_from_preset`, template `drawtext` filter chains. |
| `engine/kinetic_text.py` | `compute_kinetic_layout`, audio beat → timeline mapping. |
| `engine/kinetic_text_worker.py` | `KineticTextWorker` — runs layout (beat detection may be slow). |
| `ui/dialogs/animated_title_dialog.py` | Preset grid → `insert_text_clip` (**Text / Titles → Title templates…**). |
| `ui/dialogs/kinetic_text_dialog.py` | Lyrics + audio / markers → `add_text_clip` with `kinetic_words` (**Kinetic text…**). |
| `engine/highlight_reel_ffmpeg.py` | `build_highlight_reel_cmd` — single-input trim/concat per ExportPreset. |
| `ui/dialogs/auto_edit_dialog.py` | Style combo for Auto Edit (vlog / fast / …). |
| `ui/dialogs/highlight_reel_dialog.py` | Target duration (s) + mood for highlight reel export. |
| `engine/whisper_worker.py` | `WhisperDownloadWorker` / `WhisperTranscribeWorker` (local Whisper). |
| `engine/maya_chat_worker.py` | `MayaChatWorker` — Gemini chat with transcript context. |
| `ui/panels/maya_chat_panel.py` | `MayaChatDock` — transcript + chat UI. |
| `ui/gaming/gaming_panel.py` | `GamingDock` — URL + folder, `yt-dlp` download; **View → Gaming panel** / `Ctrl+G`. |
| `engine/gaming/video_downloader.py` | `VideoDownloadWorker` — `yt_dlp` download with progress. |
| `ui/dialogs/subtitles_dialog.py` | Editable captions + export / burn / **Animated style…** (`caption_style_dialog`). |
| `ui/dialogs/smart_cut_dialog.py` | Checkbox list of cut suggestions with Apply. |
| `ui/dialogs/broll_dialog.py` | Card list of B-roll ideas with Pexels / Pixabay / YouTube links. |
| `ui/dialogs/export_settings_dialog.py` | Export preset UI; `load_stored_preset` / `save_preset` via `QSettings`. |
| `engine/export_presets.py` | `ExportPreset` + defaults (MP4 H.264 1080p medium). |
| `engine/encode_export_worker.py` | `EncodeExportWorker` (single clip); `TimelineMergeExportWorker` (merge + optional `sidechaincompress` duck of AUX vs video bus). |
| `engine/beat_sync_worker.py` | `BeatSyncWorker` — `beat_times_ms` filtered to clip range → timeline ms. |
| `ui/dialogs/beat_sync_dialog.py` | Pick AUDIO clip or file → detect beats → `set_beat_markers`. |
| `engine/render_queue.py` | `SequentialRenderRunner` — serial export job queue. |
| `utils/paths.py` | Canonical project paths: `LOGS_DIR`, `DATA_DIR`, `AUTOSAVE_PATH`. |
| `utils/version.py` | `CURRENT_VERSION`; optional `GH_EDITOR_RELEASES_REPO` from `.env`. |
| `utils/updater.py` | `fetch_latest_release`, semver compare, `UpdateCheckThread`. |
| `ui/dialogs/update_dialog.py` | Release notes + open release URL in browser. |
| `utils/prefs.py` | `QSettings` under `GhostEditor/preferences`: default export dir, skip export dialog, window geometry, update-on-startup, GitHub repo override; **onboarding** `completed_tutorial` (15.1); **api_keys** `gemini` / `pexels` / `pixabay` (optional; override `.env`). |
| `utils/credentials.py` | Apply `.env` then saved API keys to `os.environ` at launch and after **Preferences** save. |
| `ui/dialogs/preferences_dialog.py` | Tabbed Preferences: Export, Editor, **Credentials** (Gemini, Pexels, Pixabay), Updates. |
| `utils/logger.py` | Project-wide loguru setup (stderr + `logs/ghost.log`). |

## 6. Runtime Signal Flow (Phase 2)

```text
AssetLibrary  --QDrag urls--------------------> TimelinePanel.drop  -> MainWindow.import_media
AssetLibrary  --asset_double_clicked(path)----> MainWindow.import_media
MainWindow    --probe_media(path)-------------> ProjectModel.add_clip
ProjectModel  --clip_added/updated/removed----> TimelinePanel (re-render)
ProjectModel  --position_changed(ms)----------> TimelinePanel (playhead)
TimelinePanel --seek_requested(ms)------------> MainWindow  --> PreviewEngine.seek
PreviewEngine --position_changed(ms)----------> MainWindow  --> ProjectModel.set_position
TimelinePanel --trim_export_requested(id)-----> MainWindow  --> TrimExportWorker (QThread)
TrimExportWorker --progress/log/ok/fail-------> MainWindow (status bar + toast)
```

### Runtime Signal Flow (Phase 4 exports)

```text
MainWindow    --Export Settings / Export with Settings / Batch------------> ExportSettingsDialog or load_stored_preset
MainWindow    --enqueue TrimExportWorker | EncodeExportWorker-------------> SequentialRenderRunner.start
SequentialRenderRunner --task_started/progress/succeeded/failed/all_finished-> MainWindow (status bar + QProgressBar)
```

### Runtime Signal Flow (Phase 5.1 transitions)

```text
ClipItem      --transition_set(clip_id, before, after)--------------------> MainWindow._on_transition_set -> ProjectModel.set_clip_transition + CommandHistory
TimelinePanel --transition_dialog_requested(clip_id)--------------------> MainWindow -> TransitionsDialog -> set_clip_transition
MainWindow    --Export Timeline (Single File)-----------------------------> TimelineMergeExportWorker -> merged MP4/WebM
TimelinePanel --speed_dialog_requested(clip_id)---------------------------> MainWindow -> SpeedDialog -> SpeedWorker -> replace_clip_media
```

### Runtime Signal Flow (Phase 3)

```text
MainWindow    --drop urls (anywhere)-----------> _import_media (same as timeline)
AISidebar     --action_requested(id)---------> _on_ai_action -> clip pick
MainWindow    --> SubtitleWorker / SmartCutWorker / BrollWorker (QThread)
Workers       --finished_ok------------------> SubtitlesDialog / SmartCutDialog / BrollDialog
SubtitlesDialog --burn_in_requested(srt)------> BurnInWorker -> new MP4
SmartCutDialog --Apply------------------------> ProjectModel split_clip_at + remove_clip
```

### Runtime Signal Flow (Maya + Whisper)

```text
AISidebar     --whisper_download_requested-----> WhisperDownloadWorker (cache model)
MayaChatDock  --transcribe_requested(payload)--> WhisperTranscribeWorker -> transcript QPlainTextEdit
MayaChatDock  --send_message_requested(text)---> MayaChatWorker -> maya_chat_reply (Gemini, persona Maya)
View / sidebar --toggle------------------------> MayaChatDock visible / hidden
```

## 7. Roadmap

### Phase 1 - Foundation
- [x] Project structure setup
- [x] Main GUI layout (PySide6, nested QSplitters)
- [x] Theme and stylesheet (dark neon-ghost)
- [x] FFmpeg environment check (status bar indicator)
- [x] Logging system (loguru, rotating file)
- [x] QThread worker base class
- [x] Gemini client stub + `.env.example`
- [x] `map.md` initialized

### Phase 2 - Core Editor Features
- [x] Preview engine chosen: python-vlc (libvlc)
- [x] Video import workflow (double-click + drag-drop from Asset Library)
- [x] Real clip objects (move, trim handles with left/right drag, snapping to neighbors + playhead)
- [x] Trim & Export via FFmpeg `-ss/-to -c copy` under `TrimExportWorker(BaseWorker)`
- [x] Playhead sync between Preview and Timeline
- [x] Split-at-playhead (`S`), Delete selected (`Del`), Home/End shortcuts

### Phase 3 - AI Integration
- [x] Transcription backend chosen: **Gemini 2.5 Flash** (audio upload + JSON segments).
- [x] Auto subtitles with editable review dialog, `.srt` export, and burn-in via ffmpeg `subtitles` filter.
- [x] Smart Cut via ffmpeg `silencedetect` + review dialog that splits + deletes approved ranges.
- [x] B-Roll suggester: Gemini reads transcript, returns idea cards with Pexels / Pixabay / YouTube search links.
- [ ] (Future polish) Gemini-reasoned Smart Cut layered on top of `silencedetect` (stub already in `plan_smart_cut`).

### Phase 4 - Finalization
- [x] Export settings dialog (MP4 / WebM, 1080p / 4K / source, H.264 / HEVC / VP9, quality presets + stream copy)
- [x] Render queue (`SequentialRenderRunner` — one FFmpeg job at a time, `Export n/N` progress)
- [x] PyInstaller build script (`scripts/build_pyinstaller.ps1`; `PyInstaller` in `requirements.txt`)
- [x] Crash log snapshot (`logs/crash-*.log` copy of `ghost.log` + deferred message on fatal error)

### Phases 5–9

Detailed tasks, acceptance tests, and checkboxes: **`plan.md`**. Update that file
and this `map.md` whenever a task ships or a module contract changes.

- [x] **Phase 9 — Manual editing pro** — ripple/roll, J/L `audio_offset_ms` + dialog, `source_fps` + keyboard trim, `waveform_worker` + `Clip.waveform_data`, multi-select move/delete — see `plan.md` §Phase 9.
- [x] **5.1 Transitions** — `Clip.transition_out`, timeline handle + `TransitionsDialog`,
  `TimelineMergeExportWorker` (`xfade` / `acrossfade` / `concat`), **Export Timeline (Single File)…**
- [x] **5.2 Speed** — `Clip.speed`, timeline duration / width + preview mapping, `SpeedDialog`,
  `SpeedWorker` (temp re-encode), **Change Speed…** context menu.
- [x] **5.3 Audio mixer** — `TrackSettings`, `AudioMixerPanel`, `engine/audio_mix.py`,
  merged export + encode-with-settings apply mix (`encode_export_worker`).
- [x] **5.4 Keyframes** — `engine/keyframe.py`, `Clip.keyframe_tracks`, `KeyframePanel`,
  `filter_builder.py` (opacity + zoompan), `EncodeExportRequest.clip` (see `plan.md`)
- [x] **6.1 Color / LUT** — `ColorSettings`, `ColorPanel`, `lut_catalog`, `assets/luts/*.cube`,
  grading chain in encode (see `plan.md`)
- [x] **6.2 Effects** — `engine/effects.py`, `Clip.effects`, `EffectsDialog`, timeline menu (see `plan.md`)
- [x] **6.3 Chroma key** — `ChromaKeySettings`, `ChromaKeyDialog`, `chromakey` in export chain (see `plan.md`)
- [x] **6.4 Overlay / PiP** — `TRACK_OVERLAY`, `pip_export.py`, `PipDialog`, `scale2ref`+`overlay` in encode
  (single main clip + per-clip batch); multi-clip merged export warns (see `plan.md`)
- [x] **7.1 Text / titles** — `TRACK_TEXT`, `TextClip` + `TextPanel`, `drawtext` in `encode_export_worker`
  (single-clip exports + one-clip merged); multi-clip merged warns (see `plan.md`)
- [x] **7.2 Lower thirds** — `assets/templates/lower_thirds/manifest.json`, `lower_third_catalog.py`,
  `LowerThirdDialog`, **Lower third…** in `TextPanel` (see `plan.md`)

## 8. Open Decisions

| # | Decision | Phase | Notes |
| --- | --- | --- | --- |
| 1 | ~~Preview engine~~ | ~~2~~ | **Resolved: python-vlc.** Requires matching-arch VLC install. |
| 2 | ~~Transcription backend~~ | ~~3~~ | **Resolved: Gemini 2.5 Flash** via `client.files.upload` + JSON response schema. |
| 3 | ~~Smart Cut strategy~~ | ~~3~~ | **Resolved: ffmpeg `silencedetect` first pass.** Gemini-reasoned pass wired (`plan_smart_cut`) for a later polish. |
| 4 | ~~Re-encode export presets~~ | ~~4~~ | **Resolved:** `ExportPreset` + `EncodeExportWorker` + settings dialog. |
| 5 | ~~B-roll automatic download~~ | ~~8.4~~ | **Resolved:** Pexels + Pixabay clients, **Stock** tab (`MediaLibraryPanel`), `DownloadWorker`; user must follow provider licenses. |

## 9. Changelog

- **2026-04-24 (Build)** - Single `requirements.txt` includes `PyInstaller`; `scripts/build_pyinstaller.ps1` uses only `.venv\Scripts\python.exe`.
- **2026-04-24 (Preferences)** - **Credentials** tab: `utils/credentials.py`, `prefs` `api_keys/*`, `apply_stored_api_keys_to_environ` in `main.py` + on OK; `reset_client_cache`; `.env.example` + README note.
- **2026-04-24 (Docs)** - Removed all legacy root `ghost_editor_*.plan.md` copies (incl. `phase_4`); **single** backlog file: `FUTURE_ROADMAP.md`. `plan.md` + `map.md` remain the execution sources of truth.
- **2026-04-24 (Phase 15.1)** - `ui/onboarding/tutorial_overlay.py` + `tutorial_steps.py` (8-step tour, spotlight); `has_completed_tutorial` / `set_tutorial_completed` in `utils/prefs.py`; `MainWindow.tutorial_target_rect`; **Help → Interactive tutorial…**; first-launch offer ~200ms after show.
- **2026-04-24 (Phase 15.4)** - `utils/crash_reporter.py` (`install_crash_reporter`); `engine/project_io.py` + `project_autosave.py` + `data/autosave.session`; `recovery_dialog`; `ProjectModel.replace_entire_state`; `TimelinePanel.sync_ripple_roll_from_project`.
- **2026-04-24 (Phase 14.4)** - `generate_chapters` / `ChaptersWorker` / `ChaptersDialog` / `AddTextClipCommand`, **AI → AI chapter timestamps…** (YouTube copy + optional text labels).
- **2026-04-24 (Phase 14.3)** - `detect_all_faces` / `FaceBlurWorker` / `FaceBlurDialog`, timeline **Face blur (privacy)…** (blur patch export).
- **2026-04-24 (Phase 14.2)** - `assets/captions/manifest.json`, `caption_animator` (ASS), `caption_style_worker`, `CaptionStyleDialog`, **Subtitles → Animated style…** (7 presets).
- **2026-04-24 (Phase 14.1)** - `transcribe_whisper_segments` / `find_short_worthy_segments` / `ContentSplitWorker` / `ContentSplitDialog`, **AI → Long video → Shorts…** (9:16 MP4s to a folder).
- **2026-04-24 (Phase 13.4)** - `SEOMetadata` + `generate_seo_metadata`, `SeoMetadataWorker`, `SeoDialog`, **AI → AI SEO metadata…** (transcript, platform, editable fields + copy).
- **2026-04-24 (Phase 13.3)** - `ThumbnailWorker` + `thumbnail_compose` (Pillow), `suggest_thumbnail_layout`, **AI → AI Thumbnail…** (1280×720 JPEG).
- **2026-04-24 (Phase 13.2)** - `P1080x1080` square, `batch_platform_export` + **File → Batch platform export…** (YouTube / Shorts / Instagram / X subfolders, sequential `TimelineMergeExportWorker`).
- **2026-04-24 (Phase 13.1)** - `face_track` / `FaceTrackWorker`, `Clip.face_focus_*`, `vertical_short_face_center_crop` for 1080×1920/720×1280, timeline **Face track (9:16 export)…**, `detect_face_box` in `gemini_client`.
- **2026-04-24 (Phase 12.4)** - `end_screen_ffmpeg` / `end_screen_worker`, `assets/templates/endscreens/manifest.json`, `EndScreenDialog`, **File → YouTube end screen…** (full-frame `TRACK_VIDEO` at tail; drawtext `font=Arial` / project-relative `fontfile` with encode `cwd=APP_ROOT` on Windows).
- **2026-04-24 (Phase 12.3)** - Expanded `TransitionType` (xfade pack), `transitions_dialog` tooltips, `assets/transitions/xfade_pack.json`.
- **2026-04-24 (Phase 12.2)** - `kinetic_text` + `kinetic_text_worker` + `KineticTextDialog`; `TextClip.kinetic_words` / `_kinetic_drawtext_chain`; **Text / Titles → Kinetic text…**.
- **2026-04-24 (Phase 12.1)** - `title_animator`, `assets/templates/titles/manifest.json` (20 presets), `TextClip.template_id`, `AnimatedTitleDialog`, **Text / Titles → Title templates…**.
- **2026-04-24 (Phase 11.3 / 11.4)** - `color_match_worker` + `suggest_color_match_settings`; `color_reference_clip_id` on `ProjectModel`; timeline color ref + match; `assets/music` + `music_library` + `music_suggest_worker` + `MusicSuggestDialog`; **AI → Music Suggest**.
- **2026-04-24 (Phase 11.2)** - `HighlightReelWorker`, `highlight_reel_ffmpeg`, `score_segments_for_highlight`, `HighlightReelDialog`; **AI → Highlight Reel** exports a scored montage to a new file (timeline unchanged).
- **2026-04-24 (Phase 11.1)** - `AutoEditWorker` + `plan_auto_edit` + `AutoEditDialog`; **AI → Auto Edit** trims one clip via Gemini; `TrimClipCommand` on success.
- **2026-04-24 (10.1 / 10.2)** - Merge export **sidechaincompress** (Audio strip “Duck to video” + timing/thr/ratio); `ProjectModel` beat markers; `engine/beat_sync_worker.py`, `ui/dialogs/beat_sync_dialog.py` (**Edit → Beat sync…**), `BeatMarkLineItem` on `timeline_items` / `timeline_panel`.
- **2026-04-24 (Phase 10 partial)** - `TrackSettings` + `engine/audio_mix.py` export-time **afftdn** / 3× **equalizer** / **loudnorm**; `ui/panels/audio_mixer.py` controls on Video+Audio strips; `engine/beat_detector.py` (`librosa` + `soundfile` in `requirements.txt`); tools tab min height; voiceover still backlog.
- **2026-04-24 (Gaming scaffold)** - `engine/gaming/video_downloader.py` (`VideoDownloadWorker`, yt-dlp), `ui/gaming/gaming_panel.py` (`GamingDock`), **View → Gaming panel** / `Ctrl+G`; `requirements.txt` adds `yt-dlp`. Phases 10–16 remain roadmap work.
- **2026-04-24 (Phase 9)** - Manual Editing Pro: `engine/ripple_edit.py` (roll/ripple, `RollEditCommand`), `ProjectModel.ripple_mode` / `roll_mode` / `previous_adjacent_on_track`, timeline Ripple & Roll tools; `Clip.audio_offset_ms`, `engine/jl_cut.py`, `JLCutDialog`, `SetAudioOffsetCommand`, encode `-af` merge; `Clip.source_fps`, `trim_clip_by_frames`, arrow-key trim; `waveform_worker` + `Clip.waveform_data` + timeline paint; Ctrl+A same-track select, multi-clip same-track move via `MacroCommand`. See `plan.md` Phase 9.
- **2026-04-19 (Maya + Whisper)** - Maya system prompt: mirror user language (EN / HI / Hinglish). Maya panel:
  **Transcribe language** combo (ISO lock or Auto); `WhisperTranscribeRequest.language` → `faster-whisper`.
- **2026-04-19 (UI)** - Main layout: **Mixer / Keyframes / Color / Text** in one **tab bar** under the timeline (fixes excessive vertical height + fullscreen). **Maya** dock defaults to **right** dock area with explicit width; **Chat with Maya** raises dock + status hint; `GEMINI_API_KEY` reminder when unset.
- **2026-04-19 (Release checklist)** - `README.md` expanded (features, `.env`, layout); `requirements.txt` documents
  stdlib HTTP; `main.py` crash dialog text references attaching `ghost.log` snapshot; `plan.md` final checklist reviewed
  (PyInstaller smoke test remains manual if shipping a binary).
- **2026-04-19 (Phase 8.7)** - Preferences: `utils/prefs.py`, `PreferencesDialog` (**Edit → Preferences…**, `Ctrl+,`),
  default export folder + optional export-without-dialog, remembered window geometry, update-check-on-startup toggle,
  GitHub repo override; `main.py` respects update pref; `SubtitlesDialog` `.srt` export uses same export prefs.
- **2026-04-19 (Phase 8.6)** - Auto-update: `utils/version.py` + `utils/updater.py` (GitHub `releases/latest`,
  stdlib HTTP), `UpdateDialog`, `main.py` delayed background check, status bar banner + **Help → Check for Updates…**;
  `.env` key `GH_EDITOR_RELEASES_REPO` (`owner/repo`).
- **2026-04-19 (Phase 8.5)** - Undo/redo: `engine/command_history.py` (`CommandHistory`, add/remove/move/trim/split,
  color with coalescing, transition/effects/chroma/pip/sticker, text remove, multi-delete `MacroCommand`);
  `ProjectModel.insert_clip`, `insert_text_clip`, `trim_clip` timeline start, `split_clip_at(..., right_clip_id=)`;
  timeline trim/move signals carry full before/after; main window **Edit → Undo/Redo** + **Ctrl+Shift+Z** redo.
- **2026-04-19 (Phase 8.4)** - Stock media: `pexels_client`, `pixabay_client`, `stock_search_worker`, `download_worker`,
  `MediaLibraryPanel` (B-roll / Music / SFX), main window **Local | Stock** asset tabs; `.env.example` API keys;
  Open Decision #5 closed.
- **2026-04-19 (Phase 8.3)** - Reframe: `ReframeDialog` (9:16, 16:9, 1:1, 4:5), `ReframeWorker` crop+scale;
  **Smart** uses Gemini on a mid-clip JPEG (`suggest_reframe_focal_point`); timeline **Reframe…** on VIDEO clips.
- **2026-04-19 (Phase 8.2)** - Smart Cut v2: `CutSuggestion.confidence` / `category`, richer `plan_smart_cut` prompt,
  `SmartCutV2Worker` (silence + Gemini transcript + cuts), `SmartCutV2Dialog`, AI sidebar button; v1 silence cuts
  tagged as `silence`.
- **2026-04-19 (Phase 8.1)** - Platform export: `ResolutionMode` vertical/exact sizes, `PLATFORM_PRESETS`,
  export dialog **Platform presets** tab + aspect / Shorts duration warnings (first VIDEO clip + timeline length).
- **2026-04-19 (Phase 7.4)** - Stickers: `StickerSettings` (`loop`), `sticker_worker`, asset library gold rows for
  GIF/WebP, **Sticker / GIF…** on overlay context menu, `EncodeExportWorker` PiP path loops sticker inputs and
  trims to overlap duration when **Loop animation** is on (single-clip / single-clip merged export).
- **2026-04-19 (Phase 7.3)** - Intro / outro: `assets/templates/intros/manifest.json`, `intro_catalog`,
  `intro_worker` (lavfi color MP4 stubs + `IntroGenerateWorker`), `ProjectModel.shift_timeline_ms` /
  `insert_intro_outro_bundle`, `IntroDialog` (style swatch, optional title, outro checkbox) under **File → Intro / Outro…**.
- **2026-04-19 (Phase 7.2)** - Lower thirds: manifest + `lower_third_catalog`, `LowerThirdDialog` (headline/subtitle,
  duration), inserts styled `TextClip` at playhead; `add_text_clip` takes `x_expr` / `y_expr` / colors / box.
- **2026-04-19 (Phase 7.1)** - Titles: `TextClip`, `TextAnimation`, `TRACK_TEXT` timeline lane + `TextClipItem`,
  `TextPanel`, FFmpeg `drawtext` (+ optional `alpha` fades) on single-clip encode / batch / single-clip merged export.
- **2026-04-19 (Phase 6.4)** - PiP: `TRACK_OVERLAY` lane, `PipSettings` / `PipDialog`,
  `pip_export.pip_bundle_for_main_video_clip`, dual-input `EncodeExportRequest.pip`
  (`scale2ref`, `overlay`, `enable=`); stream copy disabled when PiP applies; merged
  multi-clip warns overlays not composited.
- **2026-04-19 (Phase 6.3)** - Chroma key: `ChromaKeySettings`, FFmpeg `chromakey` after preset
  scale, dialog with single-frame preview, timeline **Chroma Key…** on video clips.
- **2026-04-19 (Phase 6.2)** - Effects stack: `engine/effects.py` (bars, grain, vignette, sharpen),
  `EffectsDialog`, `Clip.effects` in export chain after color grading.
- **2026-04-19 (Phase 6.1)** - Color: `ColorSettings`, LUT catalog + 12 generated `.cube`
  presets, `ColorPanel`, Windows-safe `lut3d=file=` paths (`C\:` escape, spaces quoted).
- **2026-04-19 (Phase 5.4)** - Keyframes: `Keyframe` / `KeyframeTrack`, clip panel under mixer,
  scene `clip_selection_changed`, `filter_builder` (`zoompan` + `geq` opacity),
  `EncodeExportRequest.clip` for single-clip / single-clip merged export; multi-clip
  merged export warns and ignores per-clip keyframes.
- **2026-04-19 (Phase 5.3)** - Audio mixer: `TrackSettings` on `ProjectModel`,
  `ui/panels/audio_mixer.py` (video / audio / subs strips), `engine/audio_mix.py`,
  `EncodeExportRequest.audio_filter` and `TimelineMergeExportRequest` audio-track
  clips + `track_settings` in `encode_export_worker` merge graph.
- **2026-04-19 (Phase 5.2)** - Speed: `Clip.speed`, `source_span_ms` / scaled `duration_ms`,
  `SpeedDialog`, `SpeedWorker` (`setpts`, `atempo`, `minterpolate` &lt; 0.5× forward),
  `ProjectModel.replace_clip_media`, preview `_preview_to_timeline_ms` respects speed;
  timeline **Change Speed…**. `plan.md` §5.2 done.
- **2026-04-19 (Phase 5.1)** - Transitions: `engine/transitions.py`, `Clip.transition_out`,
  timeline transition zone + `transition_set`, `ui/dialogs/transitions_dialog.py`,
  `TimelineMergeExportWorker` + **File → Export Timeline (Single File)…** (merged
  export with `xfade`/`acrossfade`). `plan.md` §5.1 checkboxes updated.
- **2026-04-19 (Planning)** - Added root `plan.md` — Phases 5–8 execution plan,
  per-task tests, and maintenance rule alongside `map.md`. Roadmap §7 links here.
- **2026-04-19 (Maya + Whisper)** - `faster-whisper` integration: download-model
  button, `WhisperTranscribeWorker`, docked **Maya** chat panel (Gemini
  answers as assistant name Maya using local Whisper transcript). View →
  Maya Chat panel (`Ctrl+M`). `audio_extract.AudioSegmentRequest` for trim
  ranges.
- **2026-04-19 (Phase 4)** - Export presets (`export_presets`, `encode_export_worker`),
  `SequentialRenderRunner`, `ExportSettingsDialog` + File menu entries (batch
  timeline export, export-with-settings), crash log snapshots in `main.py`,
  `scripts/build_pyinstaller.ps1`.
- **2026-04-19** - Added `ghost_editor_phase_3.plan.md` (Cursor-style plan mirror),
  README Phase 3 status, and Phase 3 runtime signal flow in §6.
- **2026-04-18 (Phase 3)** - AI automations shipped: Gemini 2.5 Flash
  transcription with editable review table and `.srt` export, burn-in via
  ffmpeg `subtitles` filter, Smart Cut powered by `silencedetect` with a
  checkbox review dialog, Gemini B-roll suggester with Pexels/Pixabay/
  YouTube search shortcuts. Window-level drop target and "Choose Folder..."
  asset library so the user can import from anywhere.
- **2026-04-18 (Phase 2)** - Core editor shipped: VLC preview engine, ffprobe
  import, ProjectModel, interactive timeline (move/trim/snap/split/delete),
  bidirectional playhead sync, `TrimExportWorker` with live ffmpeg
  `-progress` parsing, Space/S/Del/Home/End shortcuts, Ctrl+I import dialog.
- **2026-04-18 (Phase 1)** - Foundation complete: scaffolding, dark theme,
  4-panel window, FFmpeg probe, logger, worker base, Gemini stub, `map.md`.
