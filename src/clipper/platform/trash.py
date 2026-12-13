"""Moving a file to the Recycle Bin (Windows) or the freedesktop trash; never deleting it."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QFile

log = logging.getLogger(__name__)


def move_to_trash(path: Path) -> bool:
    """True when ``path`` is now in the trash. False leaves it where it was."""
    moved = bool(QFile.moveToTrash(str(path)))
    if not moved:
        log.warning("could not move %s to the trash", path)
    return moved
