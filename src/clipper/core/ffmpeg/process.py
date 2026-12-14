"""The one place that launches external programs (ADR 0004).

``FfmpegProcess`` wraps QProcess and owns a run from start to a single ``Outcome``:
``finished`` fires exactly once, always from the event loop (never inside ``start()`` or
``cancel()``), whether the program exited, failed to start, was cancelled or timed out.
After that the object deletes itself, so its parent may go away at any moment.
On Windows, Qt starts console programs with CREATE_NO_WINDOW when the app has no
console of its own, so no console window flashes (A8; verified on the frozen build).
With ``keep_stdout=False`` the output arrives only through ``stdout`` and ``Outcome.stdout``
is empty, for runs whose output is too big to keep.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from PySide6.QtCore import QCoreApplication, QObject, QProcess, QTimer, Signal

from clipper.core.ffmpeg.progress import StderrTail

log = logging.getLogger(__name__)


class Ending(Enum):
    """How a run ended."""

    EXITED = "exited"  # the program ran to its end; Outcome.exit_code says how it went
    FAILED_TO_START = "failed_to_start"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


@dataclass(frozen=True)
class Outcome:
    ending: Ending
    exit_code: int | None  # set only when ending is EXITED
    stdout: bytes  # everything the program wrote to stdout
    stderr: str  # the last 20 lines, decoded as UTF-8; why it failed to start, if it did

    @property
    def succeeded(self) -> bool:
        return self.ending is Ending.EXITED and self.exit_code == 0


def _dispose_later(obj: QObject) -> None:
    """Delete a finished process later, owned by the application, not its parent.

    A parent whose last reference is a callable connected to the child's own signal is
    released while the child is being destroyed, and would then delete the child a
    second time, which aborts the interpreter. Once the child belongs to the
    application, its parent can go away at any moment.
    """
    obj.setParent(QCoreApplication.instance())
    obj.deleteLater()


class FfmpegProcess(QObject):
    """One run of an external program, from start to a single Outcome (see the module doc)."""

    stdout = Signal(bytes)  # chunks as they arrive, for live progress
    finished = Signal(object)  # Outcome, exactly once, always from the event loop

    def __init__(
        self,
        argv: Sequence[str],
        parent: QObject | None = None,
        *,
        timeout_s: float | None = None,
        keep_stdout: bool = True,
    ) -> None:
        super().__init__(parent)
        self._argv = list(argv)
        self._timeout_ms = None if timeout_s is None else max(1, round(timeout_s * 1000))
        self._scheduled = False
        self._ending: Ending | None = None  # set by cancel() or the timeout, before the kill
        self._done = False
        self._keep_stdout = keep_stdout
        self._stdout = bytearray()
        self._stderr = StderrTail()
        self._process = QProcess(self)
        self._process.readyReadStandardOutput.connect(self._read_stdout)
        self._process.readyReadStandardError.connect(self._read_stderr)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        # Child timers, not QTimer.singleShot: they die with this object, so a run
        # deleted with its parent never calls back into a dead object.
        self._launcher = QTimer(self)
        self._launcher.setSingleShot(True)
        self._launcher.timeout.connect(self._launch)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

    def start(self) -> None:
        """Launch from the event loop, so the outcome never arrives inside this call."""
        if self._scheduled:
            raise RuntimeError("this process was already started")
        self._scheduled = True
        self._launcher.start(0)

    def cancel(self) -> None:
        """Kill the program, or make sure it never launches. The outcome is CANCELLED."""
        if self._done or self._ending is not None:
            return
        self._ending = Ending.CANCELLED
        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
        elif not self._scheduled:
            self._scheduled = True
            self._launcher.start(0)  # report CANCELLED from the event loop

    def _launch(self) -> None:
        if self._ending is not None:  # cancelled before it ran
            self._finish(self._ending, None)
            return
        log.info("start: %s", self._argv)
        self._process.start(self._argv[0], self._argv[1:])  # pyright: ignore[reportUnknownMemberType]
        if self._timeout_ms is not None and not self._done:
            self._timer.start(self._timeout_ms)

    def _on_timeout(self) -> None:
        # Only a program that is still running timed out; one that has just exited is
        # reported normally.
        if self._ending is None and self._process.state() != QProcess.ProcessState.NotRunning:
            self._ending = Ending.TIMED_OUT
            self._process.kill()

    def _read_stdout(self) -> None:
        if data := self._process.readAllStandardOutput().data():
            chunk = bytes(data)
            if self._keep_stdout:
                self._stdout.extend(chunk)
            self.stdout.emit(chunk)

    def _read_stderr(self) -> None:
        if data := self._process.readAllStandardError().data():
            self._stderr.feed(bytes(data))

    def _on_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        self._read_stdout()
        self._read_stderr()
        # Not keyed on ExitStatus: on Windows Qt reports any negative exit code as a
        # crash, and FFmpeg's error codes (AVERROR) are negative.
        self._finish(self._ending or Ending.EXITED, exit_code)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        # Only a failed start skips `finished`; every other error is followed by it.
        if error == QProcess.ProcessError.FailedToStart:
            self._stderr.feed(self._process.errorString().encode())
            self._finish(self._ending or Ending.FAILED_TO_START, None)

    def _finish(self, ending: Ending, exit_code: int | None) -> None:
        if self._done:
            return
        self._done = True
        self._timer.stop()
        outcome = Outcome(
            ending,
            exit_code if ending is Ending.EXITED else None,
            bytes(self._stdout),
            self._stderr.text(),
        )
        log.info("%s %s: %s", ending.value, outcome.exit_code, self._argv[0])
        # Hand ourselves to the application first: a handler below may drop our parent.
        _dispose_later(self)
        self.finished.emit(outcome)


@dataclass(frozen=True)
class Completed:
    exit_code: int | None
    stdout: bytes
    stderr: bytes


def run_sync(argv: Sequence[str], timeout_s: float = 30) -> Completed:
    """Run a short command to completion. For the CLI and start-up checks only:
    it blocks, so the UI must use FfmpegProcess instead."""
    process = QProcess()
    process.start(argv[0], list(argv[1:]))  # pyright: ignore[reportUnknownMemberType]
    if not process.waitForStarted(10_000):
        return Completed(None, b"", process.errorString().encode())
    process.closeWriteChannel()
    if not process.waitForFinished(int(timeout_s * 1000)):
        process.kill()
        process.waitForFinished(2_000)
        return Completed(None, b"", b"timed out")
    stdout = bytes(process.readAllStandardOutput().data())
    stderr = bytes(process.readAllStandardError().data())
    return Completed(process.exitCode(), stdout, stderr)
