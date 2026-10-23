"""Reading media information with ffprobe: argv builders, pure parsers and runners."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QObject, QTimer, Signal

from clipper.core.ffmpeg.process import FfmpegProcess, run_sync
from clipper.core.session import MediaInfo, StreamInfo

PROBE_TIMEOUT_S = 30.0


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


def probe_keyframes_sync(ffprobe: Path, source: Path, timeout_s: float = 120) -> tuple[float, ...]:
    result = run_sync(keyframes_argv(ffprobe, source), timeout_s)
    if result.exit_code != 0:
        raise ProbeError("ffprobe failed", stderr=_decode(result.stderr))
    return parse_keyframes_csv(_decode(result.stdout))


class ProbeJob(QObject):
    """One asynchronous probe. Emits exactly one of ``succeeded`` or ``failed``.

    A probe that takes longer than ``timeout_s`` (a stalled network share) is killed
    and reported as failed, so the window never waits forever.
    """

    succeeded = Signal(object)  # MediaInfo
    failed = Signal(object)  # ProbeError

    def __init__(
        self,
        ffprobe: Path,
        source: Path,
        parent: QObject | None = None,
        *,
        timeout_s: float = PROBE_TIMEOUT_S,
    ) -> None:
        super().__init__(parent)
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._process = FfmpegProcess(probe_argv(ffprobe, source), self)
        self._process.stdout.connect(self._stdout.extend)
        self._process.stderr.connect(self._stderr.extend)
        self._process.finished.connect(self._on_finished)
        # Start from the event loop so callers can connect before any signal fires.
        QTimer.singleShot(0, self._process.start)  # pyright: ignore[reportUnknownMemberType]
        self._timed_out = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._timer.start(round(timeout_s * 1000))

    def _on_timeout(self) -> None:
        if self._process.is_running():
            self._timed_out = True
            self._process.kill()  # finished(None) follows and reports the failure

    def _on_finished(self, exit_code: int | None) -> None:
        self._timer.stop()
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
            media = parse_probe_json(_decode(bytes(self._stdout)))
        except ProbeError as exc:
            self.failed.emit(ProbeError(str(exc), stderr=stderr))
            return
        self.succeeded.emit(media)


def start_probe(
    ffprobe: Path,
    source: Path,
    parent: QObject | None = None,
    *,
    timeout_s: float = PROBE_TIMEOUT_S,
) -> ProbeJob:
    return ProbeJob(ffprobe, source, parent, timeout_s=timeout_s)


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
            job.deleteLater()

        def succeeded(media: MediaInfo) -> None:
            release()
            on_success(media)

        def failed(error: ProbeError) -> None:
            release()
            on_failure(error)

        job.succeeded.connect(succeeded)
        job.failed.connect(failed)
