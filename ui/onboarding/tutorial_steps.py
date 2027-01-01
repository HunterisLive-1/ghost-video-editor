"""Step copy for the interactive tutorial (Phase 15.1)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TutorialStep:
    title: str
    body: str


def default_tutorial_steps() -> list[TutorialStep]:
    return [
        TutorialStep(
            "Welcome to Ghost Editor",
            "AI edits. You create.\n\n"
            "This short tour points out where the essentials live. "
            "You can leave anytime with Skip or Esc.",
        ),
        TutorialStep(
            "Import your first video",
            "Use the **Local** tab, choose a folder, and double-click a file — "
            "or drop media from Explorer onto the timeline.",
        ),
        TutorialStep(
            "Build the timeline",
            "Clips live on the tracks below. Drag from the library to a lane, "
            "or drop files from outside the app.",
        ),
        TutorialStep(
            "Trim with precision",
            "Select a clip and drag the **left or right** edges to trim, "
            "or use the arrow keys for frame-accurate nudges.",
        ),
        TutorialStep(
            "AI in the right sidebar",
            "Open **AI** actions here: subtitles, auto-cut, B-roll ideas, and more. "
            "You will need a Gemini API key in `.env` for cloud features.",
        ),
        TutorialStep(
            "Export your edit",
            "Use **File** → **Export with Settings…** or **Export Timeline (Single File)…** "
            "when you are ready to render.",
        ),
        TutorialStep(
            "Gaming Mode",
            "Open **View** → **Gaming panel** (or **Ctrl+G**) to download clips with yt-dlp. "
            "The panel is shown and highlighted for you on this step.",
        ),
        TutorialStep(
            "You are set",
            "Explore the **Asset** and **Stock** tabs, play with color and keyframes, "
            "and build something great.\n\n"
            "Re-run this tour anytime from **Help** → **Interactive tutorial…**.",
        ),
    ]
