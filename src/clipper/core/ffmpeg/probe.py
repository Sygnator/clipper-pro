"""Reading media information with ffprobe: argv builders, pure parsers and runners."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QObject, QTimer

from clipper.core.cache import DiskCache, derived_key, file_identity
from clipper.core.ffmpeg.process import Ending, FfmpegProcess, Outcome, run_sync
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


def probe_result[T](outcome: Outcome, parse: Callable[[str], T]) -> T | ProbeError:
    """Turn a finished ffprobe run into ``parse``'s result, or the ProbeError to report.

    Every error carries ffprobe's stderr tail as details (A9). A cancelled run gives
    "ffprobe failed" too; callers that cancel drop that outcome themselves.
    """
    if outcome.ending is Ending.TIMED_OUT:
        return ProbeError("ffprobe timed out", stderr=outcome.stderr)
    if not outcome.succeeded:
        return ProbeError("ffprobe failed", stderr=outcome.stderr)
    try:
        return parse(_decode(outcome.stdout))
    except ProbeError as exc:
        return ProbeError(str(exc), stderr=outcome.stderr)


def probe_sync(ffprobe: Path, source: Path, timeout_s: float = PROBE_TIMEOUT_S) -> MediaInfo:
    """Blocking probe for the CLI. The UI uses ``Prober``."""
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


class Prober(QObject):
    """The ``prober(path, on_success, on_failure)`` callable MainWindow expects.

    Each probe is an FfmpegProcess owned by this object until it reports; after that
    the process deletes itself.
    """

    def __init__(
        self,
        ffprobe: Path | None,
        parent: QObject | None = None,
        *,
        timeout_s: float = PROBE_TIMEOUT_S,
    ) -> None:
        super().__init__(parent)
        self._ffprobe = ffprobe
        self._timeout_s = timeout_s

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
        process = FfmpegProcess(probe_argv(self._ffprobe, source), self, timeout_s=self._timeout_s)

        def finished(outcome: Outcome) -> None:
            # Going through self keeps a Prober that nobody else holds alive until it
            # answers; otherwise it would be collected along with its running process.
            self._answer(outcome, on_success, on_failure)

        process.finished.connect(finished)
        process.start()

    def _answer(
        self,
        outcome: Outcome,
        on_success: Callable[[MediaInfo], None],
        on_failure: Callable[[ProbeError], None],
    ) -> None:
        result = probe_result(outcome, parse_probe_json)
        if isinstance(result, ProbeError):
            on_failure(result)
        else:
            on_success(result)


class KeyframeProber(QObject):
    """The ``keyframer(path, on_success, on_failure)`` callable MainWindow expects.

    Only the latest request matters: a new one cancels the scan before it, whose
    callbacks then never run. Results are kept in ``cache_dir`` (if given), keyed by the
    file's path, size and modification time, so reopening a big file is instant.
    """

    def __init__(
        self,
        ffprobe: Path | None,
        cache_dir: Path | None = None,
        parent: QObject | None = None,
        *,
        timeout_s: float = KEYFRAMES_TIMEOUT_S,
    ) -> None:
        super().__init__(parent)
        self._ffprobe = ffprobe
        self._timeout_s = timeout_s
        self._cache = DiskCache(cache_dir) if cache_dir is not None else None
        self._process: FfmpegProcess | None = None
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
        key = derived_key("keyframes", identity) if identity is not None else None
        if self._cache is not None and key is not None:
            cached = self._cache.read(key, ".txt")
            if cached is not None:
                keyframes = _parse_cached_keyframes(cached)
                later(lambda: on_success(keyframes))
                return

        process = FfmpegProcess(
            keyframes_argv(self._ffprobe, source), self, timeout_s=self._timeout_s
        )
        self._process = process
        self.scans_started += 1

        def finished(outcome: Outcome) -> None:
            if generation != self._generation:
                return  # cancelled, or replaced by a newer request
            self._process = None
            result = probe_result(outcome, parse_keyframes_csv)
            if isinstance(result, ProbeError):
                on_failure(result)
                return
            if self._cache is not None and key is not None:
                self._cache.write(key, ".txt", "\n".join(map(repr, result)).encode())
            on_success(result)

        process.finished.connect(finished)
        process.start()

    def cancel(self) -> None:
        """Forget the current request; its callbacks will not run. A running scan is killed."""
        self._generation += 1
        if self._process is not None:
            self._process.cancel()
            self._process = None


def _parse_cached_keyframes(data: bytes) -> tuple[float, ...]:
    return tuple(
        seconds for line in _decode(data).splitlines() if (seconds := _finite(line)) is not None
    )
