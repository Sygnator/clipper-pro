from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.support import media
from tests.support.phase import require

session_mod = require("clipper.core.session", phase=1)
jobs = require("clipper.core.ffmpeg.jobs", phase=1)
runner_mod = require("clipper.core.ffmpeg.runner", phase=1)

CutMode, CutStatus = session_mod.CutMode, runner_mod.CutStatus

pytestmark = [pytest.mark.ffmpeg]


def make_job(
    ffmpeg: Path,
    source: Path,
    start: float,
    end: float,
    *,
    mode=None,
    output=None,
    options=None,
    duration: float = media.DURATION,
):
    s = session_mod.Session()
    s.load(source, session_mod.MediaInfo(duration=duration, container="test", streams=()))
    s.set_range(start, end)
    if mode is not None:
        s.set_mode(mode)
    if output is not None:
        s.set_output(output)
    job = jobs.plan_cut(s, ffmpeg, options) if options else jobs.plan_cut(s, ffmpeg)
    assert isinstance(job, jobs.CutJob), job
    return job


class Run:
    """Runs one job on a fresh CutRunner and records every signal."""

    def __init__(self, qtbot, job, *, cancel_on_first_progress: bool = False) -> None:
        self.runner = runner_mod.CutRunner()
        self.progress: list[float] = []
        self.results: list[Any] = []
        self.runner.progress.connect(self.progress.append)
        self.runner.finished.connect(self.results.append)
        if cancel_on_first_progress:
            self.runner.progress.connect(lambda _: len(self.progress) == 1 and self.runner.cancel())
        with qtbot.waitSignal(self.runner.finished, timeout=120_000):
            self.runner.start(job)
        qtbot.wait(300)  # catch duplicate or late signals

    @property
    def result(self) -> Any:
        assert len(self.results) == 1, f"finished emitted {len(self.results)} times"
        return self.results[0]


# --------------------------------------------------------------------------- success


@pytest.mark.req("F9", "F10", "A2")
@pytest.mark.parametrize("name", ["mp4", "mkv", "webm", "avi"])
def test_fast_cut_succeeds_and_reports_progress(
    qtbot, tools: media.Tools, video, name: str
) -> None:
    src = video(name)
    job = make_job(tools.ffmpeg, src, 3.0, 7.0)
    run = Run(qtbot, job)
    result = run.result
    assert result.status is CutStatus.SUCCEEDED, result.stderr_tail
    assert result.exit_code == 0
    assert result.output == job.final_output
    assert job.final_output.is_file()
    assert not job.temp_output.exists()
    assert run.progress, "no progress reported"
    assert all(0.0 <= p <= 1.0 for p in run.progress)
    assert run.progress[-1] == 1.0
    assert not run.runner.is_running()


@pytest.mark.req("F9")
def test_fast_cut_is_a_stream_copy(qtbot, tools: media.Tools, video) -> None:
    src = video("mkv")
    job = make_job(tools.ffmpeg, src, 2.0, 6.0)
    assert Run(qtbot, job).result.status is CutStatus.SUCCEEDED
    out = media.video_stream(tools, job.final_output)
    original = media.video_stream(tools, src)
    assert out["codec_name"] == original["codec_name"]
    assert (out["width"], out["height"]) == (original["width"], original["height"])


@pytest.mark.req("F8")
def test_output_folder_is_created(qtbot, tools: media.Tools, video, tmp_path: Path) -> None:
    out = tmp_path / "nowy folder" / "głęboko" / "klip.mp4"
    job = make_job(tools.ffmpeg, video("mp4"), 1.0, 3.0, output=out)
    assert Run(qtbot, job).result.status is CutStatus.SUCCEEDED
    assert out.is_file()


@pytest.mark.req("A7", "F2")
def test_unicode_paths_end_to_end(qtbot, tools: media.Tools, video, tmp_path: Path) -> None:
    src = video("mp4", "zażółć gęślą jaźń 1.mp4", folder="folder ze spacją")
    out = tmp_path / "wyjście" / "klip końcowy.mp4"
    job = make_job(tools.ffmpeg, src, 1.0, 4.0, output=out)
    assert Run(qtbot, job).result.status is CutStatus.SUCCEEDED
    assert out.is_file()


@pytest.mark.req("A2", "A5", "F8")
def test_existing_output_is_replaced_only_on_success(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    out = tmp_path / "existing.mp4"
    out.write_bytes(b"OLD")
    job = make_job(tools.ffmpeg, video("mp4"), 1.0, 3.0, output=out)
    assert Run(qtbot, job).result.status is CutStatus.SUCCEEDED
    assert out.read_bytes() != b"OLD"
    assert media.probe_json(tools, out)["format"]["duration"]


# --------------------------------------------------------------------------- failure


@pytest.mark.req("A2", "F12")
def test_failure_keeps_existing_output_and_leaves_no_temp(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    broken = media.truncate_copy(video("mp4"), tmp_path / "broken.mp4")
    out = tmp_path / "existing.mp4"
    out.write_bytes(b"OLD")
    job = make_job(tools.ffmpeg, broken, 1.0, 3.0, output=out)
    result = Run(qtbot, job).result
    assert result.status is CutStatus.FAILED
    assert result.exit_code not in (None, 0)
    assert result.output is None
    assert out.read_bytes() == b"OLD"
    assert not job.temp_output.exists()
    lines = result.stderr_tail.splitlines()
    assert 0 < len(lines) <= 20


@pytest.mark.req("A7", "F12")
def test_stderr_tail_is_utf8(qtbot, tools: media.Tools, video, tmp_path: Path) -> None:
    """Regression for A7: ffmpeg writes UTF-8; the legacy app decoded it as cp1250."""
    broken = media.truncate_copy(video("mp4"), tmp_path / "zażółć gęślą.mp4")
    result = Run(qtbot, make_job(tools.ffmpeg, broken, 1.0, 3.0)).result
    assert result.status is CutStatus.FAILED
    assert "zażółć gęślą.mp4" in result.stderr_tail


@pytest.mark.req("F13", "F12")
def test_missing_ffmpeg_fails_cleanly(qtbot, video, tmp_path: Path) -> None:
    job = make_job(tmp_path / "no" / "ffmpeg.exe", video("mp4"), 1.0, 3.0)
    result = Run(qtbot, job).result
    assert result.status is CutStatus.FAILED
    assert result.exit_code is None
    assert not job.final_output.exists()


@pytest.mark.req("A2", "A5")
def test_failed_run_never_deletes_the_source(qtbot, tools: media.Tools, video) -> None:
    """A job whose temp file is the source (plan_cut refuses it) must not delete it on failure."""
    source = video("mp4", filename="movie.clipper-part.mp4")
    final = source.with_name("movie.mp4")
    temp = jobs.temp_path_for(final)
    assert temp == source
    planned = make_job(tools.ffmpeg, source, 1.0, 3.0, output=source.with_name("other.mp4"))
    job = jobs.CutJob(
        (*planned.argv[:-1], str(temp)), source, final, temp, planned.clip_duration, planned.mode
    )
    result = Run(qtbot, job).result
    assert result.status is CutStatus.FAILED
    assert source.exists()
    assert not final.exists()


def start_and_collect(job) -> tuple[Any, list[Any]]:
    """Start ``job`` without waiting, so a test can check that nothing arrived synchronously."""
    runner = runner_mod.CutRunner()
    results: list[Any] = []
    runner.finished.connect(results.append)
    runner.start(job)
    return runner, results


def wait_for_one(qtbot, results: list[Any]) -> Any:
    qtbot.waitUntil(lambda: len(results) == 1, timeout=10_000)
    qtbot.wait(100)  # catch duplicate signals
    assert len(results) == 1
    return results[0]


@pytest.mark.req("F13", "F12")
def test_failed_start_is_reported_asynchronously(qtbot, video, tmp_path: Path) -> None:
    job = make_job(tmp_path / "no" / "ffmpeg.exe", video("mp4"), 1.0, 3.0)
    _runner, results = start_and_collect(job)
    assert results == []
    result = wait_for_one(qtbot, results)
    assert result.status is CutStatus.FAILED
    assert result.exit_code is None


@pytest.mark.req("F8", "A2")
def test_uncreatable_output_folder_fails_asynchronously(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_bytes(b"a file, not a folder")
    job = make_job(tools.ffmpeg, video("mp4"), 1.0, 3.0, output=blocker / "sub" / "out.mp4")
    _runner, results = start_and_collect(job)
    assert results == []
    result = wait_for_one(qtbot, results)
    assert result.status is CutStatus.FAILED
    assert "Cannot create the output folder" in result.stderr_tail


# ---------------------------------------------------------------------------- cancel


@pytest.mark.req("A1", "A2")
def test_cancel_before_launch_reports_cancelled(qtbot, tools: media.Tools, video) -> None:
    job = make_job(tools.ffmpeg, video("mp4"), 1.0, 3.0)
    runner, results = start_and_collect(job)
    runner.cancel()
    result = wait_for_one(qtbot, results)
    assert result.status is CutStatus.CANCELLED
    assert result.exit_code is None
    assert not job.temp_output.exists()
    assert not job.final_output.exists()


@pytest.mark.slow
@pytest.mark.req("A1", "A2", "F11")
def test_cancel_reports_cancelled_and_leaves_nothing(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    src = video("long")
    before = media.sha256(src)
    out = tmp_path / "existing.mp4"
    out.write_bytes(b"OLD")
    job = make_job(
        tools.ffmpeg, src, 0.0, 60.0, mode=CutMode.ACCURATE, output=out,
        options=jobs.CutOptions(x264_preset="veryslow"), duration=60.0,
    )  # fmt: skip
    run = Run(qtbot, job, cancel_on_first_progress=True)
    result = run.result
    assert result.status is CutStatus.CANCELLED  # not FAILED: no false error (legacy bug A1)
    assert result.output is None
    assert out.read_bytes() == b"OLD"
    assert not job.temp_output.exists()
    assert media.sha256(src) == before
    assert not run.runner.is_running()


@pytest.mark.req("F11")
def test_cancel_when_idle_is_a_no_op(qtbot) -> None:
    runner = runner_mod.CutRunner()
    seen: list[object] = []
    runner.finished.connect(seen.append)
    runner.cancel()
    qtbot.wait(100)
    assert seen == []
    assert not runner.is_running()


@pytest.mark.req("F11")
def test_runner_refuses_a_second_job_while_busy(qtbot, tools: media.Tools, video) -> None:
    src = video("long")
    slow = make_job(tools.ffmpeg, src, 0, 60, mode=CutMode.ACCURATE,
                    options=jobs.CutOptions(x264_preset="veryslow"), duration=60.0)  # fmt: skip
    runner = runner_mod.CutRunner()
    runner.start(slow)
    try:
        assert runner.is_running()
        with pytest.raises(RuntimeError):
            runner.start(slow)
    finally:
        with qtbot.waitSignal(runner.finished, timeout=30_000):
            runner.cancel()


@pytest.mark.req("F11")
def test_runner_is_reusable_after_a_job(qtbot, tools: media.Tools, video) -> None:
    src = video("mp4")
    runner = runner_mod.CutRunner()
    for start in (1.0, 4.0):
        job = make_job(tools.ffmpeg, src, start, start + 2, output=src.with_name(f"out{start}.mp4"))
        with qtbot.waitSignal(runner.finished, timeout=60_000) as blocker:
            runner.start(job)
        assert blocker.args[0].status is CutStatus.SUCCEEDED


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_queue_runs_two_overlapping_cuts_into_a_subfolder(qtbot, tools: media.Tools, video) -> None:
    queue_run = require("clipper.core.queue_run", phase=6)
    src = video("mp4")
    s = session_mod.Session()
    s.load(src, session_mod.MediaInfo(duration=media.DURATION, container="test", streams=()))
    for start, end in ((0.0, 1.0), (0.5, 1.5)):
        s.set_range(start, end)
        s.add_queued_cut()
    plan = jobs.plan_queue(s, tools.ffmpeg, subfolder="out_clips")
    assert isinstance(plan, jobs.QueuePlan)

    run = queue_run.QueueRun(plan.jobs)
    runner = runner_mod.CutRunner()
    nxt = run.current
    while nxt is not None:
        with qtbot.waitSignal(runner.finished, timeout=60_000) as blocker:
            runner.start(nxt[1])
        result = blocker.args[0]
        assert result.status is CutStatus.SUCCEEDED, result.stderr_tail
        nxt = run.record(result.output)

    out = src.parent / "out_clips"
    assert sorted(p.name for p in out.iterdir()) == [f"clip_01_{src.name}", f"clip_02_{src.name}"]
    assert run.summary().all_saved
    assert not list(out.glob("*.clipper-part*"))
