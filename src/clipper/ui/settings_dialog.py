"""The settings dialog: language, theme, default cut mode, thumbnails, Explorer menu.

It only edits ``AppSettings`` (and, on Windows, the Explorer registration). Applying a
change to the running app is ``clipper.ui.apply_settings``'s job; ``changes()`` says what
to apply.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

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
from clipper.platform import shell_integration_win as shell
from clipper.platform.settings import AppSettings
from clipper.ui.explorer_menu import set_registered

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SettingsChanges:
    """What an accepted dialog changed that the running app has to act on."""

    theme_changed: bool
    mode_changed: bool
    restart_required: bool


class SettingsDialog(QDialog):
    def __init__(
        self,
        settings: AppSettings,
        *,
        registry: shell.Registry | None,
        exe: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.registry = registry
        self.exe = exe
        self.restart_required = False
        self.theme_changed = False
        self.mode_changed = False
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

        form = QFormLayout()
        form.addRow(self.tr("Language:"), self.language_combo)
        form.addRow(self.tr("Theme:"), self.theme_combo)
        form.addRow(self.tr("Default cut mode:"), self.mode_combo)
        form.addRow(self.thumbnails_check)

        self.explorer_check: QCheckBox | None = None
        self._was_registered = False
        if registry is not None:
            current = shell.status(registry, exe)
            self._was_registered = current is shell.IntegrationStatus.REGISTERED
            self.explorer_check = QCheckBox(
                self.tr("Add “Open in Clipper Pro” to the Explorer menu for video files")
            )
            self.explorer_check.setObjectName("explorerIntegrationCheck")
            self.explorer_check.setChecked(self._was_registered)
            form.addRow(self.explorer_check)
            if current is shell.IntegrationStatus.STALE:  # moved, or another copy registered
                stale = QLabel(
                    self.tr(
                        "The Explorer menu opens another copy of Clipper Pro. "
                        "Tick this to use this copy instead."
                    )
                )
                stale.setObjectName("explorerStaleNote")
                stale.setWordWrap(True)
                form.addRow(stale)

        note = QLabel(self.tr("Language and thumbnails change after a restart."))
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
        self.restart_required = language != s.language or thumbnails != s.thumbnails
        self.theme_changed = theme != s.theme
        self.mode_changed = mode is not s.default_mode
        s.language, s.theme, s.default_mode, s.thumbnails = language, theme, mode, thumbnails
        try:
            s.sync()
        except OSError as exc:
            log.warning("could not save the settings: %s", exc)
            self.restart_required = False  # a restart would bring back the old values
            QMessageBox.warning(
                self,
                self.tr("Settings"),
                self.tr("The settings could not be saved to {path}.").format(path=s.path),
            )
        self._apply_explorer_integration()
        super().accept()

    def changes(self) -> SettingsChanges:
        return SettingsChanges(self.theme_changed, self.mode_changed, self.restart_required)

    def _apply_explorer_integration(self) -> None:
        if self.registry is None or self.explorer_check is None:
            return
        wanted = self.explorer_check.isChecked()
        if wanted == self._was_registered:
            return
        try:
            set_registered(self.registry, wanted, self.exe)
        except OSError as exc:
            log.warning("could not change the Explorer integration: %s", exc)
            QMessageBox.warning(
                self,
                self.tr("Explorer menu"),
                self.tr("Could not change the Explorer menu:\n{error}").format(error=exc),
            )
