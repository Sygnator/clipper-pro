"""Opening a Source: probe it, load it into the Session, then find its Keyframes.

Only the latest open counts: a probe answer for an earlier open is dropped here.
Keyframes for a Source that is no longer loaded are dropped by ``Session.set_keyframes``.
The probe and the scan answer later, from the event loop.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from clipper.core.ffmpeg.probe import ProbeError
from clipper.core.session import MediaInfo, Session

log = logging.getLogger(__name__)

type Prober = Callable[[Path, Callable[[MediaInfo], None], Callable[[ProbeError], None]], None]
type Keyframer = Callable[
    [Path, Callable[[tuple[float, ...]], None], Callable[[ProbeError], None]], None
]


@dataclass(frozen=True)
class Reading:
    """The probe of ``path`` has started. The Session still holds the previous Source."""

    path: Path


@dataclass(frozen=True)
class Loaded:
    """``path`` is now the Session's Source. Its Keyframes may still be on their way."""

    path: Path


@dataclass(frozen=True)
class Failed:
    """``path`` could not be probed. The Session still holds the previous Source."""

    path: Path
    error: ProbeError


type OpenEvent = Reading | Loaded | Failed


class SourceOpener:
    """Opens Sources into ``session`` and reports each step of the latest open to ``report``.

    Every ``open`` reports ``Reading``, then later ``Loaded`` or ``Failed``, unless a newer
    ``open`` comes first.
    """

    def __init__(
        self,
        session: Session,
        prober: Prober,
        keyframer: Keyframer | None = None,
        *,
        report: Callable[[OpenEvent], None],
    ) -> None:
        self._session = session
        self._prober = prober
        self._keyframer = keyframer
        self._report = report
        self._opening = 0  # bumped by every open(); only the latest probe answer counts
        self._reading = False

    @property
    def reading(self) -> bool:
        """The latest open is still waiting for its probe."""
        return self._reading

    def open(self, path: Path) -> None:
        """Probe ``path`` (already resolved) and load it into the Session if that works."""
        self._opening += 1
        ticket = self._opening

        def succeeded(media: MediaInfo) -> None:
            if ticket != self._opening:
                return
            self._reading = False
            self._session.load(path, media)
            self._report(Loaded(path))
            if media.keyframes is None and self._keyframer is not None:
                self._find_keyframes(self._keyframer, path)

        def failed(error: ProbeError) -> None:
            if ticket != self._opening:
                return
            self._reading = False
            self._report(Failed(path, error))

        self._reading = True
        self._report(Reading(path))
        self._prober(path, succeeded, failed)

    def _find_keyframes(self, keyframer: Keyframer, path: Path) -> None:
        def succeeded(keyframes: tuple[float, ...]) -> None:
            # The Session drops them if another Source has been loaded since.
            self._session.set_keyframes(path, keyframes)

        def failed(error: ProbeError) -> None:
            log.warning("keyframe scan failed for %s: %s\n%s", path, error, error.stderr)

        keyframer(path, succeeded, failed)
