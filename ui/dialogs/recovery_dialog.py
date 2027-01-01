"""Offer to restore a session from ``data/autosave.session`` (Phase 15.4)."""

from __future__ import annotations

from PySide6.QtWidgets import QMessageBox, QWidget


def ask_recover_unsaved_session(parent: QWidget | None) -> str:
    """``\"restore\"`` to load the autosave, ``\"discard\"`` to start fresh and remove the file."""
    r = QMessageBox.question(
        parent,
        "Recover session?",
        "A previous session left a recovery file on disk. "
        "Restore the last autosaved timeline?\n\n"
        "Choose No to start with an empty project.",
        QMessageBox.Yes | QMessageBox.No,
        QMessageBox.Yes,
    )
    if r == QMessageBox.Yes:
        return "restore"
    return "discard"
