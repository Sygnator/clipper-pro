"""Reading media information with ffprobe: argv builders, pure parsers and runners."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QCoreApplication, QObject, QTimer, Signal

from clipper.core.cache import DiskCache, digest, file_identity
from clipper.core.ffmpeg.process import FfmpegProcess, run_sync
from clipper.core.session import MediaInfo, StreamInfo

PROBE_TIMEOUT_S = 30.0
KEYFRAMES_TIMEOUT_S = 120.0


class ProbeError(Exception):
    """ffprobe failed or its output was unusable. ``stderr`` is shown as details (A9)."""

    def __init__(self, message: str, stderr: str = "") -> None:
        super().__init__(message)
        self.stderr = stderr


# ----------------------------------------------------------------------------- argv


def probe_argv(ffprobe: Path, source: Path) -> list[str]:
    return [
        str(ffprobe), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
        str(source),
    ]  # fmt: skip


def keyframes_argv(ffprobe: Path, source: Path) -> list[str]:
    """A packet scan (no decoding) of the first video stream."""
    return [
        str(ffprobe), "-v", "error", "-select_streams", "v:0",
        "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0",
        str(source),
    ]  # fmt: skip


# ----------------------------------------------------------------------------- parsing


def _finite(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _frame_rate(stream: dict[str, Any]) -> float | None:
    for key in ("avg_frame_rate", "r_frame_rate"):
        num, _, den = str(stream.get(key, "")).partition("/")
        numerator, denominator = _finite(num), _finite(den or "1")
        if numerator and denominator and numerator > 0 and denominator > 0:
            return numerator / denominator
    return None


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) else None


def _object(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _objects(value: object) -> list[dict[str, Any]]:
    items = cast(list[object], value) if isinstance(value, list) else []
    return [_object(item) for item in items]


def parse_probe_json(text: str) -> MediaInfo:
    """Build MediaInfo from ``-print_format json -show_format -show_streams`` output.

    The duration comes from the format, or else from the longest stream.
    """
    try:
        doc: object = json.loads(text)
    except ValueError as exc:
        raise ProbeError(f"ffprobe output is not JSON: {exc}") from None
    root = _object(doc)
    if not root:
        raise ProbeError("ffprobe output has an unexpected shape")
    fmt = _object(root.get("format"))
    streams: list[StreamInfo] = []
    for stream in _objects(root.get("streams")):
        kind = str(stream.get("codec_type", ""))
        streams.append(
            StreamInfo(
                kind=kind,
                codec=str(stream.get("codec_name", "")),
                width=_optional_int(stream.get("width")),
                height=_optional_int(stream.get("height")),
                fps=_frame_rate(stream) if kind == "video" else None,
                duration=_finite(stream.get("duration")),
            )
        )

    duration = _finite(fmt.get("duration"))
    if duration is None or duration <= 0:
        durations = [s.duration for s in streams if s.duration and s.duration > 0]
        duration = max(durations, default=None)
    if duration is None or duration <= 0:
        raise ProbeError("cannot determine the video's duration")
    return MediaInfo(
        duration=duration, container=str(fmt.get("format_name", "")), streams=tuple(streams)
    )


def parse_keyframes_csv(text: str) -> tuple[float, ...]:
    """Sorted, unique timestamps of packets flagged ``K`` in ``csv=p=0`` output."""
    found: set[float] = set()
    for line in text.splitlines():
        timestamp, _, flags = line.strip().partition(",")
        if "K" in flags and (seconds := _finite(timestamp)) is not None:
            found.add(seconds)
    return tuple(sorted(found))


# ----------------------------------------------------------------------------- running


def _decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def probe_sync(ffprobe: Path, source: Path, timeout_s: float = PROBE_TIMEOUT_S) -> MediaInfo:
    """Blocking probe for the CLI. The UI uses ``start_probe``."""
    result = run_sync(probe_argv(ffprobe, source), timeout_s)
    stderr = _decode(result.stderr)
    if result.exit_code != 0:
        raise ProbeError("ffprobe failed", stderr=stderr)
    try:
        return parse_probe_json(_decode(result.stdout))
    except ProbeError as exc:
        raise ProbeError(str(exc), stderr=stderr) from None


def probe_keyframes_sync(
    ffprobe: Path, source: Path, timeout_s: float = KEYFRAMES_TIMEOUT_S
) -> tuple[float, ...]:
    result = run_sync(keyframes_argv(ffprobe, source), timeout_s)
    if result.exit_code != 0:
        raise ProbeError("ffprobe failed", stderr=_decode(result.stderr))
    return parse_keyframes_csv(_decode(result.stdout))


def _dispose(job: QObject) -> None:
    """Delete a finished job later, owned by the application rather than its requester.

    If the requester were destroyed before the event loop runs (a parentless Prober going
    out of scope), it would delete the job while that job's deleteLater is still pending,
    which aborts the interpreter.
    """
    job.setParent(QCoreApplication.instance())
    job.deleteLater()


class FfprobeJob(QObject):
    """One asynchronous ffprobe run whose stdout is turned into a result by ``parse``.

    Emits exactly one of ``succeeded`` or ``failed``, unless it is cancelled first, in
    which case it emits neither. A run that takes longer than ``timeout_s`` (a stalled
    network share) is killed and reported as failed, so the window never waits forever.
    """

    succeeded = Signal(object)  # whatever ``parse`` returns
    failed = Signal(object)  # ProbeError

    def __init__(
        self,
        argv: list[str],
        parse: Callable[[str], object],
        parent: QObject | None = None,
        *,
        timeout_s: float,
    ) -> None:
        super().__init__(parent)
        self._parse = parse
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._process = FfmpegProcess(argv, self)
        self._process.stdout.connect(self._stdout.extend)
        self._process.stderr.connect(self._stderr.extend)
        self._process.finished.connect(self._on_finished)
        # Start from the event loop so callers can connect before any signal fires.
        QTimer.singleShot(0, self._start)  # pyright: ignore[reportUnknownMemberType]
        self._cancelled = False
        self._timed_out = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._timer.start(round(timeout_s * 1000))

    def cancel(self) -> None:
        """Stop the run; neither signal fires afterwards."""
        self._cancelled = True
        self._timer.stop()
        self._process.kill()

    def _start(self) -> None:
        if not self._cancelled:
            self._process.start()

    def _on_timeout(self) -> None:
        if self._process.is_running():
            self._timed_out = True
            self._process.kill()  # finished(None) follows and reports the failure

    def _on_finished(self, exit_code: int | None) -> None:
        self._timer.stop()
        if self._cancelled:
            return
        stderr = _decode(bytes(self._stderr))
        if self._timed_out:
            self.failed.emit(ProbeError("ffprobe timed out", stderr=stderr))
            return
        if exit_code is None and not stderr:
            stderr = self._process.error_string()
        if exit_code != 0:
            self.failed.emit(ProbeError("ffprobe failed", stderr=stderr))
            return
        try:
            result = self._parse(_decode(bytes(self._stdout)))
        except ProbeError as exc:
            self.failed.emit(ProbeError(str(exc), stderr=stderr))
            return
        self.succeeded.emit(result)


class ProbeJob(FfprobeJob):
    """Reads MediaInfo: ``succeeded(MediaInfo)`` or ``failed(ProbeError)``."""

    def __init__(
        self,
        ffprobe: Path,
        source: Path,
        parent: QObject | None = None,
        *,
        timeout_s: float = PROBE_TIMEOUT_S,
    ) -> None:
        super().__init__(probe_argv(ffprobe, source), parse_probe_json, parent, timeout_s=timeout_s)


class KeyframeJob(FfprobeJob):
    """Lists keyframe times: ``succeeded(tuple[float, ...])`` or ``failed(ProbeError)``.

    A packet scan reads the whole file, so on a large file it can take a while.
    """

    def __init__(
        self,
        ffprobe: Path,
        source: Path,
        parent: QObject | None = None,
        *,
        timeout_s: float = KEYFRAMES_TIMEOUT_S,
    ) -> None:
        super().__init__(
            keyframes_argv(ffprobe, source), parse_keyframes_csv, parent, timeout_s=timeout_s
        )


def start_probe(
    ffprobe: Path,
    source: Path,
    parent: QObject | None = None,
    *,
    timeout_s: float = PROBE_TIMEOUT_S,
) -> ProbeJob:
    return ProbeJob(ffprobe, source, parent, timeout_s=timeout_s)


def start_keyframes(
    ffprobe: Path,
    source: Path,
    parent: QObject | None = None,
    *,
    timeout_s: float = KEYFRAMES_TIMEOUT_S,
) -> KeyframeJob:
    return KeyframeJob(ffprobe, source, parent, timeout_s=timeout_s)


class Prober(QObject):
    """The ``prober(path, on_success, on_failure)`` callable MainWindow expects.

    Keeps each ProbeJob alive until it reports, then releases it.
    """

    def __init__(self, ffprobe: Path | None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ffprobe = ffprobe
        self._jobs: set[ProbeJob] = set()

    def __call__(
        self,
        source: Path,
        on_success: Callable[[MediaInfo], None],
        on_failure: Callable[[ProbeError], None],
    ) -> None:
        if self._ffprobe is None:
            error = ProbeError("ffprobe was not found")
            QTimer.singleShot(0, lambda: on_failure(error))  # pyright: ignore[reportUnknownMemberType]
            return
        job = start_probe(self._ffprobe, source, self)
        self._jobs.add(job)

        def release() -> None:
            self._jobs.discard(job)
            _dispose(job)

        def succeeded(media: MediaInfo) -> None:
            release()
            on_success(media)

        def failed(error: ProbeError) -> None:
            release()
            on_failure(error)

        job.succeeded.connect(succeeded)
        job.failed.connect(failed)


class KeyframeProber(QObject):
    """The ``keyframer(path, on_success, on_failure)`` callable MainWindow expects.

    Only the latest request matters: a new one cancels the scan before it, whose
    callbacks then never run. Results are kept in ``cache_dir`` (if given), keyed by the
    file's path, size and modification time, so reopening a big file is instant.
    """

    def __init__(
        self, ffprobe: Path | None, cache_dir: Path | None = None, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._ffprobe = ffprobe
        self._cache = DiskCache(cache_dir) if cache_dir is not None else None
        self._job: KeyframeJob | None = None
        self._generation = 0
        self.scans_started = 0

    def __call__(
        self,
        source: Path,
        on_success: Callable[[tuple[float, ...]], None],
        on_failure: Callable[[ProbeError], None],
    ) -> None:
        self.cancel()
        generation = self._generation

        def later(callback: Callable[[], None]) -> None:
            def run() -> None:
                if generation == self._generation:
                    callback()

            QTimer.singleShot(0, run)  # pyright: ignore[reportUnknownMemberType]

        if self._ffprobe is None:
            error = ProbeError("ffprobe was not found")
            later(lambda: on_failure(error))
            return
        identity = file_identity(source)
        key = digest("keyframes", identity) if identity is not None else None
        if self._cache is not None and key is not None:
            cached = self._cache.read(key, ".txt")
            if cached is not None:
                keyframes = _parse_cached_keyframes(cached)
                later(lambda: on_success(keyframes))
                return

        job = start_keyframes(self._ffprobe, source, self)
        self._job = job
        self.scans_started += 1

        def succeeded(keyframes: tuple[float, ...]) -> None:
            self._release(job)
            if self._cache is not None and key is not None:
                self._cache.write(key, ".txt", "\n".join(map(repr, keyframes)).encode())
            on_success(keyframes)

        def failed(error: ProbeError) -> None:
            self._release(job)
            on_failure(error)

        job.succeeded.connect(succeeded)
        job.failed.connect(failed)

    def cancel(self) -> None:
        """Forget the current request; its callbacks will not run."""
        self._generation += 1
        if self._job is not None:
            self._job.cancel()
            self._release(self._job)

    def _release(self, job: KeyframeJob) -> None:
        if self._job is job:
            self._job = None
        _dispose(job)


def _parse_cached_keyframes(data: bytes) -> tuple[float, ...]:
    return tuple(
        seconds for line in _decode(data).splitlines() if (seconds := _finite(line)) is not None
    )
