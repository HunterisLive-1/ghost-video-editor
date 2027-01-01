# Ghost Editor

**Built by The Hunter AI** · [Subscribe on YouTube: The Hunter AI](https://www.youtube.com/@TheHunter-AI)

Free and open source (MIT). This is an early version (0.1.0): expect rough edges, and pull requests are welcome.

A standalone desktop **AI video editor** for Windows: multi-track timeline, VLC preview, FFmpeg export, and Gemini-assisted workflows (subtitles, smart cuts, B-roll ideas, Maya chat).

Full architecture and file map: **[map.md](map.md)**. Phase plan: **[plan.md](plan.md)**.  
**हिंदी + English उपयोग गाइड:** **[guide.md](guide.md)** (venv, पहली बार सेटअप, बिल्ड से पहले टेस्ट)।

## Requirements

- **Python 3.10+** (64-bit recommended)
- **Windows 10/11**
- **FFmpeg** — not included in this repo. Download [this build](https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip), then copy `ffmpeg.exe` and `ffprobe.exe` from its `bin` folder into a folder named `ffmpeg` in the project root. The app looks only there, not on `PATH`.
- **VLC Media Player (64-bit)** from [videolan.org](https://www.videolan.org/vlc/) — preview uses `python-vlc`; VLC bitness must match Python. If VLC is missing, the preview panel shows a fallback and the rest of the editor still runs.

## Setup

```bash
git clone https://github.com/HunterisLive-1/ghost-video-editor.git
cd ghost-video-editor
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

`faster-whisper` downloads model weights on first use (or use **Download Whisper model** in the app). First transcription on CPU can take several minutes.

### Configuration

**Option A — `.env`:** Copy **`.env.example`** to **`.env`** in the project root.  
**Option B — UI:** **Edit → Preferences…** (`Ctrl+,`) → **Credentials** to save Gemini, Pexels, and Pixabay keys in app storage (overrides `.env` for that key when the field is not empty; no restart needed).

| Variable | Purpose |
| --- | --- |
| `GEMINI_API_KEY` | Subtitles, Smart Cut v2, B-roll, Maya chat, reframe hints |
| `PEXELS_API_KEY` / `PIXABAY_API_KEY` | Optional — **Stock** tab (search + download) |
| `GH_EDITOR_RELEASES_REPO` | Optional — `owner/repo` for **Help → Check for Updates** (or set in **Preferences → Updates**) |

## Run

```bash
python main.py
```

## Features (summary)

- **Editing** — Timeline (video / overlay / text / audio), trim, split, move, transitions, speed, PiP, stickers, chroma key, effects, color + LUTs, keyframes, text titles, audio mixer.
- **Export** — Per-clip trim copy or re-encode with presets (**File → Export Settings**), batch clips, merged timeline; optional default export folder and “export without file dialog” in **Edit → Preferences…** (`Ctrl+,`).
- **AI** — Subtitles + burn-in, Smart Cut (silence / v2 with Gemini), B-roll ideas, Maya dock (Whisper + chat).
- **Assets** — Local library + **Stock** (Pexels / Pixabay) when API keys are set.
- **Undo / redo** — **Edit** menu — import, trim, split, delete, moves, color drags (coalesced), transitions, effects, etc.
- **Updates** — Optional background check against GitHub Releases; **Help → Check for Updates…**

## Project layout

| Path | Role |
| --- | --- |
| `main.py` | Entry: logging, exception hook (crash log snapshot), Qt bootstrap |
| `ui/` | Main window, theme, panels, dialogs |
| `engine/` | `ProjectModel`, FFmpeg workers (`BaseWorker` / `QThread`), export pipeline |
| `ai/` | Gemini client (`google-genai`) |
| `utils/` | Paths, logging, version, updater, **prefs** (`QSettings`) |
| `ffmpeg/` | You add `ffmpeg.exe` / `ffprobe.exe` here (git-ignored) |
| `logs/` | `ghost.log` (rotating); crash handler copies a timestamped snapshot here |

## Packaging

Standalone **.exe** (PyInstaller): use the project **`.venv`**, install **everything** (runtime + `PyInstaller` from the same `requirements.txt`), then:

```bat
.venv\Scripts\python -m pip install -r requirements.txt
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_pyinstaller.ps1
```

**FFmpeg:** if `ffmpeg\` has no `ffmpeg.exe` / `ffprobe.exe` (e.g. gitignored), the build script **downloads** a BtbN win64 build once, then PyInstaller **add-binary** se bundle mein aata hai.

**Output:** `dist\GhostEditor\GhostEditor.exe` — pura `dist\GhostEditor\` folder ship karo (`_internal\`, `ffmpeg\`, …). `utils/paths.py` frozen run ke liye `sys._MEIPASS` use karta hai.

**Windows installer (Inno Setup, optional):** [Inno Setup](https://jrsoftware.org/isinfo.php) install karo, phir project root se `ISCC.exe installer.iss`. Script **`dist\GhostEditor\`** copy karti hai. Output: `installer_output\GhostEditor_Beta_*_Setup.exe`. Version / publisher: `installer.iss` ke `#define` edit karo.


**After you ship an .exe:** preferences (default export folder, window geometry) and **API keys from Edit → Preferences → Credentials** are still saved per Windows user via **QSettings** (under the “Ghost Editor” org/app name) — not inside the `.exe`. Users do not need a `.env` file next to the install when they use the Credentials tab.

## Beta testing (testers)

Hinglish **Word** guide (colored headings + checklist): **`docs/Beta_Testing_Guide_Ghost_Editor.docx`**.  
Dubara generate: `pip install python-docx`, then `python scripts/generate_beta_guide_docx.py`.

## Status

Phases **1–8** core scope is implemented (timeline, export presets, Smart Cut v2, reframe, stock library, undo/redo, auto-update, preferences). See **map.md** changelog and **plan.md** for detail.

## License

[MIT](LICENSE)
