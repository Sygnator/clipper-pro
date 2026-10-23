from __future__ import annotations

import sys

import pytest

from tests.support import media
from tests.support.phase import require

probe = require("clipper.core.ffmpeg.probe", phase=1)

pytestmark = [pytest.mark.ffmpeg]

CODECS = {"mp4": "h264", "mkv": "hevc", "webm": "vp9", "avi": "mpeg4"}


@pytest.mark.req("F4")
@pytest.mark.parametrize(("name", "codec"), CODECS.items())
def test_probe_sync_reads_each_container(
    qapp, tools: media.Tools, video, name: str, codec: str
) -> None:
    info = probe.probe_sync(tools.ffprobe, video(name))
    assert info.duration == pytest.approx(media.DURATION, abs=0.1)
    assert info.video.codec == codec
    assert info.video.fps == pytest.approx(media.FPS)
    assert (info.video.width, info.video.height) == media.SIZE


@pytest.mark.req("F2", "F4", "A7")
def test_probe_unicode_path_with_spaces(qapp, tools: media.Tools, video) -> None:
    path = video("mp4", "zażółć gęślą jaźń 1.mp4", folder="folder ze spacją")
    assert probe.probe_sync(tools.ffprobe, path).duration == pytest.approx(media.DURATION, abs=0.1)


@pytest.mark.req("F4", "A9")
def test_probe_broken_file_raises_with_stderr(qapp, tools: media.Tools, video, tmp_path) -> None:
    broken = media.truncate_copy(video("mp4"), tmp_path / "zepsuty plik.mp4")
    with pytest.raises(probe.ProbeError) as caught:
        probe.probe_sync(tools.ffprobe, broken)
    assert caught.value.stderr.strip()  # legacy app dropped ffprobe's stderr
    assert "zepsuty plik.mp4" in caught.value.stderr  # decoded as UTF-8, not cp1250


@pytest.mark.req("F3", "F4")
def test_probe_missing_file_raises(qapp, tools: media.Tools, tmp_path) -> None:
    with pytest.raises(probe.ProbeError):
        probe.probe_sync(tools.ffprobe, tmp_path / "missing.mp4")


@pytest.mark.req("F13", "F4")
def test_probe_with_missing_ffprobe_raises_probe_error(qapp, tmp_path, video) -> None:
    with pytest.raises(probe.ProbeError):
        probe.probe_sync(tmp_path / "no-such-ffprobe.exe", video("mp4"))


@pytest.mark.req("A9", "F4")
def test_start_probe_is_asynchronous(qtbot, tools: media.Tools, video) -> None:
    """The probe must not block the UI thread: start_probe returns before the answer."""
    results: list[object] = []
    job = probe.start_probe(tools.ffprobe, video("mp4"))
    job.succeeded.connect(results.append)
    job.failed.connect(results.append)
    assert results == []  # nothing delivered synchronously
    with qtbot.waitSignal(job.succeeded, timeout=30_000) as blocker:
        pass
    info = blocker.args[0]
    assert info.duration == pytest.approx(media.DURATION, abs=0.1)


@pytest.mark.req("A9", "F4")
def test_start_probe_reports_failure_by_signal(qtbot, tools: media.Tools, video, tmp_path) -> None:
    broken = media.truncate_copy(video("mp4"), tmp_path / "broken.mp4")
    job = probe.start_probe(tools.ffprobe, broken)
    with qtbot.waitSignal(job.failed, timeout=30_000) as blocker:
        pass
    error = blocker.args[0]
    assert isinstance(error, probe.ProbeError)
    assert error.stderr.strip()


@pytest.mark.req("A9", "F13")
def test_start_probe_with_missing_binary_fails_by_signal(qtbot, tmp_path, video) -> None:
    job = probe.start_probe(tmp_path / "nope" / "ffprobe.exe", video("mp4"))
    with qtbot.waitSignal(job.failed, timeout=10_000):
        pass


@pytest.mark.req("A9")
@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell script as a fake ffprobe")
def test_start_probe_times_out(qtbot, tmp_path) -> None:
    fake = tmp_path / "ffprobe"
    fake.write_text("#!/bin/sh\nexec sleep 30\n")  # exec: the kill reaches sleep itself
    fake.chmod(0o755)
    ok: list[object] = []
    failed: list[object] = []
    job = probe.start_probe(fake, tmp_path / "x.mp4", timeout_s=0.5)
    job.succeeded.connect(ok.append)
    job.failed.connect(failed.append)
    qtbot.waitUntil(lambda: bool(failed or ok), timeout=10_000)
    qtbot.wait(100)  # catch a second signal
    assert ok == []
    assert len(failed) == 1
    assert isinstance(failed[0], probe.ProbeError)
    assert "timed out" in str(failed[0])


@pytest.mark.req("A9")
def test_start_probe_kills_a_probe_that_outlives_its_timeout(
    qtbot, tools: media.Tools, video
) -> None:
    """Runs everywhere: a real ffprobe can't answer within 1 ms of being started."""
    ok: list[object] = []
    failed: list[object] = []
    job = probe.start_probe(tools.ffprobe, video("mp4"), timeout_s=0.001)
    job.succeeded.connect(ok.append)
    job.failed.connect(failed.append)
    qtbot.waitUntil(lambda: bool(failed or ok), timeout=10_000)
    qtbot.wait(100)  # catch a second signal
    assert ok == []
    assert len(failed) == 1
    assert "timed out" in str(failed[0])


@pytest.mark.phase(3)
@pytest.mark.req("F18")
@pytest.mark.parametrize("name", ["mp4", "mkv", "webm", "avi"])
def test_keyframes_match_decoded_keyframes(qapp, tools: media.Tools, video, name: str) -> None:
    path = video(name)
    found = probe.probe_keyframes_sync(tools.ffprobe, path)
    assert list(found) == pytest.approx(media.keyframes_by_decoding(tools, path), abs=0.002)
    assert len(found) == round(media.DURATION * media.FPS / media.GOP)


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_keyframe_job_is_asynchronous_and_cancellable(qtbot, tools: media.Tools, video) -> None:
    results: list[object] = []
    job = probe.start_keyframes(tools.ffprobe, video("webm"))
    job.succeeded.connect(results.append)
    job.failed.connect(results.append)
    assert results == []  # nothing delivered synchronously
    qtbot.waitUntil(lambda: bool(results), timeout=30_000)
    assert results[0] == pytest.approx((0.0, 2.0, 4.0, 6.0, 8.0), abs=0.002)

    cancelled: list[object] = []
    job = probe.start_keyframes(tools.ffprobe, video("webm"))
    job.succeeded.connect(cancelled.append)
    job.failed.connect(cancelled.append)
    job.cancel()
    qtbot.wait(1_000)
    assert cancelled == []
