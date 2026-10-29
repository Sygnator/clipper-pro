from __future__ import annotations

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


@pytest.mark.phase(3)
@pytest.mark.req("F18")
@pytest.mark.parametrize("name", ["mp4", "mkv", "webm", "avi"])
def test_keyframes_match_decoded_keyframes(qapp, tools: media.Tools, video, name: str) -> None:
    path = video(name)
    found = probe.probe_keyframes_sync(tools.ffprobe, path)
    assert list(found) == pytest.approx(media.keyframes_by_decoding(tools, path), abs=0.002)
    assert len(found) == round(media.DURATION * media.FPS / media.GOP)
