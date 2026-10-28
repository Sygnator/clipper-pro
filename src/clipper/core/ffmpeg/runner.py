"""Runs one CutJob at a time and reports progress and a single result (F9 to F12, A1, A2).

FFmpeg writes to the job's temp file. Only a successful run is promoted to the final
path with ``os.replace``; a failed or cancelled run deletes the temp file, so an
existing output is never damaged (ADR 0005). Cancelling is not an error.
"""

from __future__ import annotations

import contextlib
import logging
import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from clipper.core.ffmpeg.jobs import CutJob
from clipper.core.ffmpeg.process import FfmpegProcess, Outcome
from clipper.core.ffmpeg.progress import ProgressParser, StderrTail
from clipper.core.session import is_same_file

log = logging.getLogger(__name__)


class CutStatus(Enum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class CutResult:
    status: CutStatus
    output: Path | None  # the final file, set only on success
    exit_code: int | None  # None when FFmpeg never started or was killed
    stderr_tail: str


class _Run:
    """State for the job in flight."""

    def __init__(self, job: CutJob, process: FfmpegProcess) -> None:
        self.job = job
        self.process = process
        self.progress = ProgressParser(max(job.clip_duration, 1e-3))
        self.stderr = StderrTail()
        self.cancelled = False
        self.setup_error = ""  # why the run stopped before FFmpeg started


class CutRunner(QObject):
    progress = Signal(float)  # 0.0 to 1.0
    finished = Signal(object)  # CutResult, exactly once per start()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._run: _Run | None = None

    def is_running(self) -> bool:
        return self._run is not None

    def start(self, job: CutJob) -> None:
        """Run ``job``. ``finished`` is always emitted later, never from inside start()."""
        if self._run is not None:
            raise RuntimeError("a cut is already running")
        process = FfmpegProcess(job.argv, self)
        run = self._run = _Run(job, process)
        process.stdout.connect(self._on_stdout)
        process.finished.connect(self._on_finished)
        try:
            job.final_output.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            run.setup_error = f"Cannot create the output folder: {exc}\n"
            process.cancel()  # its outcome arrives from the event loop and is reported as FAILED
            return
        process.start()

    def cancel(self) -> None:
        """Stop the running cut; ``finished`` then reports CANCELLED. No-op when idle."""
        if self._run is not None:
            self._run.cancelled = True
            self._run.process.cancel()

    def _on_stdout(self, data: bytes) -> None:
        if self._run is not None:
            for fraction in self._run.progress.feed(data):
                self.progress.emit(fraction)

    def _on_finished(self, outcome: Outcome) -> None:
        run = self._run
        if run is None:
            return
        run.stderr.feed((run.setup_error or outcome.stderr).encode())
        if run.cancelled:
            status = CutStatus.CANCELLED
        elif run.setup_error or not outcome.succeeded:
            status = CutStatus.FAILED
        else:
            status = CutStatus.SUCCEEDED
        self._finish(status, outcome.exit_code)

    def _finish(self, status: CutStatus, exit_code: int | None) -> None:
        run, self._run = self._run, None
        if run is None:
            return
        job = run.job
        output: Path | None = None
        if status is CutStatus.SUCCEEDED:
            try:
                os.replace(job.temp_output, job.final_output)
                output = job.final_output
            except OSError as exc:
                run.stderr.feed(f"\nCannot save {job.final_output}: {exc}\n".encode())
                status = CutStatus.FAILED
        # Never delete the source, even if a job was planned without problems() (ADR 0005).
        if status is not CutStatus.SUCCEEDED and not is_same_file(job.temp_output, job.source):
            with contextlib.suppress(OSError):
                job.temp_output.unlink(missing_ok=True)
        log.info("cut %s: %s", status.value, job.final_output)
        self.finished.emit(CutResult(status, output, exit_code, run.stderr.text()))
