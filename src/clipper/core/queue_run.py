"""One Cut all run: hands out a QueuePlan's jobs one at a time and keeps the score (ADR 0012).

Pure: MainWindow starts each job on the runner it already has and reports each result
here, so the single Cut and Cut all share one CutRunner.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from clipper.core.ffmpeg.jobs import CutJob


@dataclass(frozen=True)
class QueueSummary:
    total: int
    saved: tuple[Path, ...]
    failed: tuple[int, ...]  # queued cut numbers
    cancelled: bool

    @property
    def all_saved(self) -> bool:
        return not self.cancelled and not self.failed and len(self.saved) == self.total


class QueueRun:
    def __init__(self, jobs: Sequence[tuple[int, CutJob]]) -> None:
        if not jobs:
            raise ValueError("a run needs at least one job")
        self._jobs = tuple(jobs)
        self._index = 0
        self._saved: list[Path] = []
        self._failed: list[int] = []
        self._cancelled = False
        self._over = False

    @property
    def current(self) -> tuple[int, CutJob]:
        return self._jobs[self._index]

    @property
    def index(self) -> int:
        return self._index

    @property
    def total(self) -> int:
        return len(self._jobs)

    def overall(self, fraction: float) -> float:
        """Progress of the whole run, 0..1, given the current job's fraction."""
        return min(max((self._index + fraction) / self.total, 0.0), 1.0)

    def record(self, saved: Path | None, *, cancelled: bool = False) -> tuple[int, CutJob] | None:
        """Report the current job's end; return the next job, or None when the run is over.

        ``saved`` is the written file (success) or None (failure). After a cancel,
        or after the last job, the run is over and later calls raise RuntimeError.
        """
        if self._over:
            raise RuntimeError("the run is over")
        if cancelled:
            self._cancelled = True
            self._over = True
            return None
        if saved is None:
            self._failed.append(self.current[0])
        else:
            self._saved.append(saved)
        if self._index + 1 >= self.total:
            self._over = True
            return None
        self._index += 1
        return self.current

    def summary(self) -> QueueSummary:
        return QueueSummary(self.total, tuple(self._saved), tuple(self._failed), self._cancelled)
