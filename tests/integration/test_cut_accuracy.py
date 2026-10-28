"""What the user actually gets: which source frame a clip starts on, and how long it is.

The oracle (tests/support/media.matching_source_time) compares decoded frames, so it
checks the clip itself rather than the command line that produced it.
"""

from __future__ import annotations

import pytest

from tests.support import media
from tests.support.phase import require

session_mod = require("clipper.core.session", phase=1)
jobs = require("clipper.core.ffmpeg.jobs", phase=1)
runner_mod = require("clipper.core.ffmpeg.runner", phase=1)
probe = require("clipper.core.ffmpeg.probe", phase=1)

pytestmark = [pytest.mark.ffmpeg]
ONE_FRAME = 1 / media.FPS


def cut(qtbot, tools, source, start, end, mode, output):
    s = session_mod.Session()
    s.load(source, probe.probe_sync(tools.ffprobe, source))
    s.set_range(start, end)
    s.set_mode(mode)
    s.set_output(output)
    job = jobs.plan_cut(s, tools.ffmpeg)
    runner = runner_mod.CutRunner()
    with qtbot.waitSignal(runner.finished, timeout=120_000) as blocker:
        runner.start(job)
    result = blocker.args[0]
    assert result.status is runner_mod.CutStatus.SUCCEEDED, result.stderr_tail
    return job.final_output


@pytest.mark.req("F15")
@pytest.mark.parametrize("name", ["mp4", "mkv", "webm", "avi"])
@pytest.mark.parametrize("start", [3.0, 4.52])
def test_accurate_cut_starts_on_the_requested_frame(
    qtbot, tools, video, tmp_path, name: str, start: float
) -> None:
    src = video(name)
    out = cut(
        qtbot,
        tools,
        src,
        start,
        start + 3.0,
        session_mod.CutMode.ACCURATE,
        tmp_path / f"acc.{name}",
    )
    assert media.matching_source_time(tools, out, src, around=start) == pytest.approx(
        start, abs=ONE_FRAME / 2
    )


@pytest.mark.req("F15")
@pytest.mark.parametrize("name", ["mp4", "webm"])
def test_accurate_cut_has_the_requested_length(qtbot, tools, video, tmp_path, name: str) -> None:
    src = video(name)
    out = cut(qtbot, tools, src, 2.2, 6.2, session_mod.CutMode.ACCURATE, tmp_path / f"len.{name}")
    assert abs(media.count_video_frames(tools, out) - 4.0 * media.FPS) <= 1


@pytest.mark.req("F15")
def test_accurate_cut_of_odd_sized_video(qtbot, tools, video, tmp_path) -> None:
    src = video("odd")
    source_stream = media.video_stream(tools, src)
    assert (source_stream["width"], source_stream["height"]) == (161, 121)
    out = cut(qtbot, tools, src, 1.0, 2.0, session_mod.CutMode.ACCURATE, tmp_path / "odd.mp4")
    stream = media.video_stream(tools, out)
    assert (stream["width"], stream["height"]) == (160, 120)


@pytest.mark.req("F9", "A11")
@pytest.mark.parametrize("name", ["mp4", "mkv", "webm", "avi"])
def test_fast_cut_starts_on_the_keyframe_at_or_before_the_in_point(
    qtbot, tools, video, tmp_path, name: str
) -> None:
    """Documents the -c copy trade-off: the clip starts on the previous keyframe."""
    src = video(name)
    start = 3.0
    keyframes = media.keyframes_by_decoding(tools, src)
    expected = max(k for k in keyframes if k <= start + 1e-6)
    out = cut(
        qtbot, tools, src, start, 7.0, session_mod.CutMode.FAST_COPY, tmp_path / f"copy.{name}"
    )
    assert media.matching_source_time(tools, out, src, around=expected) == pytest.approx(
        expected, abs=ONE_FRAME / 2
    )


@pytest.mark.phase(3)
@pytest.mark.req("A11", "F18")
@pytest.mark.parametrize("name", ["mp4", "mkv", "webm", "avi"])
def test_effective_start_shown_matches_the_fast_cut_output(
    qtbot, tools, video, tmp_path, name: str
) -> None:
    src = video(name)
    s = session_mod.Session()
    info = probe.probe_sync(tools.ffprobe, src)
    keyframes = probe.probe_keyframes_sync(tools.ffprobe, src)
    s.load(src, session_mod.MediaInfo(info.duration, info.container, info.streams, keyframes))
    s.set_range(5.0, 8.0)
    predicted = s.effective_start
    assert predicted is not None
    out = cut(qtbot, tools, src, 5.0, 8.0, session_mod.CutMode.FAST_COPY, tmp_path / f"eff.{name}")
    assert media.matching_source_time(tools, out, src, around=predicted) == pytest.approx(
        predicted, abs=ONE_FRAME
    )
