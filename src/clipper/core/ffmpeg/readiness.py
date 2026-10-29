"""Whether the located FFmpeg can be used (F13, F14): it runs, and it is 6.0 or newer.

``check`` runs ``ffmpeg -version`` once. The app and ``--self-test`` both call it, so the
self-test refuses the same FFmpeg the app refuses. Core reports a state, not text: the
UI words the banner.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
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


class FfmpegState(Enum):
    READY = "ready"
    NOT_FOUND = "not_found"
    DOES_NOT_RUN = "does_not_run"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class Readiness:
    state: FfmpegState
    searched: tuple[str, ...]  # where locate() looked, for the "not found" banner
    ffmpeg: Path | None = None  # the located binary; None only when NOT_FOUND
    tools: FfmpegTools | None = None  # set only when READY
    version: tuple[int, int] | None = None  # None for unnumbered builds and when it didn't run
    label: str | None = None  # the version as `ffmpeg -version` names it

    @property
    def version_text(self) -> str | None:
        """``"5.1"`` for (5, 1)."""
        return None if self.version is None else f"{self.version[0]}.{self.version[1]}"

    @property
    def about_label(self) -> str | None:
        """The FFmpeg line in About: the label, marked when the version is refused."""
        if self.label is None or self.state is not FfmpegState.UNSUPPORTED:
            return self.label
        return f"{self.label} (unsupported)"


def _run_version(argv: Sequence[str]) -> Completed:
    return run_sync(argv, timeout_s=15)


def check(located: Located, run: Run = _run_version) -> Readiness:
    """Run the located ffmpeg once and decide whether the app may use it."""
    if located.tools is None:
        return Readiness(FfmpegState.NOT_FOUND, located.searched)
    ffmpeg = located.tools.ffmpeg
    result = run([str(ffmpeg), "-version"])
    if result.exit_code != 0:
        log.warning("ffmpeg -version failed: %s", result.stderr[-500:])
        return Readiness(FfmpegState.DOES_NOT_RUN, located.searched, ffmpeg)
    output = result.stdout.decode("utf-8", "replace")
    version = parse_ffmpeg_version(output)
    words = output.split(maxsplit=3)  # "ffmpeg version n8.1.3-23-g5c4f5744cd Copyright …"
    label = words[2] if len(words) > 2 else None
    if not is_supported_version(version):
        log.warning("unsupported FFmpeg version %s at %s", version, ffmpeg)
        return Readiness(
            FfmpegState.UNSUPPORTED, located.searched, ffmpeg, version=version, label=label
        )
    log.info("ffmpeg %s at %s", version, ffmpeg)
    return Readiness(FfmpegState.READY, located.searched, ffmpeg, located.tools, version, label)
