from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

readiness = require("clipper.core.ffmpeg.readiness", phase=1)
locate_mod = require("clipper.core.ffmpeg.locate", phase=1)
process_mod = require("clipper.core.ffmpeg.process", phase=1)

Located, FfmpegTools = locate_mod.Located, locate_mod.FfmpegTools
Completed = process_mod.Completed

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
    assert result == readiness.NotFound(("A", "PATH"))
    assert readiness.usable_tools(result) is None
    assert run.calls == []


@pytest.mark.req("F14")
def test_ffmpeg_that_fails_does_not_run() -> None:
    result = readiness.check(LOCATED, FakeRun(1))
    assert result == readiness.DoesNotRun(FFMPEG)
    assert readiness.usable_tools(result) is None


@pytest.mark.req("F14")
def test_ffmpeg_that_cannot_start_does_not_run() -> None:
    assert readiness.check(LOCATED, FakeRun(None)) == readiness.DoesNotRun(FFMPEG)


@pytest.mark.req("F14")
def test_old_ffmpeg_is_unsupported() -> None:
    run = FakeRun(0, "ffmpeg version 5.1.2 Copyright (c) 2000-2022\n")
    result = readiness.check(LOCATED, run)
    assert result == readiness.Unsupported(FFMPEG, (5, 1), "5.1.2")
    assert result.version_text == "5.1"
    assert readiness.usable_tools(result) is None


@pytest.mark.req("F14")
def test_supported_ffmpeg_is_ready() -> None:
    run = FakeRun(0, "ffmpeg version n8.1.3-23-g5c4f5744cd Copyright (c) 2000-2026\n")
    result = readiness.check(LOCATED, run)
    assert result == readiness.Ready(LOCATED.tools, (8, 1), "n8.1.3-23-g5c4f5744cd")
    assert readiness.usable_tools(result) == LOCATED.tools


@pytest.mark.req("F14")
def test_git_build_is_given_the_benefit_of_the_doubt() -> None:
    run = FakeRun(0, "ffmpeg version N-118000-g1234abcd Copyright (c) 2000-2025\n")
    result = readiness.check(LOCATED, run)
    assert result == readiness.Ready(LOCATED.tools, None, "N-118000-g1234abcd")


@pytest.mark.req("F14")
def test_check_runs_ffmpeg_version_once() -> None:
    run = FakeRun(0, "ffmpeg version 7.0 Copyright (c) 2000-2024\n")
    readiness.check(LOCATED, run)
    assert run.calls == [[str(FFMPEG), "-version"]]
