"""Builds the QApplication and the main window.

Phase 0 shell: an empty window. Later phases wire the session, player, runner and
platform services here, so this stays the only module that knows all of them.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

from PySide6.QtWidgets import QApplication, QMainWindow

from clipper import APP_NAME, __version__


def main(argv: Sequence[str] | None = None) -> int:
    app = QApplication(list(sys.argv if argv is None else argv))
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName("ClipperPro")
    app.setApplicationVersion(__version__)

    window = QMainWindow()
    window.resize(960, 640)
    window.show()
    return app.exec()
