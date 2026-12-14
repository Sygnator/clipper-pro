from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

run_mod = require("clipper.core.queue_run", phase=6)
jobs = require("clipper.core.ffmpeg.jobs", phase=6)
session_mod = require("clipper.core.session", phase=6)


def make_jobs(n: int) -> list[tuple[int, object]]:
    return [
        (
            i,
            jobs.CutJob(
                ("ffmpeg",),
                Path("s.mp4"),
                Path(f"o{i}.mp4"),
                Path(f"o{i}.part.mp4"),
                1.0,
                session_mod.CutMode.FAST_COPY,
            ),
        )
        for i in range(1, n + 1)
    ]


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_all_saved() -> None:
    run = run_mod.QueueRun(make_jobs(3))
    assert run.current[0] == 1
    assert run.record(Path("a"))[0] == 2
    assert run.record(Path("b"))[0] == 3
    assert run.record(Path("c")) is None
    summary = run.summary()
    assert summary.all_saved
    assert summary.total == 3 and len(summary.saved) == 3


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_a_failure_does_not_stop_the_run() -> None:
    run = run_mod.QueueRun(make_jobs(3))
    assert run.record(Path("a"))[0] == 2
    assert run.record(None)[0] == 3
    assert run.record(Path("c")) is None
    summary = run.summary()
    assert summary.failed == (2,)
    assert not summary.all_saved and not summary.cancelled


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_cancel_skips_the_rest() -> None:
    run = run_mod.QueueRun(make_jobs(3))
    run.record(Path("a"))
    assert run.record(None, cancelled=True) is None
    summary = run.summary()
    assert summary.cancelled and not summary.all_saved
    assert summary.saved == (Path("a"),)
    with pytest.raises(RuntimeError):
        run.record(Path("c"))


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_record_after_the_end_raises() -> None:
    run = run_mod.QueueRun(make_jobs(1))
    assert run.record(Path("a")) is None
    with pytest.raises(RuntimeError):
        run.record(Path("b"))


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_empty_job_list_raises() -> None:
    with pytest.raises(ValueError):
        run_mod.QueueRun([])


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_overall_progress() -> None:
    run = run_mod.QueueRun(make_jobs(4))
    run.record(Path("a"))
    assert run.index == 1 and run.total == 4
    assert run.overall(0.5) == 0.375
    assert run.overall(5.0) == 1.0
