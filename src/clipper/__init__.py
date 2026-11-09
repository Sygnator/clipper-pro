"""Clipper Pro: lossless video trimming on top of the FFmpeg CLI."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

APP_NAME = "Clipper Pro"
APP_ID = "clipper-pro"  # Linux: the .desktop file is APP_ID.desktop, the icon APP_ID.png

try:
    __version__ = version("clipper-pro")
except PackageNotFoundError:
    try:  # the built app: scripts/build_windows.py puts the version next to the package
        __version__ = (Path(__file__).parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:  # a source tree without an install
        __version__ = "0+unknown"
