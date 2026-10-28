from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

cache = require("clipper.core.cache", phase=3)
thumbnails = require("clipper.core.ffmpeg.thumbnails", phase=3)
FileIdentity = cache.FileIdentity


@pytest.mark.req("F18")
def test_thumbnail_argv_seeks_one_frame_to_png_on_stdout(tmp_path: Path) -> None:
    ffmpeg, src = tmp_path / "ffmpeg", tmp_path / "zażółć 1.mp4"
    argv = thumbnails.thumbnail_argv(ffmpeg, src, 12.3456, 72)
    assert argv[0] == str(ffmpeg)
    assert argv.index("-ss") < argv.index("-i")
    assert argv[argv.index("-ss") + 1] == "12.346"
    assert argv[argv.index("-i") + 1] == str(src)
    assert argv[argv.index("-frames:v") + 1] == "1"
    assert argv[argv.index("-vf") + 1] == "scale=-2:72"
    assert argv[-1] == "pipe:1"
    assert "-nostdin" in argv


@pytest.mark.req("F18")
def test_cache_key_is_stable_and_sensitive_to_every_input(tmp_path: Path) -> None:
    identity = FileIdentity(str(tmp_path / "a.mp4"), 1000, 123)
    key = thumbnails.cache_key(identity, 5.0, 72)
    assert key == thumbnails.cache_key(identity, 5.0, 72)
    assert key == thumbnails.cache_key(identity, 5.0001, 72)  # compared to the millisecond
    assert key.isalnum() and len(key) >= 16  # safe as a file name
    others = [
        thumbnails.cache_key(identity._replace(path=str(tmp_path / "b.mp4")), 5.0, 72),
        thumbnails.cache_key(identity._replace(size=1001), 5.0, 72),
        thumbnails.cache_key(identity._replace(mtime_ns=124), 5.0, 72),
        thumbnails.cache_key(identity, 5.04, 72),
        thumbnails.cache_key(identity, 5.0, 96),
    ]
    assert key not in others
