"""Timeline thumbnails: one short FFmpeg run per tile, cached in memory and on disk.

Each tile is ``ffmpeg -ss T -i src -frames:v 1 -vf scale=-2:H`` piped out as PNG. Input
seeking makes that cheap: FFmpeg jumps to the keyframe before T and decodes at most one
GOP. At most ``max_processes`` run at once; the rest wait in a queue.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage

from clipper.core.cache import DiskCache, FileIdentity, derived_key, file_identity
from clipper.core.ffmpeg.process import FfmpegProcess, Outcome
from clipper.core.timecode import ffmpeg_seconds

THUMBNAIL_TIMEOUT_S = 20.0
MEMORY_ITEMS = 400  # about 3 MB at the timeline's tile size


def thumbnail_argv(ffmpeg: Path, source: Path, t: float, height: int) -> list[str]:
    return [
        str(ffmpeg), "-hide_banner", "-nostdin", "-v", "error",
        "-ss", ffmpeg_seconds(t), "-i", str(source),
        "-frames:v", "1", "-an", "-sn", "-vf", f"scale=-2:{height}",
        "-f", "image2pipe", "-c:v", "png", "pipe:1",
    ]  # fmt: skip


def cache_key(identity: FileIdentity, t: float, height: int) -> str:
    """Identifies one tile of one version of a file. Times are compared to the millisecond."""
    return derived_key("thumbnail", identity, round(t * 1000), height)


@dataclass(frozen=True)
class _Request:
    key: str
    source: Path
    t: float
    height: int


class ThumbnailService(QObject):
    """Delivers ``thumbnail_ready(t, image)`` for each ``request``, always asynchronously.

    Requests that fail (a time past the last frame, an unreadable file) are remembered
    and not retried. ``cancel_all`` drops everything queued or running, for when another
    file is opened.
    """

    thumbnail_ready = Signal(float, QImage)

    def __init__(
        self,
        ffmpeg: Path,
        cache_dir: Path | None,
        max_processes: int = 3,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._ffmpeg = ffmpeg
        self._disk = DiskCache(cache_dir) if cache_dir is not None else None
        self._max_processes = max(1, max_processes)
        self._pending: OrderedDict[str, _Request] = OrderedDict()
        # each launched run and its generation, until its outcome arrives
        self._live: dict[FfmpegProcess, tuple[_Request, int]] = {}
        self._memory: OrderedDict[str, QImage] = OrderedDict()
        self._failed: set[str] = set()
        self._identities: dict[Path, FileIdentity | None] = {}
        self._generation = 0
        self.processes_started = 0
        self.max_concurrent_seen = 0

    @property
    def idle(self) -> bool:
        """Nothing queued and no FFmpeg running."""
        return not self._pending and not self._live

    # ------------------------------------------------------------------ requests
    def request(self, source: Path, t: float, height: int) -> None:
        if source not in self._identities:
            self._identities[source] = file_identity(source)
        identity = self._identities[source]
        if identity is None:
            return
        key = cache_key(identity, t, height)
        if key in self._failed or self._in_flight(key) or key in self._pending:
            return
        image = self._cached(key)
        if image is not None:
            self._deliver_later(t, image)
            return
        self._pending[key] = _Request(key, source, t, height)
        self._pump()

    def cancel_pending(self) -> None:
        """Forget queued requests; the running ones still finish and are delivered."""
        self._pending.clear()

    def cancel_all(self) -> None:
        """Forget queued requests and stop the running ones; nothing more is delivered."""
        self._generation += 1
        self._pending.clear()
        self._identities.clear()
        for process in self._live:
            process.cancel()  # its outcome arrives later and is dropped as stale

    # ------------------------------------------------------------------ cache
    def _cached(self, key: str) -> QImage | None:
        if (image := self._memory.get(key)) is not None:
            self._memory.move_to_end(key)
            return image
        if self._disk is None or (data := self._disk.read(key, ".png")) is None:
            return None
        image = QImage.fromData(data)
        if image.isNull():
            return None
        self._remember(key, image)
        return image

    def _remember(self, key: str, image: QImage) -> None:
        self._memory[key] = image
        self._memory.move_to_end(key)
        while len(self._memory) > MEMORY_ITEMS:
            self._memory.popitem(last=False)

    def _deliver_later(self, t: float, image: QImage) -> None:
        generation = self._generation

        def deliver() -> None:
            if generation == self._generation:
                self.thumbnail_ready.emit(t, image)

        QTimer.singleShot(0, deliver)  # pyright: ignore[reportUnknownMemberType]

    # ------------------------------------------------------------------ processes
    def _pump(self) -> None:
        while self._pending and len(self._live) < self._max_processes:
            _, request = self._pending.popitem(last=False)
            self._launch(request)

    def _in_flight(self, key: str) -> bool:
        """A current run is making this tile. Runs stopped by cancel_all don't count."""
        return any(
            request.key == key and generation == self._generation
            for request, generation in self._live.values()
        )

    def _launch(self, request: _Request) -> None:
        process = FfmpegProcess(
            thumbnail_argv(self._ffmpeg, request.source, request.t, request.height),
            self,
            timeout_s=THUMBNAIL_TIMEOUT_S,
        )

        def on_finished(outcome: Outcome) -> None:
            self._on_finished(process, outcome)

        process.finished.connect(on_finished)
        self._live[process] = (request, self._generation)
        self.processes_started += 1
        self.max_concurrent_seen = max(self.max_concurrent_seen, len(self._live))
        process.start()

    def _on_finished(self, process: FfmpegProcess, outcome: Outcome) -> None:
        request, generation = self._live.pop(process)
        if generation == self._generation:
            image = QImage.fromData(outcome.stdout) if outcome.succeeded else QImage()
            if image.isNull():
                self._failed.add(request.key)
            else:
                self._remember(request.key, image)
                if self._disk is not None:
                    self._disk.write(request.key, ".png", outcome.stdout)
                self.thumbnail_ready.emit(request.t, image)
        self._pump()
