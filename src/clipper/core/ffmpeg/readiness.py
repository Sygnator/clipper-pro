"""Whether the located FFmpeg can be used (F13, F14): it runs, and it is 6.0 or newer.

``check`` runs ``ffmpeg -version`` once. The app and ``--self-test`` both call it, so the
self-test refuses the same FFmpeg the app refuses. Core reports which case it is, not
text: the UI words the banner and About.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from clipper.core.ffmpeg.locate import (
    FfmpegTools,
    Located,
    is_supported_version,
    parse_ffmpeg_version,
)
from clipper.core.ffmpeg.process import Completed, run_sync

log = logging.getLogger(__name__)

Run = Callable[[Sequence[str]], Completed]


@dataclass(frozen=True)
class Ready:
    tools: FfmpegTools
    version: tuple[int, int] | None  # None for git builds, given the benefit of the doubt
    label: str | None  # the version as `ffmpeg -version` names it


@dataclass(frozen=True)
class NotFound:
    searched: tuple[str, ...]  # where locate() looked


@dataclass(frozen=True)
class DoesNotRun:
    ffmpeg: Path


@dataclass(frozen=True)
class Unsupported:
    ffmpeg: Path
    version: tuple[int, int]
    label: str | None

    @property
    def version_text(self) -> str:
        """``"5.1"`` for (5, 1)."""
        return f"{self.version[0]}.{self.version[1]}"


type Readiness = Ready | NotFound | DoesNotRun | Unsupported


def usable_tools(readiness: Readiness) -> FfmpegTools | None:
    """The pair to cut with, or None when FFmpeg can't be used."""
    return readiness.tools if isinstance(readiness, Ready) else None


def _run_version(argv: Sequence[str]) -> Completed:
    return run_sync(argv, timeout_s=15)


def check(located: Located, run: Run = _run_version) -> Readiness:
    """Run the located ffmpeg once and decide whether the app may use it."""
    if located.tools is None:
        return NotFound(located.searched)
    ffmpeg = located.tools.ffmpeg
    result = run([str(ffmpeg), "-version"])
    if result.exit_code != 0:
        log.warning("ffmpeg -version failed: %s", result.stderr[-500:])
        return DoesNotRun(ffmpeg)
    output = result.stdout.decode("utf-8", "replace")
    version = parse_ffmpeg_version(output)
    words = output.split(maxsplit=3)  # "ffmpeg version n8.1.3-23-g5c4f5744cd Copyright …"
    label = words[2] if len(words) > 2 else None
    if version is not None and not is_supported_version(version):
        log.warning("unsupported FFmpeg version %s at %s", version, ffmpeg)
        return Unsupported(ffmpeg, version, label)
    log.info("ffmpeg %s at %s", version, ffmpeg)
    return Ready(located.tools, version, label)
