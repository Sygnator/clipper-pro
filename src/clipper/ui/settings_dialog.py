"""The settings dialog: language, theme, default cut mode, thumbnails, the waveform, the source
to the Recycle Bin, update check and the file-manager menu.

It only edits ``AppSettings`` (and the file-manager menu entry: Explorer on Windows, the
applications menu on Linux). Applying a change to the running app is
``clipper.ui.apply_settings``'s job; after ``accept()``, ``changes`` says what to apply.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from typing import Protocol

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from clipper.core.session import CutMode
from clipper.platform.integration import IntegrationStatus
from clipper.platform.settings import AppSettings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SettingsChanges:
    """What an accepted dialog changed that the running app has to act on."""

    theme_changed: bool
    mode_changed: bool
    restart_required: bool
    trash_source_changed: bool = False


class FileManagerMenu(Protocol):
    """A per-user menu entry for video files that Settings can turn on and off: the Explorer
    menu on Windows, the applications menu on Linux. Each adapter translates its own text."""

    def status(self) -> IntegrationStatus: ...

    def set_registered(self, wanted: bool) -> None:
        """Add or remove the entry, then tell the desktop. Raises ``OSError``."""
        ...

    def check_text(self) -> str: ...

    def stale_text(self) -> str: ...

    def failure_title(self) -> str: ...

    def failure_text(self, error: OSError) -> str: ...


class SettingsDialog(QDialog):
    def __init__(
        self,
        settings: AppSettings,
        *,
        menu: FileManagerMenu | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.menu = menu
        self.changes = SettingsChanges(
            theme_changed=False, mode_changed=False, restart_required=False
        )
        self.setWindowTitle(self.tr("Settings"))

        self.language_combo = self._combo(
            "languageCombo",
            [(self.tr("System default"), "system"), ("Polski", "pl"), ("English", "en")],
            settings.language,
        )
        self.theme_combo = self._combo(
            "themeCombo",
            [
                (self.tr("System default"), "system"),
                (self.tr("Light"), "light"),
                (self.tr("Dark"), "dark"),
            ],
            settings.theme,
        )
        self.mode_combo = self._combo(
            "modeCombo",
            [
                (self.tr("Fast (lossless copy)"), CutMode.FAST_COPY),
                (self.tr("Accurate (re-encode)"), CutMode.ACCURATE),
            ],
            settings.default_mode,
        )
        self.thumbnails_check = QCheckBox(self.tr("Show thumbnails on the timeline"))
        self.thumbnails_check.setObjectName("thumbnailsCheck")
        self.thumbnails_check.setToolTip(self.tr("They can take a long time to load on 4K videos."))
        self.thumbnails_check.setChecked(settings.thumbnails)
        self.waveform_check = QCheckBox(self.tr("Show the audio waveform on the timeline"))
        self.waveform_check.setObjectName("waveformCheck")
        self.waveform_check.setToolTip(
            self.tr(
                "The first time a video is opened, its soundtrack is read once; "
                "after that the waveform comes from the cache."
            )
        )
        self.waveform_check.setChecked(settings.waveform)
        windows = sys.platform == "win32"
        self.trash_source_check = QCheckBox(
            self.tr("Move the source to the Recycle Bin after cutting")
            if windows
            else self.tr("Move the source to the trash after cutting")
        )
        self.trash_source_check.setObjectName("trashSourceCheck")
        self.trash_source_check.setToolTip(
            self.tr(
                "Sets the box next to the Cut button when Clipper Pro starts. "
                "The source goes there only after the clip has been saved."
            )
        )
        self.trash_source_check.setChecked(settings.trash_source)
        self.update_check = QCheckBox(self.tr("Tell me when a new version is available"))
        self.update_check.setObjectName("updateCheck")
        self.update_check.setToolTip(
            self.tr(
                "Once a day, Clipper Pro asks GitHub for the number of the latest version. "
                "Nothing else is sent."
            )
        )
        self.update_check.setChecked(settings.update_check)

        form = QFormLayout()
        form.addRow(self.tr("Language:"), self.language_combo)
        form.addRow(self.tr("Theme:"), self.theme_combo)
        form.addRow(self.tr("Default cut mode:"), self.mode_combo)
        form.addRow(self.thumbnails_check)
        form.addRow(self.waveform_check)
        form.addRow(self.trash_source_check)
        form.addRow(self.update_check)

        self.menu_check: QCheckBox | None = None
        self._was_registered = False
        if menu is not None:
            current = menu.status()
            self._was_registered = current is IntegrationStatus.REGISTERED
            self.menu_check = QCheckBox(menu.check_text())
            self.menu_check.setObjectName("menuIntegrationCheck")
            self.menu_check.setChecked(self._was_registered)
            form.addRow(self.menu_check)
            if current is IntegrationStatus.STALE:  # moved, or another copy registered
                stale = QLabel(menu.stale_text())
                stale.setObjectName("menuStaleNote")
                stale.setWordWrap(True)
                form.addRow(stale)

        note = QLabel(self.tr("Language, thumbnails and the waveform change after a restart."))
        note.setObjectName("restartNote")
        note.setWordWrap(True)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def _combo(self, name: str, items: list[tuple[str, object]], current: object) -> QComboBox:
        combo = QComboBox()
        combo.setObjectName(name)
        for text, data in items:
            combo.addItem(text, data)
        combo.setCurrentIndex(max(combo.findData(current), 0))
        return combo

    def accept(self) -> None:
        s = self.settings
        language, theme = self.language_combo.currentData(), self.theme_combo.currentData()
        mode, thumbnails = self.mode_combo.currentData(), self.thumbnails_check.isChecked()
        waveform = self.waveform_check.isChecked()
        restart = language != s.language or thumbnails != s.thumbnails or waveform != s.waveform
        theme_changed, mode_changed = theme != s.theme, mode is not s.default_mode
        s.language, s.theme, s.default_mode, s.thumbnails = language, theme, mode, thumbnails
        s.waveform = waveform
        trash_source = self.trash_source_check.isChecked()
        trash_changed = trash_source != s.trash_source
        s.trash_source = trash_source
        s.update_check = self.update_check.isChecked()
        try:
            s.sync()
        except OSError as exc:
            log.warning("could not save the settings: %s", exc)
            restart = False  # a restart would bring back the old values
            QMessageBox.warning(
                self,
                self.tr("Settings"),
                self.tr("The settings could not be saved to {path}.").format(path=s.path),
            )
        self.changes = SettingsChanges(
            theme_changed, mode_changed, restart, trash_source_changed=trash_changed
        )
        self._apply_menu_integration()
        super().accept()

    def _apply_menu_integration(self) -> None:
        if self.menu is None or self.menu_check is None:
            return
        wanted = self.menu_check.isChecked()
        if wanted == self._was_registered:
            return
        try:
            self.menu.set_registered(wanted)
        except OSError as exc:
            log.warning("could not change the file-manager menu: %s", exc)
            QMessageBox.warning(self, self.menu.failure_title(), self.menu.failure_text(exc))
