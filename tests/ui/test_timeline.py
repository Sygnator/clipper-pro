from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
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
def test_keyframes_and_effective_start_are_shown_in_fast_mode(harness) -> None:
    h = harness()
    h.load(10, keyframes=(0.0, 2.0, 4.0, 6.0, 8.0))
    timeline = h.child("timeline")
    assert timeline.keyframes() == (0.0, 2.0, 4.0, 6.0, 8.0)
    h.session.set_start(5.0)
    assert timeline.effective_start() == 4.0
    h.session.set_mode(session_mod.CutMode.ACCURATE)
    assert timeline.effective_start() is None
