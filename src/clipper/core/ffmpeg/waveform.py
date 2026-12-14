"""Timeline waveform: one FFmpeg run per file decodes the audio to peaks, cached on disk.

FFmpeg picks the audio stream itself, as it does for the cut (neither passes -map), so the
waveform shows the sound the clip will have. The audio is mixed to mono at SAMPLE_RATE and
reduced to PEAKS_PER_SECOND peaks per second: the loudest sample of each bucket, scaled
to 0-255. The timeline resamples those peaks to its zoom, so zooming never decodes again.
The reduction runs on the UI thread as the chunks arrive (ADR 0004), which is why the
rate is low: a visual envelope needs no more.
"""

from __future__ import annotations

import logging
import sys
from array import array
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from clipper.core.cache import DiskCache, FileIdentity, derived_key, file_identity
from clipper.core.ffmpeg.process import FfmpegProcess, Outcome

log = logging.getLogger(__name__)

SAMPLE_RATE = 4000
PEAKS_PER_SECOND = 100
SAMPLES_PER_PEAK = SAMPLE_RATE // PEAKS_PER_SECOND
UPDATE_INTERVAL_MS = 250  # how often a decode in progress is shown
MEMORY_ITEMS = 8  # whole files; a two-hour one is about 720 kB


def waveform_argv(ffmpeg: Path, source: Path) -> list[str]:
    return [
        str(ffmpeg), "-hide_banner", "-nostdin", "-v", "error", "-i", str(source),
        "-vn", "-sn", "-dn", "-af", "aresample=async=1:first_pts=0",
        "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1",
    ]  # fmt: skip


def cache_key(identity: FileIdentity) -> str:
    """Identifies the peaks of one version of a file at this module's resolution."""
    return derived_key("waveform", identity, SAMPLE_RATE, PEAKS_PER_SECOND)


@dataclass(frozen=True)
class Waveform:
    peaks: bytes  # one per 1/PEAKS_PER_SECOND s from t = 0; 0 is silence, 255 full scale
    loudest: int  # max(peaks), or 0 when empty
    complete: bool  # False while FFmpeg is still decoding, or when it stopped early


class PeakBuilder:
    """Turns little-endian s16 mono chunks, split anywhere, into peaks."""

    def __init__(self) -> None:
        self.peaks = bytearray()
        self.loudest = 0
        self._carry = b""

    def feed(self, data: bytes) -> None:
        data = self._carry + data
        whole = len(data) - len(data) % (2 * SAMPLES_PER_PEAK)
        self._carry = data[whole:]
        self._add(data[:whole])

    def finish(self) -> None:
        """Turn the last, shorter bucket into a peak too (a trailing odd byte is dropped)."""
        tail = self._carry[: len(self._carry) // 2 * 2]
        self._carry = b""
        self._add(tail)

    def _add(self, data: bytes) -> None:
        samples = array("h")
        samples.frombytes(data)
        if sys.byteorder == "big":
            samples.byteswap()
        for i in range(0, len(samples), SAMPLES_PER_PEAK):
            bucket = samples[i : i + SAMPLES_PER_PEAK]
            peak = min(255, max(max(bucket), -min(bucket)) >> 7)
            self.peaks.append(peak)
            self.loudest = max(self.loudest, peak)

    def waveform(self, complete: bool) -> Waveform:
        return Waveform(bytes(self.peaks), self.loudest, complete)


class WaveformService(QObject):
    """Delivers ``waveform_changed(source, Waveform)`` for each ``request``.

    One file at a time: a new request cancels the previous one. A decode in progress is
    shown every ``UPDATE_INTERVAL_MS``, then one ``complete`` waveform follows and is
    cached. Failures (no audio stream, an unreadable file) are remembered and not retried.
    """

    waveform_changed = Signal(object, object)  # (source: Path, waveform: Waveform)

    def __init__(self, ffmpeg: Path, cache_dir: Path | None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ffmpeg = ffmpeg
        self._disk = DiskCache(cache_dir) if cache_dir is not None else None
        self._memory: OrderedDict[str, bytes] = OrderedDict()
        self._failed: set[str] = set()
        self._process: FfmpegProcess | None = None
        self._builder: PeakBuilder | None = None
        self._current: Path | None = None
        self._generation = 0
        self.processes_started = 0
        self._update_timer = QTimer(self)
        self._update_timer.setSingleShot(True)
        self._update_timer.setInterval(UPDATE_INTERVAL_MS)
        self._update_timer.timeout.connect(self._emit_partial)

    @property
    def idle(self) -> bool:
        """No FFmpeg is running."""
        return self._process is None

    # ------------------------------------------------------------------ requests
    def request(self, source: Path) -> None:
        self.cancel_all()
        identity = file_identity(source)
        if identity is None:
            return
        key = cache_key(identity)
        if key in self._failed:
            return
        if (peaks := self._cached(key)) is not None:
            self._deliver_later(source, Waveform(peaks, max(peaks, default=0), True))
            return
        self._launch(source, key)

    def cancel_all(self) -> None:
        """Stop the running decode; nothing more is delivered for earlier requests."""
        self._generation += 1
        self._update_timer.stop()
        if self._process is not None:
            self._process.cancel()  # its outcome arrives later and is dropped as stale
            self._process = None
        self._builder = None
        self._current = None

    # ------------------------------------------------------------------ cache
    def _cached(self, key: str) -> bytes | None:
        if (peaks := self._memory.get(key)) is not None:
            self._memory.move_to_end(key)
            return peaks
        if self._disk is None or (data := self._disk.read(key, ".peaks")) is None:
            return None
        self._remember(key, data)
        return data

    def _remember(self, key: str, peaks: bytes) -> None:
        self._memory[key] = peaks
        self._memory.move_to_end(key)
        while len(self._memory) > MEMORY_ITEMS:
            self._memory.popitem(last=False)

    def _deliver_later(self, source: Path, waveform: Waveform) -> None:
        generation = self._generation

        def deliver() -> None:
            if generation == self._generation:
                self.waveform_changed.emit(source, waveform)

        QTimer.singleShot(0, deliver)  # pyright: ignore[reportUnknownMemberType]

    # ------------------------------------------------------------------ the run
    def _launch(self, source: Path, key: str) -> None:
        generation = self._generation
        builder = PeakBuilder()
        process = FfmpegProcess(waveform_argv(self._ffmpeg, source), self, keep_stdout=False)

        def on_stdout(chunk: bytes) -> None:
            if generation != self._generation:
                return
            builder.feed(chunk)
            if not self._update_timer.isActive():
                self._update_timer.start()

        def on_finished(outcome: Outcome) -> None:
            if generation != self._generation:
                return
            self._finish(source, key, builder, outcome)

        process.stdout.connect(on_stdout)
        process.finished.connect(on_finished)
        self._process = process
        self._builder = builder
        self._current = source
        self.processes_started += 1
        process.start()

    def _finish(self, source: Path, key: str, builder: PeakBuilder, outcome: Outcome) -> None:
        self._process = None
        self._builder = None
        self._current = None
        self._update_timer.stop()
        builder.finish()
        if outcome.succeeded and builder.peaks:
            peaks = bytes(builder.peaks)
            self._remember(key, peaks)
            if self._disk is not None:
                self._disk.write(key, ".peaks", peaks)
            self.waveform_changed.emit(source, builder.waveform(True))
            return
        self._failed.add(key)
        log.info("waveform failed for %s: %s", source, outcome.stderr)
        if builder.peaks:
            self.waveform_changed.emit(source, builder.waveform(False))

    def _emit_partial(self) -> None:
        if self._builder is not None and self._current is not None:
            self.waveform_changed.emit(self._current, self._builder.waveform(False))
