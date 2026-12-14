from __future__ import annotations

import itertools

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tests.support.phase import require

session_mod = require("clipper.core.session", phase=2)
timecode = require("clipper.core.timecode", phase=2)

pytestmark = [pytest.mark.phase(2)]


def point(timeline, t: float) -> QPoint:
    return QPoint(round(timeline.x_for_time(t)), timeline.height() // 2)


def drag(timeline, from_t: float, to_t: float) -> None:
    start, end = point(timeline, from_t), point(timeline, to_t)
    QTest.mousePress(timeline, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    for i in range(1, 11):
        QTest.mouseMove(timeline, start + (end - start) * (i / 10))
    QTest.mouseRelease(timeline, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)


def wheel(widget, steps: int, modifiers=Qt.KeyboardModifier.ControlModifier) -> None:
    pos = QPointF(widget.width() / 2, widget.height() / 2)
    event = QWheelEvent(
        pos, widget.mapToGlobal(pos), QPoint(0, 0), QPoint(0, 120 * steps), Qt.MouseButton.NoButton,
        modifiers, Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QApplication.sendEvent(widget, event)


@pytest.fixture
def setup(harness):
    h = harness()
    h.load(100)
    timeline = h.child("timeline")
    timeline.resize(800, timeline.height())
    return h, timeline


@pytest.mark.req("F6", "F18")
def test_time_and_x_are_inverse(setup) -> None:
    _, timeline = setup
    for t in (0.0, 12.5, 50.0, 100.0):
        assert timeline.time_for_x(timeline.x_for_time(t)) == pytest.approx(t, abs=100 / 800)
    assert timeline.x_for_time(0) < timeline.x_for_time(100)


@pytest.mark.req("F6", "N2")
def test_range_follows_the_session(setup) -> None:
    h, timeline = setup
    h.session.set_range(20, 70)
    assert timeline.range() == (20.0, 70.0)


@pytest.mark.req("F6")
def test_dragging_the_in_handle_updates_session_and_field(setup) -> None:
    h, timeline = setup
    drag(timeline, 0.0, 25.0)
    assert h.session.start == pytest.approx(25.0, abs=0.5)
    assert h.child("startEdit").text() == timecode.format_time(h.session.start)


@pytest.mark.req("F6")
def test_in_handle_cannot_pass_the_out_handle(setup) -> None:
    h, timeline = setup
    h.session.set_range(10, 40)
    drag(timeline, 10.0, 90.0)
    assert h.session.start < h.session.end
    assert h.session.start == pytest.approx(40.0, abs=0.5)


@pytest.mark.req("F6")
def test_out_handle_cannot_pass_the_in_handle(setup) -> None:
    h, timeline = setup
    h.session.set_range(30, 60)
    drag(timeline, 60.0, 5.0)
    assert h.session.end > h.session.start
    assert h.session.end == pytest.approx(30.0, abs=0.5)


@pytest.mark.req("F17", "F18")
def test_clicking_the_track_seeks(setup) -> None:
    h, timeline = setup
    h.session.set_range(10, 40)
    QTest.mouseClick(
        timeline, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point(timeline, 75.0)
    )
    assert h.player.seeks[-1] == pytest.approx(75.0, abs=0.5)
    assert (h.session.start, h.session.end) == (10.0, 40.0)


# ----------------------------------------------------------------------- phase 3


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_ctrl_wheel_zooms_around_the_playhead(setup) -> None:
    h, timeline = setup
    h.player.move_to(70.0)
    assert timeline.zoom() == 1.0
    assert timeline.visible_range() == pytest.approx((0.0, 100.0))
    wheel(timeline, 3)
    assert timeline.zoom() > 1.0
    lo, hi = timeline.visible_range()
    assert hi - lo < 100.0
    assert lo <= 70.0 <= hi
    wheel(timeline, -50)
    assert timeline.zoom() == 1.0


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_plain_wheel_scrolls_when_zoomed(setup) -> None:
    _, timeline = setup
    timeline.set_zoom(4.0)
    before = timeline.visible_range()
    wheel(timeline, -2, modifiers=Qt.KeyboardModifier.NoModifier)
    after = timeline.visible_range()
    assert after != before
    assert after[1] - after[0] == pytest.approx(before[1] - before[0])
    assert after[0] >= 0.0 and after[1] <= 100.0


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A11")
def test_keyframes_are_shown(harness) -> None:
    h = harness()
    h.load(10, keyframes=(0.0, 2.0, 4.0, 6.0, 8.0))
    assert h.child("timeline").keyframes() == (0.0, 2.0, 4.0, 6.0, 8.0)


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_zoomed_view_follows_the_playhead(setup) -> None:
    h, timeline = setup
    timeline.set_zoom(10.0)  # 10 s visible, anchored at the playhead (0 s)
    assert timeline.visible_range() == pytest.approx((0.0, 10.0))
    h.player.move_to(55.0)  # playback or a seek leaves the view
    lo, hi = timeline.visible_range()
    assert lo <= 55.0 <= hi
    assert hi - lo == pytest.approx(10.0)


@pytest.mark.phase(3)
@pytest.mark.req("F18", "F6")
def test_handles_drag_precisely_when_zoomed(setup) -> None:
    h, timeline = setup
    h.session.set_range(45.0, 55.0)
    h.player.move_to(50.0)
    timeline.set_zoom(5.0)  # 20 s across 784 px
    lo, hi = timeline.visible_range()
    assert lo <= 45.0 and hi >= 55.0
    for t in (lo, (lo + hi) / 2, hi):
        assert timeline.time_for_x(timeline.x_for_time(t)) == pytest.approx(t, abs=20 / 784)
    drag(timeline, 45.0, 42.0)
    assert h.session.start == pytest.approx(42.0, abs=0.05)


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_opening_another_file_resets_zoom_and_thumbnails(harness) -> None:
    h = harness()
    h.load(100)
    timeline = h.child("timeline")
    timeline.set_zoom(4.0)
    before = h.thumbnails.cancel_all_calls
    h.load(50, name="drugi film.mp4")
    assert timeline.zoom() == 1.0
    assert timeline.visible_range() == pytest.approx((0.0, 50.0))
    assert h.thumbnails.cancel_all_calls == before + 1


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_visible_tiles_are_requested_and_drawn(setup) -> None:
    h, timeline = setup
    timeline.grab()  # paint once
    requests = h.thumbnails.requests
    assert requests, "the timeline asked for no thumbnails"
    assert {path for path, _, _ in requests} == {h.session.source}
    assert len({height for _, _, height in requests}) == 1
    times = sorted(t for _, t, _ in requests)
    assert times[0] == 0.0 and times[-1] < 100.0
    steps = {round(b - a, 6) for a, b in itertools.pairwise(times)}
    assert len(steps) == 1  # evenly spaced, so tiles are reused while scrolling

    red = QImage(64, 48, QImage.Format.Format_RGB32)
    red.fill(QColor("red"))
    h.thumbnails.deliver(0.0, red)
    image = timeline.grab().toImage()
    x = round(timeline.x_for_time(times[1] / 2)) + 4  # inside the first tile, off the handle
    pixel = image.pixelColor(x, timeline.height() // 2)
    assert pixel.red() > 150 and pixel.green() < 100, pixel.name()

    asked = len(requests)
    pending_cancels = h.thumbnails.cancel_pending_calls
    timeline.set_zoom(4.0)
    timeline.grab()
    assert h.thumbnails.cancel_pending_calls == pending_cancels + 1
    lo, hi = timeline.visible_range()
    assert all(lo - 25 <= t <= hi for _, t, _ in requests[asked:])


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A11")
def test_start_handle_snaps_to_nearby_keyframes(harness) -> None:
    h = harness()
    h.load(10, keyframes=(0.0, 2.0, 4.0, 6.0, 8.0))
    timeline = h.child("timeline")
    timeline.resize(800, timeline.height())
    timeline.set_snap_to_keyframes(True)
    drag(timeline, 0.0, 4.05)  # about 4 px from the keyframe at 4 s
    assert h.session.start == 4.0
    drag(timeline, 4.0, 5.0)  # far from any keyframe
    assert h.session.start == pytest.approx(5.0, abs=0.05)
    timeline.grab()  # paints ticks and the effective-start marker without errors
    h.session.set_mode(session_mod.CutMode.ACCURATE)
    drag(timeline, 5.0, 6.05)  # no snapping when nothing would be predicted
    assert h.session.start == pytest.approx(6.05, abs=0.05)


# ------------------------------------------------------------------ audio waveform


@pytest.mark.phase(6)
@pytest.mark.req("F32", "F18")
def test_the_waveform_is_requested_once_per_file_with_audio(harness) -> None:
    h = harness()
    h.load(100, audio=True)
    assert h.waveform.requests == [h.session.source]
    h.keyframer.succeed((0.0, 2.0, 4.0))  # replaces the Session's media and notifies again
    timeline = h.child("timeline")
    timeline.grab()
    assert timeline.keyframes() == (0.0, 2.0, 4.0)
    assert h.waveform.requests == [h.session.source]


@pytest.mark.phase(6)
@pytest.mark.req("F32")
def test_a_file_without_audio_requests_no_waveform(harness) -> None:
    h = harness()
    h.load(100)
    assert h.waveform.requests == []


@pytest.mark.phase(6)
@pytest.mark.req("F32")
def test_another_file_cancels_and_requests_again(harness) -> None:
    h = harness()
    h.load(100, audio=True)
    calls = h.waveform.cancel_all_calls
    second = h.load(50, name="drugi film.mp4", audio=True)
    assert h.waveform.cancel_all_calls > calls
    assert h.waveform.requests[-1] == second


@pytest.mark.phase(6)
@pytest.mark.req("F32")
def test_the_widget_is_taller_only_with_a_waveform_source(harness) -> None:
    assert harness().child("timeline").sizeHint().height() == 104
    assert harness(waveform=False).child("timeline").sizeHint().height() == 76


def _strip_probe(h):
    from clipper.ui.timeline import WAVEFORM_HEIGHT

    timeline = h.child("timeline")
    timeline.resize(800, timeline.height())
    y = round(timeline.height() - 10 - WAVEFORM_HEIGHT / 2)
    return timeline, y, round(timeline.x_for_time(75)), round(timeline.x_for_time(25))


@pytest.mark.phase(6)
@pytest.mark.req("F32", "F18")
def test_the_strip_is_drawn_where_the_peaks_are_loud(harness) -> None:
    h = harness()
    src = h.load(100, audio=True)
    timeline, y, x_loud, x_quiet = _strip_probe(h)
    before = timeline.grab().toImage()
    h.waveform.deliver(src, bytes([0] * 5000 + [255] * 5000))
    image = timeline.grab().toImage()
    assert image.pixelColor(x_loud, y) != before.pixelColor(x_loud, y)
    assert image.pixelColor(x_quiet, y) == before.pixelColor(x_quiet, y)


@pytest.mark.phase(6)
@pytest.mark.req("F32")
def test_a_waveform_for_another_file_is_ignored(harness) -> None:
    h = harness()
    h.load(100, audio=True)
    timeline, y, x_loud, _ = _strip_probe(h)
    before = timeline.grab().toImage()
    h.waveform.deliver(h.tmp / "other.mp4", bytes([255] * 10000))
    assert timeline.grab().toImage().pixelColor(x_loud, y) == before.pixelColor(x_loud, y)


# ------------------------------------------------------------------ the queue lane


def lane_point(timeline, t: float) -> QPoint:
    return QPoint(round(timeline.x_for_time(t)), timeline.height() - 14)


def press(timeline, pos: QPoint) -> None:
    QTest.mousePress(timeline, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    QTest.mouseRelease(timeline, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)


@pytest.mark.req("F33", "F18")
@pytest.mark.phase(6)
def test_the_lane_exists_only_with_queued_cuts(setup) -> None:
    require("clipper.core.queue", phase=6)
    from clipper.ui.timeline import QUEUE_LANE_HEIGHT

    h, timeline = setup
    base = timeline.sizeHint().height()
    assert not timeline.queue_lane_visible()
    h.session.set_range(10, 20)
    h.session.add_queued_cut()
    assert timeline.queue_lane_visible()
    assert timeline.sizeHint().height() == base + QUEUE_LANE_HEIGHT
    timeline.set_show_queue(False)
    assert timeline.sizeHint().height() == base
    assert not timeline.show_queue()


@pytest.mark.req("F33", "F18")
@pytest.mark.phase(6)
def test_queued_cuts_at_returns_every_band_under_the_pointer(setup) -> None:
    require("clipper.core.queue", phase=6)
    h, timeline = setup
    h.session.set_range(10, 40)
    first = h.session.add_queued_cut()
    h.session.set_range(30, 60)
    second = h.session.add_queued_cut()
    assert timeline.queued_cuts_at(timeline.x_for_time(35)) == (first, second)
    assert timeline.queued_cuts_at(timeline.x_for_time(15)) == (first,)
    assert timeline.queued_cuts_at(timeline.x_for_time(80)) == ()


@pytest.mark.req("F33", "F18")
@pytest.mark.phase(6)
def test_a_press_in_the_lane_picks_the_shorter_band_and_does_not_seek(setup, qtbot) -> None:
    require("clipper.core.queue", phase=6)
    h, timeline = setup
    h.session.set_range(10, 60)
    h.session.add_queued_cut()
    h.session.set_range(30, 40)
    small = h.session.add_queued_cut()
    seeks = list(h.player.seeks)
    with qtbot.waitSignal(timeline.queued_cut_clicked, timeout=1000) as signal:
        press(timeline, lane_point(timeline, 35))
    assert signal.args == [small]
    # The window moves the playhead to the band's start; the press itself seeked nowhere.
    assert h.player.seeks == [*seeks, 30.0]


@pytest.mark.req("F33", "F18")
@pytest.mark.phase(6)
def test_a_press_on_the_track_still_seeks(setup) -> None:
    require("clipper.core.queue", phase=6)
    h, timeline = setup
    h.session.set_range(10, 60)
    h.session.add_queued_cut()
    press(timeline, point(timeline, 80))
    assert h.player.seeks
    assert h.player.seeks[-1] == pytest.approx(80, abs=0.5)
