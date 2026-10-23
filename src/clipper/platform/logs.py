"""File logging. The windowed app has no console, so this is where failures go."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

LOG_NAME = "clipper.log"

log = logging.getLogger("clipper")

ShowError = Callable[[str, str], None]  # (message, details) -> shows a modal dialog


def setup_logging(log_dir: Path) -> Path | None:
    """Log to ``log_dir/clipper.log`` (1 MB, 3 backups). Returns the file, or None if
    the folder can't be created, in which case logging stays off rather than failing."""
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / LOG_NAME, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return log_dir / LOG_NAME


class ErrorReporter:
    """A ``sys.excepthook``: logs every unhandled exception and shows one dialog at a time.

    Exceptions raised while the dialog is open (its nested event loop keeps slots
    running) are logged and counted, never stacked into more dialogs.
    """

    def __init__(self, show: ShowError) -> None:
        self._show = show
        self._showing = False
        self.suppressed = 0

    def __call__(
        self, kind: type[BaseException], value: BaseException, tb: TracebackType | None
    ) -> None:
        details = "".join(traceback.format_exception(kind, value, tb))
        log.error("unhandled exception\n%s", details)
        if self._showing:
            self.suppressed += 1
            return
        self._showing = True
        try:
            self._show(str(value) or kind.__name__, details)
        finally:
            self._showing = False
