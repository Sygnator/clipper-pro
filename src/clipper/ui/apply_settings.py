"""Applying what the Settings dialog changed to the running app (F22, F23).

Theme and default cut mode change live; language, thumbnails and the waveform need a restart,
which the user is asked about.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from clipper import APP_NAME
from clipper.core.session import Session
from clipper.platform.settings import AppSettings
from clipper.ui.settings_dialog import SettingsChanges
from clipper.ui.theme import ThemeMode, apply_theme


def apply_changes(
    changes: SettingsChanges,
    settings: AppSettings,
    *,
    app: QApplication,
    session: Session,
    ask_restart: Callable[[], bool],
) -> bool:
    """Apply what can change live. Return True when the user wants to restart now."""
    if changes.theme_changed:
        apply_theme(app, ThemeMode(settings.theme))
    # The default is for the next start; a clip that is already open keeps its mode.
    if changes.mode_changed and session.source is None:
        session.set_mode(settings.default_mode)
    return changes.restart_required and ask_restart()


def confirm_restart(parent: QWidget) -> bool:
    answer = QMessageBox.question(
        parent,
        APP_NAME,
        QCoreApplication.translate("Settings", "Restart Clipper Pro now to apply the changes?"),
    )
    return answer == QMessageBox.StandardButton.Yes
