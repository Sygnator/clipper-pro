from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

selftest = require("clipper.selftest", phase=1)
readiness = require("clipper.core.ffmpeg.readiness", phase=1)
locate_mod = require("clipper.core.ffmpeg.locate", phase=1)
process_mod = require("clipper.core.ffmpeg.process", phase=1)

Located, FfmpegTools = locate_mod.Located, locate_mod.FfmpegTools
Completed = process_mod.Completed

LOCATED = Located(FfmpegTools(Path("/x/ffmpeg"), Path("/x/ffprobe")), ("A", "B"))


def checking_with(code: int, stdout: str):
    def fake_run(argv):
        return Completed(code, stdout.encode(), b"boom")

    return lambda located: readiness.check(located, run=fake_run)


# Every test takes qapp: selftest.run creates a bare QCoreApplication when none exists, and
# if that happened first, the UI tests that follow could not get a QApplication.


@pytest.mark.req("F24", "F14")
def test_self_test_refuses_an_ffmpeg_the_app_refuses(qapp) -> None:
    lines: list[str] = []
    check = checking_with(0, "ffmpeg version 5.1.2 Copyright (c) 2000-2022\n")
    assert selftest.run(LOCATED, lines.append, check=check) == 1
    fails = [line for line in lines if line.startswith("FAIL:")]
    assert len(fails) == 1
    assert "6.0 or newer" in fails[0]
    assert not any(line.startswith("ffmpeg:") for line in lines)  # it ran nothing


@pytest.mark.req("F24")
def test_self_test_reports_an_ffmpeg_that_does_not_run(qapp) -> None:
    lines: list[str] = []
    assert selftest.run(LOCATED, lines.append, check=checking_with(1, "")) == 1
    assert any(line.startswith("FAIL:") and "does not run" in line for line in lines)


@pytest.mark.req("F24", "A10")
def test_self_test_lists_the_places_searched(qapp) -> None:
    lines: list[str] = []
    assert selftest.run(Located(None, ("A", "PATH")), lines.append) == 1
    assert lines == ["FAIL: ffmpeg/ffprobe not found. Searched:", "  A", "  PATH"]
