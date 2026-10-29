from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from tests.support.fakes import FakeKeyframer, FakeProber
from tests.support.phase import require

opening = require("clipper.core.opening", phase=2)
session_mod = require("clipper.core.session", phase=1)
ProbeError = require("clipper.core.ffmpeg.probe", phase=2).ProbeError
SourceOpener = opening.SourceOpener
Reading = opening.Reading
Loaded = opening.Loaded
Failed = opening.Failed
Session = session_mod.Session
MediaInfo = session_mod.MediaInfo
StreamInfo = session_mod.StreamInfo


def media(duration: float = 100.0, keyframes: tuple[float, ...] | None = None) -> Any:
    return MediaInfo(
        duration=duration,
        container="mov,mp4,m4a,3gp,3g2,mj2",
        streams=(
            StreamInfo(
                kind="video", codec="h264", width=320, height=240, fps=25.0, duration=duration
            ),
        ),
        keyframes=keyframes,
    )


class Rig:
    def __init__(self) -> None:
        self.session = Session()
        self.prober = FakeProber()
        self.keyframer = FakeKeyframer()
        self.opener = SourceOpener(self.session, self.prober, self.keyframer)
        self.notified = 0
        self.opener.subscribe(self._count)

    def _count(self) -> None:
        self.notified += 1

    def loaded(self, path: Path, duration: float = 10.0) -> None:
        self.opener.open(path)
        self.prober.succeed(media(duration))


@pytest.fixture
def rig() -> Rig:
    return Rig()


@pytest.mark.req("F4", "A9")
def test_open_reads_then_loads(rig: Rig, tmp_path: Path) -> None:
    a = tmp_path / "a.mp4"
    assert rig.opener.state is None
    rig.opener.open(a)
    assert rig.opener.state == Reading(a)
    assert rig.notified == 1
    assert rig.prober.calls == [a]
    assert rig.session.source is None
    rig.prober.succeed(media(10))
    assert rig.opener.state == Loaded(a)
    assert rig.session.source == a
    assert rig.session.duration == 10
    assert rig.notified == 2
    assert rig.keyframer.calls == [a]


@pytest.mark.req("A9")
def test_the_session_sees_loaded_when_it_notifies(rig: Rig, tmp_path: Path) -> None:
    a = tmp_path / "a.mp4"
    seen: list[Any] = []
    rig.session.subscribe(lambda: seen.append(rig.opener.state))
    rig.loaded(a)
    assert seen
    assert seen[-1] == Loaded(a)
    assert Reading(a) not in seen


@pytest.mark.req("A9", "F12")
def test_a_failed_probe_keeps_the_previous_source(rig: Rig, tmp_path: Path) -> None:
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    rig.loaded(a)
    error = ProbeError("ffprobe failed", stderr="moov atom not found")
    rig.opener.open(b)
    rig.prober.fail(error)
    state = rig.opener.state
    assert isinstance(state, Failed)
    assert state.path == b
    assert state.error is error
    assert rig.session.source == a


@pytest.mark.req("A9")
def test_a_late_probe_answer_for_a_previous_open_is_ignored(rig: Rig, tmp_path: Path) -> None:
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    rig.opener.open(a)
    rig.opener.open(b)
    before = rig.notified
    rig.prober.succeed(media(10))  # a's answer
    assert rig.opener.state == Reading(b)
    assert rig.session.source is None
    assert rig.notified == before
    rig.prober.succeed(media(20))  # b's answer
    assert rig.opener.state == Loaded(b)
    assert rig.session.duration == 20


@pytest.mark.req("A9")
def test_a_late_probe_failure_for_a_previous_open_is_ignored(rig: Rig, tmp_path: Path) -> None:
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    rig.opener.open(a)
    rig.opener.open(b)
    rig.prober.fail(ProbeError("ffprobe failed", stderr="late"))  # a's answer
    assert rig.opener.state == Reading(b)


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_late_keyframes_for_a_previous_source_are_ignored(rig: Rig, tmp_path: Path) -> None:
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    rig.loaded(a)
    rig.loaded(b)
    assert rig.keyframer.calls == [a, b]
    rig.keyframer.succeed((0.0, 1.0))  # a's answer
    assert rig.session.media.keyframes is None
    rig.keyframer.succeed((0.0, 5.0))
    assert rig.session.media.keyframes == (0.0, 5.0)


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_keyframes_still_count_while_another_file_is_read_or_fails(
    rig: Rig, tmp_path: Path
) -> None:
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    rig.loaded(a)
    rig.opener.open(b)
    rig.keyframer.succeed((0.0, 2.0))
    assert rig.session.media.keyframes == (0.0, 2.0)
    assert rig.session.source == a
    rig.prober.fail(ProbeError("ffprobe failed", stderr="broken"))
    assert rig.session.media.keyframes == (0.0, 2.0)


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_no_scan_when_the_probe_has_keyframes(rig: Rig, tmp_path: Path) -> None:
    rig.opener.open(tmp_path / "a.mp4")
    rig.prober.succeed(media(10, keyframes=(0.0, 5.0)))
    assert rig.keyframer.calls == []


@pytest.mark.req("F4")
def test_without_a_keyframer_a_source_still_loads(tmp_path: Path) -> None:
    session, prober = Session(), FakeProber()
    opener = SourceOpener(session, prober)
    a = tmp_path / "a.mp4"
    opener.open(a)
    prober.succeed(media(10))
    assert opener.state == Loaded(a)


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_a_failed_keyframe_scan_is_only_logged(
    rig: Rig, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    a = tmp_path / "a.mp4"
    rig.loaded(a)
    before = rig.notified
    with caplog.at_level(logging.WARNING, logger="clipper.core.opening"):
        rig.keyframer.fail(ProbeError("ffprobe failed", stderr="boom"))
    assert rig.opener.state == Loaded(a)
    assert rig.notified == before
    assert "boom" in caplog.text


@pytest.mark.req("A9")
def test_unsubscribe_is_idempotent(tmp_path: Path) -> None:
    session, prober = Session(), FakeProber()
    opener = SourceOpener(session, prober)
    calls: list[int] = []
    unsubscribe = opener.subscribe(lambda: calls.append(1))
    unsubscribe()
    unsubscribe()
    opener.open(tmp_path / "a.mp4")
    assert calls == []
