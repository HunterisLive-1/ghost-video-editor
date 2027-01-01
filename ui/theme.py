"""Dark "neon-ghost" theme for Ghost Editor.

Applies a Fusion-based QPalette and loads ``ui/resources/style.qss``. Call
``apply_theme(app)`` once at startup from ``main.py``.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from utils.logger import log
from utils.paths import UI_RESOURCES_DIR


class Palette:
    """Named color tokens - mirror the values used in style.qss."""

    BG = "#0E0E12"
    PANEL = "#16161C"
    PANEL_ALT = "#1C1C25"
    BORDER = "#262631"
    TEXT = "#E6E6EC"
    TEXT_MUTED = "#8A8A96"
    ACCENT = "#7C5CFF"
    ACCENT_HOVER = "#9B80FF"
    GHOST = "#5EE6D0"
    DANGER = "#FF5E7A"
    WARNING = "#FFB65E"


def _build_palette() -> QPalette:
    p = QPalette()
    bg = QColor(Palette.BG)
    panel = QColor(Palette.PANEL)
    text = QColor(Palette.TEXT)
    muted = QColor(Palette.TEXT_MUTED)
    accent = QColor(Palette.ACCENT)

    p.setColor(QPalette.Window, bg)
    p.setColor(QPalette.WindowText, text)
    p.setColor(QPalette.Base, panel)
    p.setColor(QPalette.AlternateBase, QColor(Palette.PANEL_ALT))
    p.setColor(QPalette.ToolTipBase, panel)
    p.setColor(QPalette.ToolTipText, text)
    p.setColor(QPalette.Text, text)
    p.setColor(QPalette.Button, panel)
    p.setColor(QPalette.ButtonText, text)
    p.setColor(QPalette.BrightText, QColor(Palette.DANGER))
    p.setColor(QPalette.Highlight, accent)
    p.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    p.setColor(QPalette.PlaceholderText, muted)
    p.setColor(QPalette.Disabled, QPalette.Text, muted)
    p.setColor(QPalette.Disabled, QPalette.ButtonText, muted)
    p.setColor(QPalette.Disabled, QPalette.WindowText, muted)
    return p


def _load_stylesheet() -> str:
    qss_path = UI_RESOURCES_DIR / "style.qss"
    if not qss_path.exists():
        log.warning("Stylesheet missing at {}", qss_path)
        return ""
    try:
        return qss_path.read_text(encoding="utf-8")
    except OSError as exc:
        log.error("Could not read stylesheet: {}", exc)
        return ""


def apply_theme(app: QApplication) -> None:
    """Apply the dark Fusion palette and QSS to the given application."""
    app.setStyle("Fusion")
    app.setPalette(_build_palette())
    qss = _load_stylesheet()
    if qss:
        app.setStyleSheet(qss)
        log.debug("Applied Ghost Editor stylesheet ({} chars)", len(qss))
