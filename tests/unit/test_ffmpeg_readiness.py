from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

readiness = require("clipper.core.ffmpeg.readiness", phase=1)
locate_mod = require("clipper.core.ffmpeg.locate", phase=1)
process_mod = require("clipper.core.ffmpeg.process", phase=1)

Located, FfmpegTools = locate_mod.Located, locate_mod.FfmpegTools
Completed = process_mod.Completed
FfmpegState = readiness.FfmpegState

FFMPEG = Path("/x/ffmpeg")
LOCATED = Located(FfmpegTools(FFMPEG, Path("/x/ffprobe")), ("A", "B"))


class FakeRun:
    """Stands in for ``run_sync``: records the argv it gets, returns a canned result."""

    def __init__(self, code: int | None, stdout: str = "") -> None:
        self.code = code
        self.stdout = stdout
        self.calls: list[list[str]] = []

    def __call__(self, argv):
        self.calls.append(list(argv))
        return Completed(self.code, self.stdout.encode(), b"boom")


@pytest.mark.req("F13", "A10")
def test_nothing_located_is_not_found() -> None:
    run = FakeRun(0)
    result = readiness.check(Located(None, ("A", "PATH")), run)
    assert result.state is FfmpegState.NOT_FOUND
    assert result.searched == ("A", "PATH")
    assert result.tools is None
    assert result.ffmpeg is None
    assert run.calls == []


@pytest.mark.req("F14")
def test_ffmpeg_that_fails_is_does_not_run() -> None:
    result = readiness.check(LOCATED, FakeRun(1))
    assert result.state is FfmpegState.DOES_NOT_RUN
    assert result.ffmpeg == FFMPEG
    assert result.tools is None
    assert result.about_label is None


@pytest.mark.req("F14")
def test_ffmpeg_that_cannot_start_is_does_not_run() -> None:
    assert readiness.check(LOCATED, FakeRun(None)).state is FfmpegState.DOES_NOT_RUN


@pytest.mark.req("F14")
def test_old_ffmpeg_is_unsupported() -> None:
    run = FakeRun(0, "ffmpeg version 5.1.2 Copyright (c) 2000-2022\n")
    result = readiness.check(LOCATED, run)
    assert result.state is FfmpegState.UNSUPPORTED
    assert result.tools is None
    assert result.version == (5, 1)
    assert result.version_text == "5.1"
    assert result.about_label == "5.1.2 (unsupported)"


@pytest.mark.req("F14")
def test_supported_ffmpeg_is_ready() -> None:
    run = FakeRun(0, "ffmpeg version n8.1.3-23-g5c4f5744cd Copyright (c) 2000-2026\n")
    result = readiness.check(LOCATED, run)
    assert result.state is FfmpegState.READY
    assert result.tools == LOCATED.tools
    assert result.version == (8, 1)
    assert result.about_label == "n8.1.3-23-g5c4f5744cd"


@pytest.mark.req("F14")
def test_unnumbered_build_is_given_the_benefit_of_the_doubt() -> None:
    run = FakeRun(0, "ffmpeg version N-118000-g1234abcd Copyright (c) 2000-2025\n")
    result = readiness.check(LOCATED, run)
    assert result.state is FfmpegState.READY
    assert result.version is None


@pytest.mark.req("F14")
def test_check_runs_ffmpeg_version_once() -> None:
    run = FakeRun(0, "ffmpeg version 7.0 Copyright (c) 2000-2024\n")
    readiness.check(LOCATED, run)
    assert run.calls == [[str(FFMPEG), "-version"]]
