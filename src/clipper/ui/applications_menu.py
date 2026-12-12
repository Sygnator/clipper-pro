"""The Linux applications-menu entry (F27), for the Settings check.

The text is translated here, so it lives in ``ui``. The desktop is told about the change
even when writing failed half-way: a half-written change is still a change.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication

from clipper.platform import desktop_entry_linux as desktop
from clipper.platform.integration import IntegrationStatus


class ApplicationsMenu:
    """``clipper-pro.desktop`` in the user's data folder, for the Settings check."""

    def __init__(self, data_home: Path, program: Path, icon: Path | None) -> None:
        self._data_home = data_home
        self._program = program
        self._icon = icon

    def status(self) -> IntegrationStatus:
        return desktop.status(self._data_home, self._program)

    def set_registered(self, wanted: bool) -> None:
        try:
            if wanted:
                desktop.install(self._data_home, self._program, self._icon)
            else:
                desktop.uninstall(self._data_home)
        finally:
            desktop.refresh_menus(self._data_home)

    def check_text(self) -> str:
        return QCoreApplication.translate(
            "ApplicationsMenu",
            "Add Clipper Pro to the applications menu and to “Open with” for video files",
        )

    def stale_text(self) -> str:
        return QCoreApplication.translate(
            "ApplicationsMenu",
            "The applications menu opens another copy of Clipper Pro, or one that was moved. "
            "Tick this to use this copy instead.",
        )

    def failure_title(self) -> str:
        return QCoreApplication.translate("ApplicationsMenu", "Applications menu")

    def failure_text(self, error: OSError) -> str:
        return QCoreApplication.translate(
            "ApplicationsMenu", "Could not change the applications menu:\n{error}"
        ).format(error=error)
