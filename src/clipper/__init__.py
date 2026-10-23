"""Clipper Pro: lossless video trimming on top of the FFmpeg CLI."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

APP_NAME = "Clipper Pro"

try:
    __version__ = version("clipper-pro")
except PackageNotFoundError:  # running from a source tree without an install
    __version__ = "0+unknown"
