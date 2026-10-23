"""The Prober adapter that MainWindow uses: ``prober(path, on_success, on_failure)``."""

from __future__ import annotations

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
