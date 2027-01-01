# Generate docs/Beta_Testing_Guide_Ghost_Editor.docx (Hinglish, colorful).
# Run from project root:
#   .venv\Scripts\python -m pip install python-docx
#   .venv\Scripts\python scripts\generate_beta_guide_docx.py

from __future__ import annotations

import sys
from pathlib import Path

try:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
except ImportError:
    print("Install: python -m pip install python-docx", file=sys.stderr)
    raise

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "Beta_Testing_Guide_Ghost_Editor.docx"

# Brand-ish colors for headings
C_TITLE = RGBColor(0x5E, 0xE6, 0xD0)  # mint
C_H1 = RGBColor(0x7C, 0x4D, 0xFF)  # purple
C_H2 = RGBColor(0xFF, 0x5E, 0x7A)  # coral
C_NOTE = RGBColor(0x8A, 0x8A, 0x96)  # gray


def _set_heading_color(paragraph, color: RGBColor) -> None:
    for run in paragraph.runs:
        run.font.color.rgb = color


def _add_bullet(doc: Document, text: str, bold_prefix: str | None = None) -> None:
    p = doc.add_paragraph(style="List Bullet")
    if bold_prefix and text.startswith(bold_prefix):
        r = p.add_run(bold_prefix)
        r.bold = True
        p.add_run(text[len(bold_prefix) :])
    else:
        p.add_run(text)


def _para_spacing(
    p,
    *,
    after: Pt | None = None,
    before: Pt | None = None,
    line_single: bool = True,
) -> None:
    pf = p.paragraph_format
    if after is not None:
        pf.space_after = after
    if before is not None:
        pf.space_before = before
    if line_single:
        pf.line_spacing_rule = WD_LINE_SPACING.SINGLE


def _add_labeled_bullet(doc: Document, label: str, rest: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    r = p.add_run(label)
    r.bold = True
    p.add_run(rest)
    p.paragraph_format.space_after = Pt(3)


def _add_checklist_table(
    doc: Document,
    rows: list[tuple[str, str, str]],
    *,
    header_fill: str = "5B2FD6",
) -> None:
    table = doc.add_table(rows=1, cols=3)
    hdr_cells = table.rows[0].cells
    headers = ("Area", "Kya try karein (detail)", "Pass / Notes")
    for cell, title in zip(hdr_cells, headers, strict=True):
        cell.text = title
        for par in cell.paragraphs:
            for run in par.runs:
                run.bold = True
                run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        tc = cell._tc
        tc_pr = tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:fill"), header_fill)
        tc_pr.append(shd)
    for a, b, c in rows:
        row = table.add_row().cells
        row[0].text = a
        row[1].text = b
        row[2].text = c


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    s = doc.sections[0]
    s.page_height = 15840000
    s.page_width = 12240000

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _para_spacing(t, after=Pt(2), before=Pt(0))
    r = t.add_run("Ghost Editor")
    r.bold = True
    r.font.size = Pt(26)
    r.font.color.rgb = C_TITLE
    t2 = doc.add_paragraph()
    t2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _para_spacing(t2, after=Pt(6), before=Pt(0))
    r2 = t2.add_run("Beta Testing — Features & Usage (Hinglish)")
    r2.bold = True
    r2.font.size = Pt(15)
    r2.font.color.rgb = C_H1
    when = doc.add_paragraph()
    when.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _para_spacing(when, after=Pt(8), before=Pt(0))
    rw = when.add_run("(Internal beta — kripya is document ko public share na karein jab tak team na bole.)")
    rw.italic = True
    rw.font.size = Pt(9)
    rw.font.color.rgb = C_NOTE

    intro = doc.add_paragraph()
    intro.add_run("Yeh guide un logon ke liye hai jo ")
    g = intro.add_run("Ghost Editor")
    g.bold = True
    intro.add_run(
        " beta chala kar flow, stability aur UX check kar rahe hain. Neeche steps short aur actionable hain; "
    )
    c = intro.add_run("checklist table")
    c.bold = True
    intro.add_run(" se end mein har area pe pass/notes mark kar sakte ho.")
    for run in intro.runs:
        run.font.size = Pt(11)
    _para_spacing(intro, after=Pt(4))

    intro2 = doc.add_paragraph(
        "Bug report: exact steps, expected vs actual, Windows build (e.g. 11 24H2), app version / build date, "
        "aur agar mile to screenshot + `logs` folder se relevant `.log` / crash file. "
        "Chhota 30s–2 min clip bhi helpful hota hai agar UI freeze / crash reproduce ho raha ho."
    )
    for run in intro2.runs:
        run.font.size = Pt(10)
    _para_spacing(intro2, after=Pt(6))
    for run in intro2.runs:
        run.font.color.rgb = C_NOTE

    h_cover = doc.add_paragraph()
    h_cover_run = h_cover.add_run("Pehle yeh 60 second mein (smoke)")
    h_cover_run.bold = True
    h_cover_run.font.size = Pt(12)
    h_cover_run.font.color.rgb = C_H2
    _para_spacing(h_cover, after=Pt(3), before=Pt(0))

    _add_labeled_bullet(
        doc,
        "Launch: ",
        "App kholne par crash to nahi; first-run / tutorial offer dikhe to skip bhi try karo (dono paths).",
    )
    _add_labeled_bullet(
        doc,
        "File: ",
        "Chhota video import → timeline par drop → playhead se 5–10s play → bina error ke. ",
    )
    _add_labeled_bullet(
        doc,
        "Prefs: ",
        "Edit → Preferences kholke save / cancel; optional: dummy path fields empty na chhodna agar required ho. ",
    )
    _add_labeled_bullet(
        doc,
        "Keys: ",
        "Ctrl+S / Ctrl+Z jahan applicable — undo se crash to nahi. ",
    )
    _add_labeled_bullet(
        doc,
        "Close: ",
        "Normal close; dubara kholke last project / recovery dialog (agar aaye) dekhna. ",
    )

    cover_tbl = doc.add_table(rows=1, cols=2)
    cover_tbl.style = "Table Grid"
    ch = cover_tbl.rows[0].cells
    ch[0].text = "Aapke test environment (likh dein / ya team ko bata dein)"
    ch[1].text = "Example"
    for cell in ch:
        for par in cell.paragraphs:
            for run in par.runs:
                run.bold = True
            _para_spacing(par, after=Pt(2))
    ex_rows = [
        ("OS + build", "e.g. Windows 11, 64-bit, 24H2"),
        ("Ghost build", "Source run / `dist\\GhostEditor\\` folder date, ya installer version"),
        ("VLC", "64-bit installed? Version (Help → About)"),
        ("Network / keys", "Offline test possible? Gemini / Pexels keys set?"),
    ]
    for left, right in ex_rows:
        row = cover_tbl.add_row().cells
        row[0].text = left
        row[1].text = right
    p_after_tbl = doc.add_paragraph()
    p_after_tbl.paragraph_format.space_after = Pt(6)

    note = doc.add_paragraph(
        "Note: Abhi build beta — crashes / edge cases expected. "
        "Final release se pehle licensing & distribution alag se batayi jayegi. "
        "Jo cheez pe test pass ho, checklist mein tick / ‘OK’; fail pe short repro steps zaroor likho."
    )
    for run in note.runs:
        run.italic = True
        run.font.color.rgb = C_NOTE
        run.font.size = Pt(9)
    _para_spacing(note, after=Pt(10))

    doc.add_page_break()

    h = doc.add_heading("1. Pehle yeh set up", level=1)
    _set_heading_color(h, C_H1)
    h2 = doc.add_heading("Zaroori cheezein (preview)", level=2)
    _set_heading_color(h2, C_H2)
    _add_bullet(doc, "VLC 64-bit install karo (Python jis bitness ka ho, VLC bhi wahi) — bina iske preview fallback ho sakta hai.")
    _add_bullet(doc, "Gemini + optional Stock keys: Edit → Preferences (Ctrl+,) → Credentials, ya .env (README dekho). API key ke bina AI menus ka kaam nahi aayega.")

    h2b = doc.add_heading("Build se chala rahe ho (exe)", level=2)
    _set_heading_color(h2b, C_H2)
    _add_bullet(doc, "Poora `dist\\GhostEditor\\` folder copy karo; sirf .exe nahi. FFmpeg `_internal` ke saath aata hai.")
    _add_bullet(doc, "Agar koi redistributable / DLL error aaye, Windows par VC++ 2015–2022 x64 install karke dobara try karo.")

    doc.add_heading("2. Project & timeline (core editing)", level=1)
    _set_heading_color(doc.paragraphs[-1], C_H1)
    _add_bullet(doc, "Import: File → Import / Ctrl+I — video, audio, images. Drag-drop bhi (library + window).")
    _add_bullet(doc, "Tracks: video, overlay, text, audio — clips drag, trim handles, split (context menu), move, delete.")
    _add_bullet(doc, "Playhead: timeline + preview sync; Space = play/pause; seek scrub.")
    _add_bullet(doc, "Undo / Redo: Edit menu — trim, move, color, transitions, etc.")
    _add_bullet(doc, "Transitions: clip ke end / transition zone — xfade / crossfade presets; Transitions dialog se choose.")
    _add_bullet(doc, "Speed: clip pe right-click → change speed; reverse / temp re-encode.")
    _add_bullet(doc, "PiP, stickers, chroma, effects, color + LUT, keyframes — panels / clip context se.")
    _add_bullet(doc, "Audio mixer: ducking, EQ, denoise, loudness — export time par apply (panel dekho).")
    _add_bullet(doc, "Text / titles, lower thirds, title templates, kinetic text — Text menu / panels.")
    _add_bullet(doc, "Waveform (optional), J/L cut, audio offset, ripple/roll, multi-select — advanced timeline tools.")

    doc.add_heading("3. Export (FFmpeg)", level=1)
    _set_heading_color(doc.paragraphs[-1], C_H1)
    _add_bullet(doc, "File → Export Settings — MP4/WebM, resolution, codec, quality, stream copy jahan allowed.")
    _add_bullet(doc, "Single clip trim export, batch clips, merged timeline export (single file with transitions).")
    _add_bullet(doc, "Preferences: default export folder, optional export without file dialog (Ctrl+,).")
    _add_bullet(doc, "Batch platform export, highlight reel, end screen — alag menu entries; output path hamesha check karo.")

    doc.add_heading("4. AI features (API key ke bina inme se kuch nahi chalega)", level=1)
    _set_heading_color(doc.paragraphs[-1], C_H1)
    _add_bullet(doc, "Subtitles: transcribe (Gemini), review dialog, .srt export, burn-in (ffmpeg subtitles filter).")
    _add_bullet(doc, "Smart Cut: silencedetect + review; optional Smart Cut v2 (Gemini) jahan wired hai.")
    _add_bullet(doc, "B-roll ideas: transcript se cards + Pexels/Pixabay/YouTube search links (keys optional for stock).")
    _add_bullet(doc, "Maya: View → Maya / sidebar — pehle Whisper transcribe, phir Gemini chat (language combo dekho).")
    _add_bullet(doc, "Reframe, auto-edit, music suggest, highlight reel, thumbnail, SEO, chapters, long→shorts, face track/blur, caption styles — AI / File / timeline menus se; har ek ka apna dialog.")
    _add_bullet(doc, "Whisper model: pehli baar download time lag sakta hai; CPU pe slow — patience.")

    doc.add_heading("5. Library & Stock", level=1)
    _set_heading_color(doc.paragraphs[-1], C_H1)
    _add_bullet(doc, "Local library + Stock tab: Pexels / Pixabay (keys set ho to search + download).")
    _add_bullet(doc, "Gaming panel (View): URL download (yt-dlp) — agar use ho to network + legal dekhna.")

    doc.add_heading("6. Help, updates, recovery", level=1)
    _set_heading_color(doc.paragraphs[-1], C_H1)
    _add_bullet(doc, "Help → Interactive tutorial (first-run offer) — 8 steps, skip allowed.")
    _add_bullet(doc, "Help → Check for updates — GitHub repo prefs / env se.")
    _add_bullet(doc, "Crash: dialog + `logs/crash-*.log` (dev) / frozen mein `%LocalAppData%\\GhostEditor\\logs` copy karo feedback ke sath.")
    _add_bullet(doc, "Autosave / recovery: session autosave; recovery dialog jab app dubara khule (Phase 15.4 flow).")

    doc.add_heading("7. Testing checklist", level=1)
    _set_heading_color(doc.paragraphs[-1], C_H1)
    p_tbl_intro = doc.add_paragraph()
    p_tbl_intro.add_run(
        "Neeche wale tables mein har row mein OK / Pass likho, ya bug id + 1 line repro. Priority: pehle "
    )
    r_s = p_tbl_intro.add_run("smoke (pehle page + section 1)")
    r_s.bold = True
    p_tbl_intro.add_run(", phir ")
    r_c = p_tbl_intro.add_run("core export + AI (agar API keys maujood hain)")
    r_c.bold = True
    p_tbl_intro.add_run(".")
    for run in p_tbl_intro.runs:
        run.font.size = Pt(10)
    _para_spacing(p_tbl_intro, after=Pt(4))

    rows_main = [
        (
            "First run",
            "Pehli baar kholna: welcome/tutorial dialog aata hai; Skip + Complete dono alag alag test karo.",
            "",
        ),
        (
            "Project",
            "Naya / sample project: import 2+ clips, save (agar option ho), dobara kholke timeline intact?",
            "",
        ),
        (
            "Core edit",
            "Import → 2 tracks par trim → split → 3–4 undo/redo karo → phir 5–10s section export (single).",
            "",
        ),
        (
            "Preview",
            "VLC: play, pause, seek (scrub + click); audio mute/unmute; agar a/V sync off lage, note karo.",
            "",
        ),
        (
            "Transitions / speed",
            "Kam se kam 1 transition lagao; 1 clip pe speed change (normal + agar reverse option ho to try).",
            "",
        ),
        (
            "Text / graphics",
            "1 title ya lower third add karo; preview + timeline pe position check.",
            "",
        ),
        (
            "Export (short)",
            "10–20s H.264/MP4 default; file size + playback dusre player (VLC) mein verify.",
            "",
        ),
        (
            "Export (merge)",
            "2+ clip + optional transition: merged / timeline export; audio sync + cuts verify.",
            "",
        ),
        (
            "Subtitles (AI)",
            "Gemini key: transcribe 30–60s; SRT review dialog; 1 line edit save; phir .srt export.",
            "",
        ),
        (
            "Burn-in",
            "Optional: same flow par burn-in export (agar UI mein ho); text readable + timing.",
            "",
        ),
        (
            "Smart cut",
            "1 round silencedetect / Smart Cut — preview cuts accept/reject; crash na aaye long clip par.",
            "",
        ),
        (
            "Maya / chat",
            "Whisper 1x + Maya 2–3 prompts (alag language combo try if possible).",
            "",
        ),
        (
            "Stock / B-roll",
            "Keys se Pexels/Pixabay search + 1 asset download; library mein aata hai?",
            "",
        ),
        (
            "Library",
            "Local file drag-drop; duplicate import; delete from list / refresh — koi hang?",
            "",
        ),
        (
            "Prefs & keys",
            "Edit → Preferences: paths + credentials; Save; app restart; bina re-enter key kaam (agar design ho).",
            "",
        ),
        (
            "Updates / help",
            "Help → Check for updates (error gracefully?); Help → About / tutorial link agar ho.",
            "",
        ),
        (
            "Logs",
            "Dev: `logs/`; frozen: `%LocalAppData%\\GhostEditor\\logs` — crash test ke baad file milti hai?",
            "",
        ),
        (
            "Stability",
            "~20–30 min session: thodi der idle + export + wapas edit — memory spike / slow UI note karo.",
            "",
        ),
    ]
    _add_checklist_table(doc, rows_main)

    h7b = doc.add_heading("7b. Edge / stress (time mile to)", level=2)
    _set_heading_color(h7b, C_H2)
    p7b = doc.add_paragraph(
        "Yeh high-value optional tests hain: bug yahan se mila to steps + file type/size zaroor batao."
    )
    for run in p7b.runs:
        run.font.size = Pt(10)
        run.font.color.rgb = C_NOTE
    _para_spacing(p7b, after=Pt(4))

    rows_edge = [
        (
            "Very long file",
            "10+ min 1080p: scrub + export 1 min chunk; background mein koi error toast?",
            "",
        ),
        (
            "Weird asset",
            "Vertical / phone 9:16 clip + weird FPS (30/25 mix) agar mil jaye; timeline gap?",
            "",
        ),
        (
            "No network / key",
            "API key hatao / offline: AI buttons disabled ya clear error, silent crash nahi hona chahiye.",
            "",
        ),
        (
            "Window resize",
            "App maximize → restore → timeline scroll; 125% / 150% display scaling (agar switch kar sako).",
            "",
        ),
        (
            "Rapid stress",
            "Undekhi UI spam: 10 undo fast, 5 export dialogs cancel, library refresh repeat — koi hang?",
            "",
        ),
    ]
    _add_checklist_table(doc, rows_edge, header_fill="3D2A7A")

    doc.add_paragraph()
    foot = doc.add_paragraph(
        "Shukriya! Feedback bhejte waqt: Windows version, Ghost Editor build / date, exact steps, aur agar ho to `ghost.log` / crash log attach."
    )
    for run in foot.runs:
        run.font.size = Pt(10)
        run.font.color.rgb = C_NOTE

    doc.save(OUT)
    print(f"Wrote: {OUT}")


if __name__ == "__main__":
    main()
