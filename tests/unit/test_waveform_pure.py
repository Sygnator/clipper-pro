from __future__ import annotations

import sys
from array import array
from pathlib import Path

import pytest

from tests.support.phase import require

cache = require("clipper.core.cache", phase=6)
waveform = require("clipper.core.ffmpeg.waveform", phase=6)
FileIdentity = cache.FileIdentity

pytestmark = [pytest.mark.phase(6)]

PER = waveform.SAMPLES_PER_PEAK


def pcm(samples: list[int]) -> bytes:
    data = array("h", samples)
    if sys.byteorder == "big":
        data.byteswap()
    return data.tobytes()


@pytest.mark.req("F32")
def test_waveform_argv_decodes_mono_pcm_to_stdout_without_a_map(tmp_path: Path) -> None:
    ffmpeg, src = tmp_path / "ffmpeg", tmp_path / "zażółć 1.mp4"
    argv = waveform.waveform_argv(ffmpeg, src)
    assert argv[0] == str(ffmpeg)
    assert argv[argv.index("-i") + 1] == str(src)
    assert "-nostdin" in argv and "-vn" in argv
    assert "-map" not in argv  # the cut doesn't map either: same audio stream
    assert argv[argv.index("-ar") + 1] == "4000"
    assert argv[argv.index("-ac") + 1] == "1"
    assert argv[argv.index("-f") + 1] == "s16le"
    assert argv[-1] == "pipe:1"
    assert "-ss" not in argv


@pytest.mark.req("F32")
def test_cache_key_is_stable_and_sensitive_to_the_file(tmp_path: Path) -> None:
    identity = FileIdentity(str(tmp_path / "a.mp4"), 1000, 123)
    key = waveform.cache_key(identity)
    assert key == waveform.cache_key(identity)
    assert key.isalnum() and len(key) >= 16
    others = [
        waveform.cache_key(identity._replace(path=str(tmp_path / "b.mp4"))),
        waveform.cache_key(identity._replace(size=1001)),
        waveform.cache_key(identity._replace(mtime_ns=124)),
    ]
    assert key not in others


@pytest.mark.req("F32")
def test_silence_gives_zero_peaks() -> None:
    builder = waveform.PeakBuilder()
    builder.feed(pcm([0] * PER * 100))
    assert bytes(builder.peaks) == bytes(100)


@pytest.mark.req("F32")
def test_a_peak_is_the_loudest_sample_scaled_to_a_byte() -> None:
    builder = waveform.PeakBuilder()
    bucket = [0] * PER
    bucket[5] = 12800
    builder.feed(pcm(bucket))
    assert bytes(builder.peaks) == bytes([100])


@pytest.mark.req("F32")
def test_the_most_negative_sample_is_clamped_to_255() -> None:
    builder = waveform.PeakBuilder()
    bucket = [0] * PER
    bucket[0] = -32768
    builder.feed(pcm(bucket))
    assert bytes(builder.peaks) == bytes([255])


@pytest.mark.req("F32")
def test_chunk_boundaries_do_not_change_the_peaks() -> None:
    samples = [(i * 997) % 20000 - 10000 for i in range(PER * 37 + 13)]
    data = pcm(samples)
    whole = waveform.PeakBuilder()
    whole.feed(data)
    whole.finish()
    split = waveform.PeakBuilder()
    for i in range(0, len(data), 7):  # odd size: splits samples in half
        split.feed(data[i : i + 7])
    split.finish()
    assert bytes(split.peaks) == bytes(whole.peaks)
    assert len(whole.peaks) == 38


@pytest.mark.req("F32")
def test_the_last_short_bucket_becomes_a_peak_on_finish() -> None:
    builder = waveform.PeakBuilder()
    samples = [0] * 50
    samples[45] = 6400
    builder.feed(pcm(samples))
    assert len(builder.peaks) == 1
    builder.finish()
    assert bytes(builder.peaks) == bytes([0, 50])


@pytest.mark.req("F32")
def test_loudest_is_the_maximum_peak() -> None:
    builder = waveform.PeakBuilder()
    builder.feed(pcm([0] * PER + [3200] * PER + [1280] * PER))
    assert builder.loudest == max(builder.peaks) == 25
    assert builder.waveform(False).loudest == 25
    assert builder.waveform(True).complete is True
