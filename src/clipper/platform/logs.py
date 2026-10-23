"""File logging. The windowed app has no console, so this is where failures go."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_NAME = "clipper.log"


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
