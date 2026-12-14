from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from tests.support.builders import media_info
from tests.support.phase import require

session_mod = require("clipper.core.session", phase=1)
Session = session_mod.Session
MediaInfo = session_mod.MediaInfo
StreamInfo = session_mod.StreamInfo
CutMode = session_mod.CutMode
Problem = session_mod.Problem


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "holiday film.mp4"
    path.write_bytes(b"not really a video")
    return path


@pytest.fixture
def loaded(source: Path) -> Session:
    s = Session()
    s.load(source, media_info())
    return s


# ----------------------------------------------------------------------------- basics


@pytest.mark.req("F1", "F20")
def test_supported_extensions() -> None:
    assert set(session_mod.VIDEO_EXTENSIONS) == {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}


@pytest.mark.req("F5")
def test_new_session_is_empty() -> None:
    s = Session()
    assert s.source is None
    assert s.media is None
    assert s.duration == 0.0
    assert (s.start, s.end) == (0.0, 0.0)
    assert s.output is None
    assert s.mode is CutMode.FAST_COPY
    assert s.problems() == [Problem.NO_SOURCE]


@pytest.mark.req("F5")
def test_load_initialises_range_and_default_output(source: Path) -> None:
    s = Session()
    s.load(source, media_info(42.5))
    assert s.source == source
    assert s.duration == 42.5
    assert (s.start, s.end) == (0.0, 42.5)
    assert s.output == source.with_name("clip_holiday film.mp4")
    assert s.problems() == []


@pytest.mark.req("F5", "F16")
@pytest.mark.parametrize(
    "name", ["a.mkv", "B.AVI", "clip.webm", "x.y.mov", "zażółć gęślą jaźń.m4v"]
)
def test_default_output_keeps_name_and_extension(tmp_path: Path, name: str) -> None:
    src = tmp_path / name
    assert session_mod.default_output_path(src) == tmp_path / f"clip_{name}"


@pytest.mark.req("F5")
def test_load_rejects_non_positive_duration(source: Path) -> None:
    with pytest.raises(ValueError):
        Session().load(source, media_info(0.0))


@pytest.mark.req("F5")
def test_reload_resets_range_and_output_but_keeps_mode(loaded: Session, tmp_path: Path) -> None:
    loaded.set_mode(CutMode.ACCURATE)
    loaded.set_range(10, 20)
    loaded.set_output(tmp_path / "custom.mp4")
    other = tmp_path / "other.mkv"
    other.write_bytes(b"x")
    loaded.load(other, media_info(30))
    assert (loaded.start, loaded.end) == (0.0, 30.0)
    assert loaded.output == tmp_path / "clip_other.mkv"
    assert loaded.mode is CutMode.ACCURATE


# ---------------------------------------------------------------------- range editing


@pytest.mark.req("F6")
@pytest.mark.parametrize(
    ("value", "expected"), [(-5, 0.0), (0, 0.0), (12.5, 12.5), (100, 100.0), (250, 100.0)]
)
def test_set_start_clamps_to_media_bounds(loaded: Session, value: float, expected: float) -> None:
    loaded.set_start(value)
    assert loaded.start == expected


@pytest.mark.req("F6")
@pytest.mark.parametrize(("value", "expected"), [(-5, 0.0), (55.5, 55.5), (1e9, 100.0)])
def test_set_end_clamps_to_media_bounds(loaded: Session, value: float, expected: float) -> None:
    loaded.set_end(value)
    assert loaded.end == expected


@pytest.mark.req("A3", "F6")
def test_typed_start_beyond_old_end_is_kept() -> None:
    """Regression for A3: range 0-10, type start=20 then end=30 must give 20-30, not 10-30."""
    s = Session()
    s.load(Path("film.mp4"), media_info(100))
    s.set_end(10)
    s.set_start(20)
    assert s.start == 20.0  # not clamped to the old end
    assert Problem.EMPTY_RANGE in s.problems()
    s.set_end(30)
    assert (s.start, s.end) == (20.0, 30.0)
    assert s.problems() == []


@pytest.mark.req("A3", "F6")
def test_set_range_applies_both_bounds_at_once(loaded: Session) -> None:
    loaded.set_end(10)
    loaded.set_range(20, 30)
    assert (loaded.start, loaded.end) == (20.0, 30.0)


@pytest.mark.req("A3", "F6")
@pytest.mark.parametrize(("start", "end"), [(50, 40), (30, 30), (30, 30.0005)])
def test_empty_or_inverted_range_is_a_problem(loaded: Session, start: float, end: float) -> None:
    loaded.set_range(start, end)
    assert Problem.EMPTY_RANGE in loaded.problems()


@pytest.mark.req("F6")
def test_one_millisecond_is_the_shortest_valid_clip(loaded: Session) -> None:
    loaded.set_range(30, 30 + session_mod.MIN_CLIP_SECONDS)
    assert loaded.problems() == []


@pytest.mark.req("F6")
def test_setters_without_source_clamp_to_zero() -> None:
    s = Session()
    s.set_start(5)
    s.set_end(5)
    assert (s.start, s.end) == (0.0, 0.0)
    assert s.problems() == [Problem.NO_SOURCE]


# ------------------------------------------------------------------------------ output


@pytest.mark.req("F8")
def test_missing_output_is_a_problem(loaded: Session) -> None:
    loaded.set_output(None)
    assert loaded.problems() == [Problem.NO_OUTPUT]


@pytest.mark.req("F8")
def test_output_folder_is_a_problem(loaded: Session, source: Path) -> None:
    loaded.set_output(source.parent)
    assert loaded.problems() == [Problem.OUTPUT_IS_FOLDER]


@pytest.mark.req("F8")
def test_output_without_extension_is_a_problem(loaded: Session, source: Path) -> None:
    loaded.set_output(source.parent / "clip")
    assert loaded.problems() == [Problem.OUTPUT_HAS_NO_EXTENSION]


@pytest.mark.req("F8")
def test_unknown_extension_is_allowed(loaded: Session, source: Path) -> None:
    loaded.set_output(source.parent / "clip.ts")
    assert loaded.problems() == []


@pytest.mark.req("A5")
def test_output_equal_to_source_is_a_problem(loaded: Session, source: Path) -> None:
    loaded.set_output(source)
    assert loaded.problems() == [Problem.OUTPUT_IS_SOURCE]


@pytest.mark.req("A5")
def test_output_equal_to_source_via_different_spelling(loaded: Session, source: Path) -> None:
    loaded.set_output(source.parent / "." / "sub" / ".." / source.name)
    assert Problem.OUTPUT_IS_SOURCE in loaded.problems()


@pytest.mark.req("A5")
@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths are case-insensitive")
def test_output_equal_to_source_case_variant_on_windows(loaded: Session, source: Path) -> None:
    loaded.set_output(Path(str(source).upper()))
    assert Problem.OUTPUT_IS_SOURCE in loaded.problems()


@pytest.mark.req("A5")
def test_output_hard_link_to_source_is_a_problem(loaded: Session, source: Path) -> None:
    link = source.with_name("hardlink.mp4")
    try:
        os.link(source, link)
    except OSError as exc:  # pragma: no cover - filesystem without hard links
        pytest.skip(f"hard links unsupported: {exc}")
    loaded.set_output(link)
    assert Problem.OUTPUT_IS_SOURCE in loaded.problems()


@pytest.mark.req("A5")
def test_output_whose_temp_file_is_the_source_is_a_problem(tmp_path: Path) -> None:
    source = tmp_path / "movie.clipper-part.mp4"
    source.write_bytes(b"not really a video")
    s = Session()
    s.load(source, media_info())
    s.set_output(tmp_path / "movie.mp4")
    assert s.problems() == [Problem.OUTPUT_IS_SOURCE]


@pytest.mark.req("A5")
def test_unrelated_output_has_no_temp_collision(loaded: Session) -> None:
    assert loaded.problems() == []


@pytest.mark.req("A5")
def test_is_same_file(tmp_path: Path, source: Path) -> None:
    other = tmp_path / "other.mp4"
    assert session_mod.is_same_file(source, source)
    assert session_mod.is_same_file(source, tmp_path / "x" / ".." / source.name)
    assert not session_mod.is_same_file(source, other)  # other does not exist
    other.write_bytes(b"y")
    assert not session_mod.is_same_file(source, other)


@pytest.mark.req("F8")
def test_mode_can_be_switched(loaded: Session) -> None:
    loaded.set_mode(CutMode.ACCURATE)
    assert loaded.mode is CutMode.ACCURATE


# --------------------------------------------------------------------- notifications


@pytest.mark.req("N2")
def test_subscribers_are_notified_once_per_change(loaded: Session) -> None:
    calls: list[int] = []
    unsubscribe = loaded.subscribe(lambda: calls.append(1))
    loaded.set_start(5)
    loaded.set_end(50)
    loaded.set_range(1, 2)  # two fields, one notification
    loaded.set_mode(CutMode.ACCURATE)
    loaded.set_output(Path("elsewhere.mp4"))
    assert len(calls) == 5
    unsubscribe()
    loaded.set_start(7)
    assert len(calls) == 5
    unsubscribe()  # idempotent


@pytest.mark.req("N2")
def test_no_notification_when_nothing_changes(loaded: Session) -> None:
    calls: list[int] = []
    loaded.subscribe(lambda: calls.append(1))
    loaded.set_start(0)  # already 0
    loaded.set_end(500)  # clamps to the current end, 100
    loaded.set_mode(CutMode.FAST_COPY)
    assert calls == []


@pytest.mark.req("N2")
def test_load_notifies(source: Path) -> None:
    s = Session()
    calls: list[int] = []
    s.subscribe(lambda: calls.append(1))
    s.load(source, media_info())
    assert calls == [1]


@pytest.mark.req("N2")
def test_subscriber_sees_the_new_state(loaded: Session) -> None:
    seen: list[tuple[float, float]] = []
    loaded.subscribe(lambda: seen.append((loaded.start, loaded.end)))
    loaded.set_range(3, 4)
    assert seen == [(3.0, 4.0)]


# ------------------------------------------------------------- media info + keyframes


@pytest.mark.req("F4")
def test_media_info_video_stream() -> None:
    info = MediaInfo(
        duration=5,
        container="matroska,webm",
        streams=(
            StreamInfo(kind="audio", codec="opus"),
            StreamInfo(kind="video", codec="vp9", width=640, height=360, fps=30.0),
        ),
    )
    assert info.video is not None and info.video.codec == "vp9"
    assert (
        MediaInfo(
            duration=5, container="wav", streams=(StreamInfo(kind="audio", codec="pcm_s16le"),)
        ).video
        is None
    )


@pytest.mark.phase(6)
@pytest.mark.req("F32")
def test_media_info_audio_stream() -> None:
    with_audio = media_info(audio=True)
    assert with_audio.audio is not None and with_audio.audio.kind == "audio"
    assert media_info().audio is None


@pytest.mark.phase(3)
@pytest.mark.req("A11", "F18")
@pytest.mark.parametrize(
    ("start", "expected"), [(0.0, 0.0), (1.99, 0.0), (2.0, 2.0), (3.0, 2.0), (7.5, 6.0), (9.9, 8.0)]
)
def test_effective_start_is_previous_keyframe_in_fast_mode(
    source: Path, start: float, expected: float
) -> None:
    s = Session()
    s.load(source, media_info(10, keyframes=(0.0, 2.0, 4.0, 6.0, 8.0)))
    s.set_start(start)
    assert s.effective_start == pytest.approx(expected)


@pytest.mark.phase(3)
@pytest.mark.req("A11", "F18")
def test_effective_start_tolerates_float_noise(source: Path) -> None:
    s = Session()
    s.load(source, media_info(10, keyframes=(0.0, 2.0000001)))
    s.set_start(2.0)
    assert s.effective_start == pytest.approx(2.0, abs=1e-5)


@pytest.mark.phase(3)
@pytest.mark.req("A11", "F15", "F18")
def test_effective_start_is_unknown_in_accurate_mode_or_without_keyframes(source: Path) -> None:
    s = Session()
    s.load(source, media_info(10, keyframes=(0.0, 2.0, 4.0)))
    s.set_start(3.0)
    s.set_mode(CutMode.ACCURATE)
    assert s.effective_start is None
    assert s.keyframe_lead == 0.0
    s.set_mode(CutMode.FAST_COPY)
    s.load(source, media_info(10, keyframes=None))
    s.set_start(3.0)
    assert s.effective_start is None
    assert s.keyframe_lead == 0.0


@pytest.mark.phase(3)
@pytest.mark.req("A11", "F18")
@pytest.mark.parametrize(
    ("start", "lead"), [(5.0, 1.0), (4.0, 0.0), (4.0005, 0.0), (4.002, 0.002), (0.0, 0.0)]
)
def test_keyframe_lead_is_how_much_earlier_a_fast_cut_begins(
    source: Path, start: float, lead: float
) -> None:
    s = Session()
    s.load(source, media_info(10, keyframes=(0.0, 4.0, 8.0)))
    s.set_start(start)
    assert s.keyframe_lead == pytest.approx(lead)


@pytest.mark.phase(3)
@pytest.mark.req("A11", "F18", "N2")
def test_keyframes_found_later_are_attached_with_one_notification(source: Path) -> None:
    s = Session()
    s.load(source, media_info(10))
    s.set_start(5.0)
    calls: list[int] = []
    s.subscribe(lambda: calls.append(1))
    assert s.effective_start is None  # unknown keyframes: no prediction
    s.set_keyframes(source, (0.0, 2.0, 4.0, 6.0))
    assert calls == [1]
    assert s.media is not None and s.media.keyframes == (0.0, 2.0, 4.0, 6.0)
    assert (s.start, s.end) == (5.0, 10.0)  # the range is untouched
    assert s.effective_start == 4.0


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_keyframes_for_another_file_are_ignored(source: Path, tmp_path: Path) -> None:
    s = Session()
    s.set_keyframes(source, (0.0,))  # nothing loaded: no error
    s.load(source, media_info(10))
    calls: list[int] = []
    s.subscribe(lambda: calls.append(1))
    s.set_keyframes(tmp_path / "other.mp4", (0.0, 2.0))
    assert calls == []
    assert s.media is not None and s.media.keyframes is None


# ----------------------------------------------------------------------------- clear


@pytest.mark.req("F30")
def test_clear_goes_back_to_no_source_and_keeps_the_mode(loaded: Session) -> None:
    loaded.set_mode(CutMode.ACCURATE)
    calls: list[int] = []
    loaded.subscribe(lambda: calls.append(1))
    loaded.clear()
    assert loaded.source is None
    assert loaded.media is None
    assert (loaded.start, loaded.end) == (0.0, 0.0)
    assert loaded.output is None
    assert loaded.mode is CutMode.ACCURATE
    assert loaded.problems() == [Problem.NO_SOURCE]
    assert len(calls) == 1


@pytest.mark.req("F30")
def test_clear_on_an_empty_session_notifies_nobody() -> None:
    s = Session()
    calls: list[int] = []
    s.subscribe(lambda: calls.append(1))
    s.clear()
    assert calls == []


# ------------------------------------------------------------------- Cut queue (F33)


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_load_and_clear_empty_the_queue(loaded: Session, source: Path) -> None:
    require("clipper.core.queue", phase=6)
    loaded.add_queued_cut()
    loaded.load(source, media_info())
    assert loaded.queue.cuts == ()
    loaded.add_queued_cut()
    loaded.clear()
    assert loaded.queue.cuts == ()


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_add_snapshots_the_range_and_notifies_once(loaded: Session) -> None:
    require("clipper.core.queue", phase=6)
    loaded.set_range(2.0, 5.0)
    calls: list[int] = []
    loaded.subscribe(lambda: calls.append(1))
    number = loaded.add_queued_cut()
    assert calls == [1]
    loaded.set_range(7.0, 9.0)
    cut = loaded.queue.get(number)
    assert (cut.start, cut.end) == (2.0, 5.0)
    assert cut.name == "clip_01_holiday film.mp4"


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_add_with_an_empty_range_raises(loaded: Session) -> None:
    require("clipper.core.queue", phase=6)
    loaded.set_range(3.0, 3.0)
    with pytest.raises(ValueError):
        loaded.add_queued_cut()
    with pytest.raises(ValueError):
        Session().add_queued_cut()


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_queue_folder_follows_output_until_set(loaded: Session, tmp_path: Path) -> None:
    require("clipper.core.queue", phase=6)
    other = tmp_path / "elsewhere"
    loaded.set_output(other / "x.mp4")
    assert loaded.queue_folder == other
    loaded.set_queue_folder(tmp_path / "own")
    loaded.set_output(tmp_path / "again" / "x.mp4")
    assert loaded.queue_folder == tmp_path / "own"
    loaded.set_queue_folder(None)
    assert loaded.queue_folder == tmp_path / "again"


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_set_queued_cut_range_clamps_and_rejects_empty(loaded: Session) -> None:
    require("clipper.core.queue", phase=6)
    number = loaded.add_queued_cut()
    loaded.set_queued_cut_range(number, -5.0, loaded.duration + 50)
    cut = loaded.queue.get(number)
    assert (cut.start, cut.end) == (0.0, loaded.duration)
    with pytest.raises(ValueError):
        loaded.set_queued_cut_range(number, loaded.duration + 1, loaded.duration + 9)


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_keyframe_lead_at(source: Path) -> None:
    require("clipper.core.queue", phase=6)
    s = Session()
    s.load(source, media_info(keyframes=(0.0, 10.0, 20.0)))
    s.set_range(13.0, 18.0)
    assert s.keyframe_lead == pytest.approx(3.0)
    assert s.keyframe_lead_at(13.0) == s.keyframe_lead
    assert s.keyframe_lead_at(24.0) == pytest.approx(4.0)
    assert s.effective_start_at(24.0) == 20.0


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_rename_uses_the_source_suffix(loaded: Session) -> None:
    require("clipper.core.queue", phase=6)
    number = loaded.add_queued_cut()
    loaded.rename_queued_cut(number, "goal")
    assert loaded.queue.get(number).name == "goal.mp4"
    with pytest.raises(ValueError):
        loaded.rename_queued_cut(number, "a/b")
