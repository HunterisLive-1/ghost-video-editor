# Ghost Editor — Future & backlog

This file replaces the removed root plan snapshots  
(`ghost_editor_foundation_*.plan.md`, `ghost_editor_phase_2_*.plan.md`, `ghost_editor_phase_3.plan.md`, `ghost_editor_phase_4.plan.md`, `ghost_editor_phases_9to16_cursor_plan.md`).  
**Day-to-day execution status** stays in **`plan.md`**, **architecture** in **`map.md`**.

---

## Shipped (historical only — do not use old files)

| Era | What it was | Today |
| --- | --- | --- |
| Foundation / Phase 1 | Scaffold, theme, FFmpeg, `BaseWorker`, `map.md` | Done |
| Phase 2 | VLC preview, `ProjectModel`, timeline, trim export | Done |
| Phase 3 | Gemini subtitles, Smart Cut, B-roll, burn-in | Done |
| Phase 4 | Export presets, render queue, export dialog, PyInstaller script, crash log copy | Done — see **`plan.md`** Phase 4 / **`map.md`** |
| Phases 5–14 + most of 9 | See **`plan.md`** checkboxes and **`map.md`** §7 / changelog | Largely done |

---

## Product gaps (not a numbered “phase”)

- **Real project file** — **File → New / Open / Save** still need a on-disk project format (JSON or other); autosave in `data/autosave.session` is **recovery only**, not a user project.
- **PyInstaller build** — smoke test on a clean Windows machine before distributing a binary (`plan.md` release checklist).

---

## Phase 15 — remaining polish (from the old 9–16 plan)

| Item | Notes |
| --- | --- |
| **15.3 Performance** | Preview frame cache (LRU), lazy probe, timeline viewport culling, optional Gemini rate limit / queue |
| **15.5 One-click installer** | Inno Setup / `package_release.ps1`, VLC + `.env` hints, Start Menu, uninstaller |

**Already in tree:** 15.1 (onboarding), 15.4 (crash reporter + autosave + recovery).

---

## Phase 16 — later

- **16.1** — Cloud project backup (Drive/OneDrive OAuth, small files only, version history)
- **16.2** — Team: shared links, timeline comments, roles (very future)

---

## `map.md` “Post–Phase 8” backlog (ideas)

- Plugin / FFmpeg filter wrappers  
- Cloud sync to Drive/Dropbox (overlaps 16)  
- BPM-detect, snap to beats (beyond current beat sync)  
- Deeper motion tracking (attach text/sticker)  
- AI voiceover (TTS / third-party)

---

## Marketing / positioning (optional)

*Tagline: “AI edits. You create.”* — NLE + AI + local/offline focus; use when writing store copy or pitch decks.

---

*Consolidated 2026-04-24. Update this file when you add or drop a major future initiative; keep detailed task checklists in `plan.md`.*
