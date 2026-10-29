"""Turning the Explorer menu entries on or off (F20), for the CLI flags and Settings.

The label is translated here, so it lives in ``ui``. Explorer is told about the change
even when the registry refused part of it: a half-written change is still a change.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication

from clipper.platform import shell_integration_win as shell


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
