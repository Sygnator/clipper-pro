"""Finding ffmpeg and ffprobe (F14, A10). Pure: the caller supplies env and PATH.

Order: ``CLIPPER_FFMPEG_DIR`` → the bundled ``<app>/ffmpeg`` folder → ``vendor/ffmpeg``
(dev checkout) → ``PATH``. The current directory is never searched, so a planted
``ffmpeg.exe`` next to a video can't be run.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

ENV_VAR = "CLIPPER_FFMPEG_DIR"
MIN_MAJOR_VERSION = 6


@dataclass(frozen=True)
class FfmpegTools:
    ffmpeg: Path
    ffprobe: Path


@dataclass(frozen=True)
class Located:
    tools: FfmpegTools | None
    searched: tuple[str, ...]  # shown to the user when nothing was found


def executable_name(tool: str, platform: str = sys.platform) -> str:
    return f"{tool}.exe" if platform == "win32" else tool


def candidate_dirs(app_dir: Path, env: Mapping[str, str]) -> list[Path]:
    dirs: list[Path] = []
    if custom := env.get(ENV_VAR):
        dirs += [Path(custom), Path(custom) / "bin"]
    return [
        *dirs,
        app_dir / "ffmpeg",
        app_dir / "ffmpeg" / "bin",
        app_dir / "vendor" / "ffmpeg" / "bin",
    ]


def _pair_in(directory: Path, platform: str) -> FfmpegTools | None:
    ffmpeg = directory / executable_name("ffmpeg", platform)
    ffprobe = directory / executable_name("ffprobe", platform)
    if ffmpeg.is_file() and ffprobe.is_file():
        return FfmpegTools(ffmpeg, ffprobe)
    return None


def _pair_on_path(path_env: str | None, platform: str) -> FfmpegTools | None:
    for entry in (path_env or "").split(os.pathsep):
        # An empty or "." entry would mean the current directory: skip it.
        if not entry.strip() or entry.strip() == "." or not Path(entry).is_absolute():
            continue
        if (pair := _pair_in(Path(entry), platform)) is not None and (
            platform == "win32" or os.access(pair.ffmpeg, os.X_OK)
        ):
            return pair
    return None


def locate(dirs: Sequence[Path], path_env: str | None, platform: str = sys.platform) -> Located:
    """Return the first folder holding both binaries, else the first PATH entry that does."""
    searched: list[str] = []
    for directory in dirs:
        searched.append(str(directory))
        if (tools := _pair_in(directory, platform)) is not None:
            return Located(tools, tuple(searched))
    searched.append("PATH")
    return Located(_pair_on_path(path_env, platform), tuple(searched))


_VERSION = re.compile(r"ffmpeg version n?(\d+)\.(\d+)")


def parse_ffmpeg_version(text: str) -> tuple[int, int] | None:
    """``(major, minor)`` from ``ffmpeg -version``; None for git builds (``N-12345-g…``)."""
    match = _VERSION.search(text)
    return (int(match.group(1)), int(match.group(2))) if match else None


def is_supported_version(version: tuple[int, int] | None) -> bool:
    """Unknown versions (git builds) are given the benefit of the doubt."""
    return version is None or version[0] >= MIN_MAJOR_VERSION
