"""User preferences: export folder, editor, API credentials, updates (Phase 8.7)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from utils import prefs as app_prefs
from utils import credentials as app_credentials


class PreferencesDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self.resize(580, 460)

        self._export_dir = QLineEdit(app_prefs.default_export_directory())
        self._export_dir.setPlaceholderText("Folder used as default for export dialogs")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_export_dir)
        row_dir = QHBoxLayout()
        row_dir.addWidget(self._export_dir, stretch=1)
        row_dir.addWidget(browse)

        self._skip_export_dialog = QCheckBox(
            "Export without file dialog when the folder above exists"
        )
        self._skip_export_dialog.setChecked(app_prefs.export_skip_file_dialog())
        self._skip_export_dialog.setToolTip(
            "Writes files directly into the default export folder with the suggested name "
            "(adds _2, _3, … if the file already exists)."
        )

        export_box = QGroupBox("Export")
        export_form = QFormLayout(export_box)
        export_form.addRow("Default folder:", row_dir)
        export_form.addRow(self._skip_export_dialog)

        self._save_geometry = QCheckBox("Remember window size and position")
        self._save_geometry.setChecked(app_prefs.save_window_geometry_enabled())

        editor_box = QGroupBox("Editor")
        editor_form = QFormLayout(editor_box)
        editor_form.addRow(self._save_geometry)

        self._key_gemini = QLineEdit()
        self._key_gemini.setPlaceholderText("Leave empty to use .env (GEMINI_API_KEY)")
        self._key_gemini.setText(app_prefs.get_stored_api_key("gemini"))
        self._key_pexels = QLineEdit()
        self._key_pexels.setPlaceholderText("Leave empty to use .env (PEXELS_API_KEY)")
        self._key_pexels.setText(app_prefs.get_stored_api_key("pexels"))
        self._key_pixabay = QLineEdit()
        self._key_pixabay.setPlaceholderText("Leave empty to use .env (PIXABAY_API_KEY)")
        self._key_pixabay.setText(app_prefs.get_stored_api_key("pixabay"))
        for _e in (self._key_gemini, self._key_pexels, self._key_pixabay):
            _e.setEchoMode(QLineEdit.EchoMode.Password)
        self._show_keys = QCheckBox("Show API keys while typing")
        self._show_keys.toggled.connect(self._on_show_keys_toggled)

        creds_note = QTextEdit()
        creds_note.setReadOnly(True)
        creds_note.setMaximumHeight(100)
        creds_note.setPlainText(
            "Values you save here are stored on this computer (app settings) and override "
            "the .env file for that key when not empty. Leave a field empty to use the "
            "value from a .env file next to the app (see .env.example). No restart is "
            "needed after you click OK."
        )

        clear_keys = QPushButton("Remove saved API keys (use .env only)")
        clear_keys.setToolTip("Clears stored keys. After OK, the app reloads .env for those variables.")
        clear_keys.clicked.connect(self._clear_saved_api_keys)

        creds_box = QGroupBox("API keys")
        creds_form = QFormLayout(creds_box)
        creds_form.addRow("Gemini (AI features):", self._key_gemini)
        creds_form.addRow("Pexels (stock video):", self._key_pexels)
        creds_form.addRow("Pixabay (images / audio):", self._key_pixabay)
        creds_form.addRow(self._show_keys)
        creds_form.addRow(clear_keys)

        creds_page = QWidget()
        creds_v = QVBoxLayout(creds_page)
        creds_v.setContentsMargins(0, 0, 0, 0)
        creds_v.addWidget(creds_note)
        creds_v.addWidget(creds_box)
        creds_v.addStretch(1)

        self._updates_startup = QCheckBox("Check for updates when the app starts")
        self._updates_startup.setChecked(app_prefs.updates_check_on_startup())
        self._gh_repo = QLineEdit(app_prefs.updates_github_repo())
        self._gh_repo.setPlaceholderText("owner/repo — overrides GH_EDITOR_RELEASES_REPO in .env")

        updates_box = QGroupBox("Updates")
        updates_form = QFormLayout(updates_box)
        updates_form.addRow(self._updates_startup)
        updates_form.addRow("GitHub releases repo:", self._gh_repo)
        hint = QLabel(
            "Leave empty to use the <tt>GH_EDITOR_RELEASES_REPO</tt> environment variable."
        )
        hint.setTextFormat(Qt.RichText)
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#8A8A96;")
        updates_form.addRow(hint)

        tabs = QTabWidget()
        tabs.addTab(self._wrap_tab(export_box), "Export")
        tabs.addTab(self._wrap_tab(editor_box), "Editor")
        tabs.addTab(self._wrap_tab(creds_page), "Credentials")
        tabs.addTab(self._wrap_tab(updates_box), "Updates")

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._restore_defaults)

        root = QVBoxLayout(self)
        root.addWidget(tabs)
        root.addWidget(buttons)

    @staticmethod
    def _wrap_tab(inner: QWidget) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.addWidget(inner)
        lay.addStretch(1)
        return w

    def _on_show_keys_toggled(self, on: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password
        for e in (self._key_gemini, self._key_pexels, self._key_pixabay):
            e.setEchoMode(mode)

    def _clear_saved_api_keys(self) -> None:
        self._key_gemini.clear()
        self._key_pexels.clear()
        self._key_pixabay.clear()
        QMessageBox.information(
            self,
            "API keys",
            "Fields cleared. Click OK to apply and use values from the .env file (if any).",
        )

    def _browse_export_dir(self) -> None:
        start = self._export_dir.text().strip() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Default export folder", start)
        if chosen:
            self._export_dir.setText(chosen)

    def _on_accept(self) -> None:
        skip = self._skip_export_dialog.isChecked()
        folder = self._export_dir.text().strip()
        if skip and not folder:
            QMessageBox.warning(
                self,
                "Preferences",
                "Set a default export folder before enabling “export without file dialog”.",
            )
            return
        if skip and folder and not Path(folder).is_dir():
            QMessageBox.warning(
                self,
                "Preferences",
                "The default export folder does not exist or is not a directory.",
            )
            return

        app_prefs.set_default_export_directory(folder)
        app_prefs.set_export_skip_file_dialog(skip)
        app_prefs.set_save_window_geometry_enabled(self._save_geometry.isChecked())
        app_prefs.set_updates_check_on_startup(self._updates_startup.isChecked())
        app_prefs.set_updates_github_repo(self._gh_repo.text())

        app_prefs.set_stored_api_key("gemini", self._key_gemini.text())
        app_prefs.set_stored_api_key("pexels", self._key_pexels.text())
        app_prefs.set_stored_api_key("pixabay", self._key_pixabay.text())
        app_credentials.apply_stored_api_keys_to_environ()
        from ai.gemini_client import reset_client_cache

        reset_client_cache()

        self.accept()

    def _restore_defaults(self) -> None:
        self._export_dir.clear()
        self._skip_export_dialog.setChecked(False)
        self._save_geometry.setChecked(True)
        self._updates_startup.setChecked(True)
        self._gh_repo.clear()
