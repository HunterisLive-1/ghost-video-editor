"""Chroma key settings with FFmpeg single-frame preview (Phase 6.3)."""

from __future__ import annotations

import os
import platform
import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from engine.ffmpeg_runner import get_ffmpeg_path
from engine.filter_builder import build_chromakey_from_settings
from engine.project import ChromaKeySettings, Clip
from utils.logger import log


def _ms_to_ffmpeg_time(ms: int) -> str:
    ms = max(0, int(ms))
    total_s, frac_ms = divmod(ms, 1000)
    m, s = divmod(total_s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{frac_ms:03d}"


def _no_window_flags() -> int:
    if platform.system() == "Windows":
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def _preview_vf(settings: ChromaKeySettings) -> str:
    parts = ["scale=480:-2"]
    ck = build_chromakey_from_settings(settings)
    if ck:
        parts.append(ck)
    return ",".join(parts)


def render_chroma_preview_frame(
    clip: Clip, settings: ChromaKeySettings, out_png: Path
) -> bool:
    if not clip.source_path.is_file():
        return False
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg.exists():
        return False
    vf = _preview_vf(settings)
    cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        _ms_to_ffmpeg_time(clip.source_in_ms),
        "-i",
        str(clip.source_path),
        "-an",
        "-frames:v",
        "1",
        "-vf",
        vf,
        str(out_png),
    ]
    try:
        r = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=_no_window_flags(),
        )
        if r.returncode != 0 or not out_png.is_file():
            log.debug("Chroma preview ffmpeg: {}", (r.stderr or "").strip()[-200:])
            return False
        return out_png.stat().st_size > 0
    except OSError:
        return False


class ChromaKeyDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        clip: Clip,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Chroma key")
        self.resize(520, 520)
        self._clip = clip
        self._settings = ChromaKeySettings(
            enabled=clip.chroma_key_settings.enabled,
            key_hex=clip.chroma_key_settings.key_hex,
            similarity=clip.chroma_key_settings.similarity,
            blend=clip.chroma_key_settings.blend,
        )

        title = QLabel(f"Chroma key — {clip.name}")
        title.setStyleSheet("font-weight: bold;")

        self._enabled = QCheckBox("Enable chroma key on export")
        self._enabled.setChecked(self._settings.enabled)
        self._enabled.toggled.connect(self._on_toggle)

        key_row = QHBoxLayout()
        self._hex = QLineEdit(self._settings.key_hex)
        self._hex.setPlaceholderText("rrggbb e.g. 00ff00")
        self._hex.setMaxLength(6)
        pick = QPushButton("Pick color…")
        pick.clicked.connect(self._pick_color)
        key_row.addWidget(self._hex, stretch=1)
        key_row.addWidget(pick)

        self._sim = QSlider(Qt.Horizontal)
        self._sim.setRange(1, 1000)
        self._sim.setValue(int(self._settings.similarity * 1000))
        self._sim_l = QLabel()
        self._blend = QSlider(Qt.Horizontal)
        self._blend.setRange(0, 1000)
        self._blend.setValue(int(self._settings.blend * 1000))
        self._blend_l = QLabel()
        self._sim.valueChanged.connect(self._sync_labels)
        self._blend.valueChanged.connect(self._sync_labels)

        form = QFormLayout()
        form.addRow(self._enabled)
        form.addRow("Key (hex)", key_row)
        form.addRow("Similarity", self._sim)
        form.addRow("", self._sim_l)
        form.addRow("Blend", self._blend)
        form.addRow("", self._blend_l)

        prev_box = QGroupBox("Preview (first frame of trim)")
        prev_lay = QVBoxLayout(prev_box)
        self._preview = QLabel("Click “Refresh preview” or adjust sliders.")
        self._preview.setMinimumHeight(220)
        self._preview.setAlignment(Qt.AlignCenter)
        self._preview.setStyleSheet("background:#12121A;border:1px solid #262631;border-radius:6px;")
        self._preview.setScaledContents(False)
        prev_btn = QPushButton("Refresh preview")
        prev_btn.clicked.connect(self._run_preview)
        prev_lay.addWidget(self._preview)
        prev_lay.addWidget(prev_btn)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults
        )
        buttons.accepted.connect(self._accept_ok)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._defaults)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addLayout(form)
        layout.addWidget(prev_box)
        layout.addWidget(buttons)

        self._sync_labels()
        self._on_toggle(self._enabled.isChecked())

    def _read_settings(self) -> ChromaKeySettings:
        hx = "".join(c for c in self._hex.text().lower() if c in "0123456789abcdef")
        if len(hx) < 6:
            hx = (hx + "000000")[:6]
        return ChromaKeySettings(
            enabled=self._enabled.isChecked(),
            key_hex=hx[:6],
            similarity=self._sim.value() / 1000.0,
            blend=self._blend.value() / 1000.0,
        )

    def _sync_labels(self) -> None:
        self._sim_l.setText(f"{self._sim.value() / 1000.0:.3f}")
        self._blend_l.setText(f"{self._blend.value() / 1000.0:.3f}")

    def _on_toggle(self, on: bool) -> None:
        for w in (self._hex, self._sim, self._blend):
            w.setEnabled(on)

    def _pick_color(self) -> None:
        from PySide6.QtWidgets import QColorDialog

        cur = self._hex.text().strip()
        if len(cur) >= 6:
            c = QColor(f"#{cur[:6]}")
        else:
            c = QColor("#00ff00")
        d = QColorDialog.getColor(c, self, "Key color")
        if d.isValid():
            self._hex.setText(d.name()[1:].lower())

    def _run_preview(self) -> None:
        self._settings = self._read_settings()
        if not self._settings.enabled:
            self._preview.setText("Enable chroma key to preview.")
            return
        fd, tmp_path = tempfile.mkstemp(suffix=".png")
        os.close(fd)
        path = Path(tmp_path)
        try:
            ok = render_chroma_preview_frame(self._clip, self._settings, path)
            if not ok:
                self._preview.setText("Preview failed (ffmpeg or missing media).")
                return
            pix = QPixmap(str(path))
            if pix.isNull():
                self._preview.setText("Could not load preview image.")
                return
            w = max(200, self._preview.width() - 8)
            self._preview.setPixmap(
                pix.scaledToWidth(w, Qt.SmoothTransformation)
            )
        finally:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def _defaults(self) -> None:
        self._enabled.setChecked(False)
        self._hex.setText("00ff00")
        self._sim.setValue(120)
        self._blend.setValue(60)
        self._sync_labels()

    def _accept_ok(self) -> None:
        s = self._read_settings()
        if s.enabled:
            hx = "".join(c for c in s.key_hex.lower() if c in "0123456789abcdef")
            if len(hx) != 6:
                QMessageBox.warning(self, "Chroma key", "Key color must be six hex digits (e.g. 00ff00).")
                return
        self.accept()

    def settings(self) -> ChromaKeySettings:
        return self._read_settings()
