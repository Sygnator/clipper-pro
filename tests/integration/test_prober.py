"""The Prober adapter that MainWindow uses: ``prober(path, on_success, on_failure)``."""

from __future__ import annotations

import gc
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.support import media
from tests.support.phase import require

probe = require("clipper.core.ffmpeg.probe", phase=2)

pytestmark = [pytest.mark.ffmpeg]


def ask(qtbot, prober, path: Path) -> tuple[list[Any], list[Any]]:
    ok: list[Any] = []
    failed: list[Any] = []
    prober(path, ok.append, failed.append)
    assert ok == [] and failed == []  # answers arrive later, from the event loop
    qtbot.waitUntil(lambda: bool(ok or failed), timeout=30_000)
    return ok, failed


@pytest.mark.req("A9", "F4")
def test_prober_delivers_media_info(qtbot, tools: media.Tools, video) -> None:
    ok, failed = ask(qtbot, probe.Prober(tools.ffprobe), video("mkv"))
    assert failed == []
    assert ok[0].duration == pytest.approx(media.DURATION, abs=0.1)


@pytest.mark.req("A9", "F12")
def test_prober_reports_a_broken_file(qtbot, tools: media.Tools, video, tmp_path: Path) -> None:
    broken = media.truncate_copy(video("mp4"), tmp_path / "broken.mp4")
    ok, failed = ask(qtbot, probe.Prober(tools.ffprobe), broken)
    assert ok == []
    assert isinstance(failed[0], probe.ProbeError)
    assert failed[0].stderr.strip()


@pytest.mark.req("F13", "A9")
def test_prober_without_ffprobe_fails_asynchronously(qtbot, tmp_path: Path) -> None:
    ok, failed = ask(qtbot, probe.Prober(None), tmp_path / "film.mp4")
    assert ok == []
    assert isinstance(failed[0], probe.ProbeError)


@pytest.mark.req("A9")
def test_prober_handles_overlapping_requests(qtbot, tools: media.Tools, video) -> None:
    prober = probe.Prober(tools.ffprobe)
    answers: list[Any] = []
    for name in ("mp4", "webm"):
        prober(video(name), answers.append, answers.append)
    qtbot.waitUntil(lambda: len(answers) == 2, timeout=30_000)
    assert all(not isinstance(a, probe.ProbeError) for a in answers)


@pytest.mark.req("A9", "F4")
@pytest.mark.parametrize(
    "kind", ["Prober", pytest.param("KeyframeProber", marks=pytest.mark.phase(3))]
)
def test_a_prober_nobody_holds_still_answers(qtbot, tools: media.Tools, video, kind: str) -> None:
    """A prober with no parent and no reference must live until its probe reports."""
    answers: list[Any] = []
    getattr(probe, kind)(tools.ffprobe)(video("mp4"), answers.append, answers.append)
    gc.collect()
    qtbot.waitUntil(lambda: bool(answers), timeout=30_000)
    qtbot.wait(100)  # catch a second answer
    assert len(answers) == 1
    assert not isinstance(answers[0], probe.ProbeError)


# ------------------------------------------------------------------------- keyframes


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_keyframe_prober_scans_in_the_background_then_uses_the_cache(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    src = video("mp4")
    first = probe.KeyframeProber(tools.ffprobe, tmp_path / "cache")
    ok, failed = ask(qtbot, first, src)
    assert failed == []
    assert list(ok[0]) == pytest.approx([0.0, 2.0, 4.0, 6.0, 8.0], abs=0.002)
    assert first.scans_started == 1

    second = probe.KeyframeProber(tools.ffprobe, tmp_path / "cache")  # e.g. after a restart
    ok2, _ = ask(qtbot, second, src)
    assert second.scans_started == 0
    assert ok2[0] == ok[0]


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_a_new_keyframe_request_cancels_the_previous_one(qtbot, tools: media.Tools, video) -> None:
    prober = probe.KeyframeProber(tools.ffprobe)
    answers: list[tuple[str, Any]] = []
    prober(video("mp4"), lambda k: answers.append(("mp4", k)), answers.append)
    prober(video("mkv"), lambda k: answers.append(("mkv", k)), answers.append)
    qtbot.waitUntil(lambda: bool(answers), timeout=30_000)
    qtbot.wait(500)  # the cancelled scan must stay silent
    assert [name for name, _ in answers] == ["mkv"]


@pytest.mark.phase(3)
@pytest.mark.req("F13", "F18")
def test_keyframe_prober_without_ffprobe_fails_asynchronously(qtbot, tmp_path: Path) -> None:
    ok, failed = ask(qtbot, probe.KeyframeProber(None), tmp_path / "film.mp4")
    assert ok == []
    assert isinstance(failed[0], probe.ProbeError)


@pytest.mark.req("A9", "F13")
def test_prober_with_a_missing_binary_fails_asynchronously(qtbot, video, tmp_path: Path) -> None:
    ok, failed = ask(qtbot, probe.Prober(tmp_path / "nope" / "ffprobe.exe"), video("mp4"))
    qtbot.wait(100)  # catch a second answer
    assert ok == []
    assert len(failed) == 1 and isinstance(failed[0], probe.ProbeError)


@pytest.mark.req("A9")
@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell script as a fake ffprobe")
def test_prober_times_out(qtbot, tmp_path: Path) -> None:
    fake = tmp_path / "ffprobe"
    fake.write_text("#!/bin/sh\nexec sleep 30\n")  # exec: the kill reaches sleep itself
    fake.chmod(0o755)
    ok, failed = ask(qtbot, probe.Prober(fake, timeout_s=0.5), tmp_path / "x.mp4")
    qtbot.wait(100)  # catch a second answer
    assert ok == []
    assert len(failed) == 1
    assert "timed out" in str(failed[0])


@pytest.mark.req("A9")
def test_prober_kills_a_probe_that_outlives_its_timeout(qtbot, tools: media.Tools, video) -> None:
    """Runs everywhere: a real ffprobe can't answer within 1 ms of being started."""
    ok, failed = ask(qtbot, probe.Prober(tools.ffprobe, timeout_s=0.001), video("mp4"))
    qtbot.wait(100)  # catch a second answer
    assert ok == []
    assert len(failed) == 1
    assert "timed out" in str(failed[0])


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_a_cancelled_keyframe_scan_stays_silent_and_the_next_one_works(
    qtbot, tools: media.Tools, video
) -> None:
    prober = probe.KeyframeProber(tools.ffprobe)
    answers: list[Any] = []
    prober(video("webm"), answers.append, answers.append)
    prober.cancel()
    qtbot.wait(1_000)
    assert answers == []
    ok, failed = ask(qtbot, prober, video("webm"))
    assert failed == []
    assert list(ok[0]) == pytest.approx([0.0, 2.0, 4.0, 6.0, 8.0], abs=0.002)


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_keyframe_prober_times_out(qtbot, tools: media.Tools, video) -> None:
    ok, failed = ask(qtbot, probe.KeyframeProber(tools.ffprobe, timeout_s=0.001), video("mp4"))
    qtbot.wait(100)  # catch a second answer
    assert ok == []
    assert len(failed) == 1
    assert "timed out" in str(failed[0])
