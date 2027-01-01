"""Apply user-saved API keys (``QSettings``) on top of ``.env`` (Phase: credentials in Preferences)."""

from __future__ import annotations

import os

from dotenv import load_dotenv

from utils.paths import APP_ROOT
from utils import prefs as app_prefs


def apply_stored_api_keys_to_environ() -> None:
    """Load ``.env`` into the process, then override with any non-empty keys saved in app settings.

    Call after ``QCoreApplication`` / ``QApplication`` is constructed so the settings path
    is stable (e.g. Windows registry under ``Organization`` / ``Application``).
    """
    load_dotenv(APP_ROOT / ".env", override=True)
    g = app_prefs.get_stored_api_key("gemini")
    if g:
        os.environ["GEMINI_API_KEY"] = g
    p = app_prefs.get_stored_api_key("pexels")
    if p:
        os.environ["PEXELS_API_KEY"] = p
    x = app_prefs.get_stored_api_key("pixabay")
    if x:
        os.environ["PIXABAY_API_KEY"] = x
