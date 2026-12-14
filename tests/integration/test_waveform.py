from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.support import media
from tests.support.phase import require

waveform = require("clipper.core.ffmpeg.waveform", phase=6)

pytestmark = [pytest.mark.ffmpeg, pytest.mark.phase(6)]


def collect(service) -> list[tuple[Path, Any]]:
    got: list[tuple[Path, Any]] = []
    service.waveform_changed.connect(lambda s, w: got.append((s, w)))
    return got


def complete(got) -> list[Any]:
    return [w for _, w in got if w.complete]


def wait_complete(qtbot, got) -> Any:
    qtbot.waitUntil(lambda: any(w.complete for _, w in got), timeout=30_000)
    return complete(got)[-1]


@pytest.mark.req("F32")
def test_silence_and_sound_land_at_the_right_peaks(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    service = waveform.WaveformService(tools.ffmpeg, tmp_path / "cache")
    got = collect(service)
    service.request(video("gaps"))
    result = wait_complete(qtbot, got)
    peaks = result.peaks
    assert abs(len(peaks) - 600) <= 5
    assert min(peaks[20:180]) >= 100
    assert max(peaks[220:380]) <= 5
    assert min(peaks[420:580]) >= 100
    assert result.loudest >= 150


@pytest.mark.req("F32")
def test_the_length_follows_the_duration(qtbot, tools: media.Tools, video) -> None:
    service = waveform.WaveformService(tools.ffmpeg, None)
    got = collect(service)
    service.request(video("mp4"))
    assert abs(len(wait_complete(qtbot, got).peaks) - 1000) <= 5


@pytest.mark.req("F32")
def test_a_second_service_reads_the_disk_cache(
    qtbot, tools: media.Tools, video, tmp_path: Path
) -> None:
    src = video("mp4")
    first = waveform.WaveformService(tools.ffmpeg, tmp_path / "cache")
    got = collect(first)
    first.request(src)
    expected = wait_complete(qtbot, got)

    second = waveform.WaveformService(tools.ffmpeg, tmp_path / "cache")
    got2 = collect(second)
    second.request(src)
    assert got2 == []  # delivered from the event loop, never inside request()
    result = wait_complete(qtbot, got2)
    assert second.processes_started == 0
    assert result.peaks == expected.peaks


@pytest.mark.req("F32")
def test_a_file_without_audio_fails_once_and_is_not_retried(
    qtbot, tools: media.Tools, video
) -> None:
    service = waveform.WaveformService(tools.ffmpeg, None)
    got = collect(service)
    src = video("noaudio")
    service.request(src)
    qtbot.waitUntil(lambda: service.idle, timeout=30_000)
    assert complete(got) == []
    assert service.processes_started == 1
    service.request(src)
    qtbot.wait(300)
    assert service.processes_started == 1
    assert complete(got) == []


@pytest.mark.req("F32")
def test_cancel_all_stops_the_decode_and_delivers_nothing(qtbot, tools: media.Tools, video) -> None:
    service = waveform.WaveformService(tools.ffmpeg, None)
    got = collect(service)
    service.request(video("long"))
    service.cancel_all()
    qtbot.wait(1_500)
    assert got == []
    assert service.idle


@pytest.mark.req("F32")
def test_a_new_request_replaces_the_old_one(qtbot, tools: media.Tools, video) -> None:
    service = waveform.WaveformService(tools.ffmpeg, None)
    got = collect(service)
    first, second = video("long"), video("mp4")
    service.request(first)
    service.request(second)
    wait_complete(qtbot, got)
    assert {source for source, _ in got} == {second}
