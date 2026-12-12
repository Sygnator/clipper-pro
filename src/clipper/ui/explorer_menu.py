"""Turning the Explorer menu entries on or off (F20), for the CLI flags and the Settings check.

The label is translated here, so it lives in ``ui``. Explorer is told about the change
even when the registry refused part of it: a half-written change is still a change.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication

from clipper.platform import shell_integration_win as shell
from clipper.platform.integration import IntegrationStatus


def set_registered(registry: shell.Registry, wanted: bool, exe: Path) -> None:
    """Register ``exe`` (or remove our entries), then notify the shell. Raises the
    registry's ``OSError``; the caller reports it."""
    try:
        if wanted:
            label = QCoreApplication.translate("Explorer", "Open in Clipper Pro")
            shell.register(registry, exe, label)
        else:
            shell.unregister(registry)
    finally:
        shell.notify_shell()


class ExplorerMenu:
    """The Explorer menu entries (F20), for the Settings check."""

    def __init__(self, registry: shell.Registry, exe: Path) -> None:
        self._registry = registry
        self._exe = exe

    def status(self) -> IntegrationStatus:
        return shell.status(self._registry, self._exe)

    def set_registered(self, wanted: bool) -> None:
        set_registered(self._registry, wanted, self._exe)

    def check_text(self) -> str:
        return QCoreApplication.translate(
            "Explorer", "Add “Open in Clipper Pro” to the Explorer menu for video files"
        )

    def stale_text(self) -> str:
        return QCoreApplication.translate(
            "Explorer",
            "The Explorer menu opens another copy of Clipper Pro. "
            "Tick this to use this copy instead.",
        )

    def failure_title(self) -> str:
        return QCoreApplication.translate("Explorer", "Explorer menu")

    def failure_text(self, error: OSError) -> str:
        return QCoreApplication.translate(
            "Explorer", "Could not change the Explorer menu:\n{error}"
        ).format(error=error)
