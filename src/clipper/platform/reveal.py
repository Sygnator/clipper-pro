"""How to show a file selected in the system file manager."""

from __future__ import annotations

import sys
from pathlib import Path


def reveal_command(path: Path, platform: str = sys.platform) -> tuple[str, list[str]] | None:
    """The program and arguments that open the file manager with ``path`` selected.

    None where there's no portable way to select a file; the caller opens the folder.
    """
    if platform == "win32":
        # Two arguments, as Qt Creator does: QProcess quotes the path, Explorer joins them.
        return "explorer.exe", ["/select,", str(path)]
    return None
