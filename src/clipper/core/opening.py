"""Opening a Source: probe it, load it into the Session, then find its Keyframes.

Only the latest open counts. A probe answer for an earlier open, and Keyframes for a
Source that is no longer loaded, are dropped here. The probe and the scan answer later,
from the event loop.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from clipper.core.ffmpeg.probe import ProbeError
from clipper.core.session import Listener, MediaInfo, Session

log = logging.getLogger(__name__)

type Prober = Callable[[Path, Callable[[MediaInfo], None], Callable[[ProbeError], None]], None]
type Keyframer = Callable[
    [Path, Callable[[tuple[float, ...]], None], Callable[[ProbeError], None]], None
]


@dataclass(frozen=True)
class Reading:
    """``path`` is being probed. The Session still holds the previous Source, if any."""

    path: Path


@dataclass(frozen=True)
class Loaded:
    """``path`` is the Session's Source. Its Keyframes may still be on their way."""

    path: Path


@dataclass(frozen=True)
class Failed:
    """``path`` could not be probed. The Session still holds the previous Source, if any."""

    path: Path
    error: ProbeError


type OpenState = Reading | Loaded | Failed


class SourceOpener:
    """Opens Sources into ``session``. ``state`` is None until the first ``open``."""

    def __init__(
        self, session: Session, prober: Prober, keyframer: Keyframer | None = None
    ) -> None:
        self._session = session
        self._prober = prober
        self._keyframer = keyframer
        self._state: OpenState | None = None
        self._opening = 0  # bumped by every open(); only the latest probe answer counts
        self._loaded = 0  # the open whose Source the Session holds; only its Keyframes count
        self._listeners: list[Listener] = []

    @property
    def state(self) -> OpenState | None:
        return self._state

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Call ``listener()`` after every state change; returns an idempotent unsubscribe."""
        self._listeners.append(listener)

        def unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe

    def open(self, path: Path) -> None:
        """Probe ``path`` (already resolved) and load it into the Session if that works."""
        self._opening += 1
        ticket = self._opening

        def succeeded(media: MediaInfo) -> None:
            if ticket == self._opening:
                self._load(ticket, path, media)

        def failed(error: ProbeError) -> None:
            if ticket == self._opening:
                self._set_state(Failed(path, error))

        self._set_state(Reading(path))
        self._prober(path, succeeded, failed)

    def _load(self, ticket: int, path: Path, media: MediaInfo) -> None:
        self._loaded = ticket
        self._state = Loaded(path)  # set first: Session listeners must not see Reading
        self._session.load(path, media)
        self._notify()
        if media.keyframes is None and self._keyframer is not None:
            self._find_keyframes(self._keyframer, ticket, path)

    def _find_keyframes(self, keyframer: Keyframer, ticket: int, path: Path) -> None:
        def succeeded(keyframes: tuple[float, ...]) -> None:
            if ticket == self._loaded:
                self._session.set_keyframes(path, keyframes)

        def failed(error: ProbeError) -> None:
            log.warning("keyframe scan failed for %s: %s\n%s", path, error, error.stderr)

        keyframer(path, succeeded, failed)

    def _set_state(self, state: OpenState) -> None:
        self._state = state
        self._notify()

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()
