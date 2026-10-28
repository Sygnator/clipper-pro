from __future__ import annotations

import weakref
from pathlib import Path
from typing import Any

import pytest

from tests.support import media
from tests.support.phase import require

thumbnails = require("clipper.core.ffmpeg.thumbnails", phase=3)

pytestmark = [pytest.mark.ffmpeg]


def collect(service) -> list[tuple[float, Any]]:
    got: list[tuple[float, Any]] = []
    service.thumbnail_ready.connect(lambda t, image: got.append((t, image)))
    return got


@pytest.mark.req("F18")
def test_thumbnail_has_requested_height_and_aspect(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    service = thumbnails.ThumbnailService(tools.ffmpeg, tmp_path / "cache")
    got = collect(service)
    service.request(video("mp4"), 5.0, 72)
    qtbot.waitUntil(lambda: len(got) == 1, timeout=30_000)
    t, image = got[0]
    assert t == 5.0
    assert not image.isNull()
    assert image.height() == 72
    assert image.width() == 96  # 320x240 scaled to height 72


@pytest.mark.req("F18")
def test_second_request_is_served_from_disk_cache(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    src = video("mp4")
    first = thumbnails.ThumbnailService(tools.ffmpeg, tmp_path / "cache")
    got = collect(first)
    first.request(src, 2.0, 48)
    qtbot.waitUntil(lambda: len(got) == 1, timeout=30_000)
    assert any((tmp_path / "cache").rglob("*"))

    second = thumbnails.ThumbnailService(tools.ffmpeg, tmp_path / "cache")  # e.g. after a restart
    got2 = collect(second)
    second.request(src, 2.0, 48)
    qtbot.waitUntil(lambda: len(got2) == 1, timeout=5_000)
    assert second.processes_started == 0
    assert got2[0][1].height() == 48


@pytest.mark.req("F18")
def test_concurrency_is_bounded(qtbot, tools: media.Tools, video, tmp_path: Path) -> None:
    service = thumbnails.ThumbnailService(tools.ffmpeg, tmp_path / "cache", max_processes=3)
    got = collect(service)
    src = video("mp4")
    for i in range(10):
        service.request(src, i * 0.9, 32)
    qtbot.waitUntil(lambda: len(got) == 10, timeout=60_000)
    assert sorted(t for t, _ in got) == pytest.approx([i * 0.9 for i in range(10)])
    assert 1 <= service.max_concurrent_seen <= 3


@pytest.mark.req("F18")
def test_cancel_all_drops_pending_requests(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    service = thumbnails.ThumbnailService(tools.ffmpeg, tmp_path / "cache", max_processes=1)
    got = collect(service)
    src = video("mp4")
    for i in range(10):
        service.request(src, float(i), 32)
    service.cancel_all()
    qtbot.wait(2_000)
    assert len(got) <= 1  # at most the one already running when cancelled


@pytest.mark.req("F18")
def test_cancel_pending_lets_the_running_one_finish(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    service = thumbnails.ThumbnailService(tools.ffmpeg, None, max_processes=1)
    got = collect(service)
    src = video("mp4")
    for i in range(5):
        service.request(src, float(i), 32)
    service.cancel_pending()
    qtbot.waitUntil(lambda: len(got) == 1, timeout=30_000)
    qtbot.wait(500)
    assert [t for t, _ in got] == [0.0]
    assert service.processes_started == 1


@pytest.mark.req("F18")
def test_a_tile_can_be_requested_again_right_after_cancel_all(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    """Reopening the same file must not wait for (or lose to) the killed process."""
    service = thumbnails.ThumbnailService(tools.ffmpeg, None, max_processes=1)
    got = collect(service)
    src = video("mp4")
    service.request(src, 3.0, 32)
    service.cancel_all()
    service.request(src, 3.0, 32)
    qtbot.waitUntil(lambda: len(got) == 1, timeout=30_000)
    assert got[0][0] == 3.0
    assert service.max_concurrent_seen <= 1


@pytest.mark.req("F18")
def test_a_time_past_the_end_fails_once_and_is_not_retried(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    service = thumbnails.ThumbnailService(tools.ffmpeg, None)
    got = collect(service)
    src = video("mp4")
    service.request(src, media.DURATION + 50, 32)
    qtbot.waitUntil(lambda: service.processes_started == 1 and service.idle, timeout=30_000)
    service.request(src, media.DURATION + 50, 32)
    qtbot.wait(300)
    assert got == []
    assert service.processes_started == 1


@pytest.mark.req("F18", "F13")
def test_a_long_queue_fails_cleanly_when_ffmpeg_stops_starting(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    """Regression for #15: a failed start reports back inside start(), and each queued
    tile used to launch the next one from there, until RecursionError."""
    service = thumbnails.ThumbnailService(tools.ffmpeg, None, max_processes=1)
    got = collect(service)
    src = video("mp4")
    for i in range(2000):  # the first one runs, the rest wait behind it
        service.request(src, i / 1000, 32)
    # FFmpeg disappears mid-session (e.g. quarantined by an antivirus).
    service._ffmpeg = tmp_path / "no" / "ffmpeg.exe"  # pyright: ignore[reportPrivateUsage]
    qtbot.waitUntil(lambda: service.idle, timeout=30_000)
    assert service.processes_started == 2000
    assert len(got) == 1  # only the tile that was already running


@pytest.mark.req("F18")
def test_a_service_dropped_right_after_delivery_is_freed_cleanly(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    """The finished process's deleteLater is still pending when the service goes away.

    The service used to delete that process a second time, which killed the interpreter
    (an abort on Windows, a segfault on Linux).
    """
    holder = [thumbnails.ThumbnailService(tools.ffmpeg, None)]
    service = weakref.ref(holder[0])
    got = collect(holder[0])
    holder[0].thumbnail_ready.connect(lambda _t, _image: holder.clear())
    holder[0].request(video("mp4"), 1.0, 32)
    qtbot.waitUntil(lambda: service() is None or (bool(holder) and holder[0].idle), timeout=30_000)
    assert got, "the thumbnail was not delivered"
    assert service() is None
