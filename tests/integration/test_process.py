"""The FfmpegProcess lifecycle: one Outcome, always from the event loop, then self-disposal."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QObject

from tests.support import media
from tests.support.phase import require

process_mod = require("clipper.core.ffmpeg.process", phase=1)
Ending = process_mod.Ending

pytestmark = [pytest.mark.ffmpeg]


def collect(process: Any) -> list[Any]:
    outcomes: list[Any] = []
    process.finished.connect(outcomes.append)
    return outcomes


def wait_for_one(qtbot, outcomes: list[Any]) -> Any:
    """Wait for the outcome, then give a duplicate time to show up."""
    qtbot.waitUntil(lambda: len(outcomes) == 1, timeout=10_000)
    qtbot.wait(100)
    assert len(outcomes) == 1
    return outcomes[0]


def long_run(ffmpeg: Path) -> list[str]:
    """A program that runs for about 60 s, writes -progress to stdout, needs no input."""
    return [
        str(ffmpeg), "-hide_banner", "-nostdin", "-re",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=8000", "-t", "60",
        "-progress", "pipe:1", "-f", "null", "-",
    ]  # fmt: skip


def missing_binary(tmp_path: Path) -> str:
    return str(tmp_path / "no" / "ffmpeg.exe")


@pytest.mark.req("A7")
def test_a_run_delivers_its_exit_code_and_stdout(qtbot, tools: media.Tools) -> None:
    process = process_mod.FfmpegProcess([str(tools.ffmpeg), "-hide_banner", "-version"])
    outcomes = collect(process)
    chunks: list[bytes] = []
    process.stdout.connect(chunks.append)
    process.start()
    outcome = wait_for_one(qtbot, outcomes)
    assert outcome.ending is Ending.EXITED
    assert outcome.exit_code == 0
    assert outcome.succeeded
    assert outcome.stdout.startswith(b"ffmpeg version")
    assert b"".join(chunks) == outcome.stdout


@pytest.mark.phase(6)
@pytest.mark.req("F32")
def test_stdout_is_not_kept_when_asked_not_to(qtbot, tools: media.Tools) -> None:
    process = process_mod.FfmpegProcess(
        [str(tools.ffmpeg), "-hide_banner", "-version"], keep_stdout=False
    )
    outcomes = collect(process)
    chunks: list[bytes] = []
    process.stdout.connect(chunks.append)
    process.start()
    outcome = wait_for_one(qtbot, outcomes)
    assert b"".join(chunks).startswith(b"ffmpeg version")
    assert outcome.succeeded
    assert outcome.stdout == b""


@pytest.mark.req("F12", "A7")
def test_a_failing_run_keeps_the_stderr_tail_as_utf8(
    qtbot, tools: media.Tools, tmp_path: Path
) -> None:
    argv = [str(tools.ffmpeg), "-hide_banner", "-nostdin", "-i", str(tmp_path / "zażółć.mp4")]
    process = process_mod.FfmpegProcess(argv)
    outcomes = collect(process)
    process.start()
    outcome = wait_for_one(qtbot, outcomes)
    assert outcome.ending is Ending.EXITED
    assert outcome.exit_code not in (None, 0)
    assert not outcome.succeeded
    assert "zażółć.mp4" in outcome.stderr
    assert len(outcome.stderr.splitlines()) <= 20


@pytest.mark.req("F13")
def test_a_missing_binary_fails_to_start_from_the_event_loop(qtbot, tmp_path: Path) -> None:
    process = process_mod.FfmpegProcess([missing_binary(tmp_path)])
    outcomes = collect(process)
    process.start()
    assert outcomes == []
    outcome = wait_for_one(qtbot, outcomes)
    assert outcome.ending is Ending.FAILED_TO_START
    assert outcome.exit_code is None
    assert outcome.stderr.strip()


@pytest.mark.req("F11", "A1")
def test_cancel_while_running(qtbot, tools: media.Tools) -> None:
    process = process_mod.FfmpegProcess(long_run(tools.ffmpeg))
    outcomes = collect(process)
    cancelled = False

    def on_stdout(_chunk: bytes) -> None:
        nonlocal cancelled
        if not cancelled:
            cancelled = True
            process.cancel()

    process.stdout.connect(on_stdout)
    process.start()
    outcome = wait_for_one(qtbot, outcomes)
    assert outcome.ending is Ending.CANCELLED
    assert outcome.exit_code is None


@pytest.mark.req("F11", "A1")
def test_cancel_before_the_launch(qtbot, tmp_path: Path) -> None:
    process = process_mod.FfmpegProcess([missing_binary(tmp_path)])
    outcomes = collect(process)
    process.start()
    process.cancel()
    assert outcomes == []
    outcome = wait_for_one(qtbot, outcomes)
    assert outcome.ending is Ending.CANCELLED


@pytest.mark.req("F11")
def test_cancel_without_start(qtbot, tmp_path: Path) -> None:
    process = process_mod.FfmpegProcess([missing_binary(tmp_path)])
    outcomes = collect(process)
    process.cancel()
    assert outcomes == []
    outcome = wait_for_one(qtbot, outcomes)
    # Not FAILED_TO_START: that would mean the program was launched.
    assert outcome.ending is Ending.CANCELLED


@pytest.mark.req("F11")
def test_cancel_after_the_outcome_does_nothing(qtbot, tools: media.Tools) -> None:
    process = process_mod.FfmpegProcess([str(tools.ffmpeg), "-hide_banner", "-version"])
    outcomes = collect(process)
    process.start()
    wait_for_one(qtbot, outcomes)
    qtbot.wait(200)  # the object has been deleted by now
    process.cancel()
    process.cancel()
    qtbot.wait(100)
    assert len(outcomes) == 1


@pytest.mark.req("F11")
def test_start_twice_raises(qtbot, tools: media.Tools) -> None:
    process = process_mod.FfmpegProcess(long_run(tools.ffmpeg))
    outcomes = collect(process)
    process.start()
    with pytest.raises(RuntimeError):
        process.start()
    process.cancel()
    wait_for_one(qtbot, outcomes)


@pytest.mark.req("A9")
def test_a_run_that_outlives_its_timeout_is_killed(qtbot, tools: media.Tools) -> None:
    process = process_mod.FfmpegProcess(long_run(tools.ffmpeg), timeout_s=0.5)
    outcomes = collect(process)
    process.start()
    outcome = wait_for_one(qtbot, outcomes)
    assert outcome.ending is Ending.TIMED_OUT
    assert outcome.exit_code is None


@pytest.mark.req("A7")
def test_it_disposes_of_itself_after_the_outcome(qtbot, tools: media.Tools) -> None:
    parent = QObject()
    process = process_mod.FfmpegProcess([str(tools.ffmpeg), "-hide_banner", "-version"], parent)
    outcomes = collect(process)
    destroyed: list[Any] = []
    process.destroyed.connect(lambda *_: destroyed.append(True))
    process.start()
    wait_for_one(qtbot, outcomes)
    qtbot.waitUntil(lambda: bool(destroyed), timeout=5_000)


@pytest.mark.req("A7")
def test_the_parent_can_go_away_inside_a_finished_handler(qtbot, tools: media.Tools) -> None:
    holder = [QObject()]
    outcomes: list[Any] = []
    process = process_mod.FfmpegProcess([str(tools.ffmpeg), "-hide_banner", "-version"], holder[0])

    def on_finished(outcome: Any) -> None:
        outcomes.append(outcome)
        holder.clear()  # drops the parent's last reference while the child is reporting

    process.finished.connect(on_finished)
    process.start()
    qtbot.waitUntil(lambda: bool(outcomes), timeout=10_000)
    qtbot.wait(300)  # deferred deletes run here; a double delete aborts the interpreter
    assert outcomes[0].succeeded
