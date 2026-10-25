"""The one place that launches external programs (ADR 0004).

``FfmpegProcess`` wraps QProcess so callers get raw output bytes and exactly one
``finished`` signal, whatever happens: a normal exit, a crash, a kill, or a failure to
start. On Windows, Qt starts console programs with CREATE_NO_WINDOW when the app has no
console of its own, so no console window flashes (A8; verified on the frozen build).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QCoreApplication, QObject, QProcess, Signal

log = logging.getLogger(__name__)


def dispose_later(obj: QObject) -> None:
    """Delete a finished process or job later, owned by the application, not its parent.

    The parent may be destroyed before the event loop runs the pending deleteLater: a
    parentless service going out of scope, or one whose last reference is a lambda
    connected to the child's own signal, released while the child is being destroyed.
    It would then delete the child a second time, which aborts the interpreter.
    """
    obj.setParent(QCoreApplication.instance())
    obj.deleteLater()


class FfmpegProcess(QObject):
    stdout = Signal(bytes)
    stderr = Signal(bytes)
    # The exit code, or None when the process was killed or never started.
    finished = Signal(object)

    def __init__(self, argv: Sequence[str], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._argv = list(argv)
        self._done = False
        self._killed = False
        self._process = QProcess(self)
        self._process.readyReadStandardOutput.connect(self._read_stdout)
        self._process.readyReadStandardError.connect(self._read_stderr)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)

    @property
    def argv(self) -> list[str]:
        return list(self._argv)

    def error_string(self) -> str:
        return self._process.errorString()

    def start(self) -> None:
        log.info("start: %s", self._argv)
        self._process.start(self._argv[0], self._argv[1:])  # pyright: ignore[reportUnknownMemberType]

    def is_running(self) -> bool:
        return self._process.state() != QProcess.ProcessState.NotRunning

    def kill(self) -> None:
        if self.is_running():
            self._killed = True
            self._process.kill()

    def _read_stdout(self) -> None:
        if data := self._process.readAllStandardOutput().data():
            self.stdout.emit(bytes(data))

    def _read_stderr(self) -> None:
        if data := self._process.readAllStandardError().data():
            self.stderr.emit(bytes(data))

    def _on_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        self._read_stdout()
        self._read_stderr()
        # Not keyed on ExitStatus: on Windows Qt reports any negative exit code as a
        # crash, and FFmpeg's error codes (AVERROR) are negative.
        self._finish(None if self._killed else exit_code)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        # Only a failed start skips `finished`; every other error is followed by it.
        if error == QProcess.ProcessError.FailedToStart:
            self._finish(None)

    def _finish(self, exit_code: int | None) -> None:
        if self._done:
            return
        self._done = True
        log.info("exit %s: %s", exit_code, self._argv[0])
        self.finished.emit(exit_code)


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
