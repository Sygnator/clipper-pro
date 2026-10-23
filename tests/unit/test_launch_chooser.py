"""Which of several Explorer launches the window shows (F19)."""

from __future__ import annotations

import itertools

import pytest

from tests.support.phase import require

single = require("clipper.platform.single_instance", phase=4)

# Explorer starts one launch per selected file, the right-clicked one first.
RIGHT_CLICKED, SECOND, THIRD = 100.000, 100.020, 100.045


@pytest.mark.req("F19")
@pytest.mark.parametrize("arrival", list(itertools.permutations([RIGHT_CLICKED, SECOND, THIRD])))
def test_the_first_launch_of_a_burst_wins_whatever_order_they_arrive_in(arrival) -> None:
    chooser = single.LaunchChooser()
    shown = None
    for launched_at in arrival:
        if chooser.accept(launched_at):
            shown = launched_at
    assert shown == RIGHT_CLICKED


@pytest.mark.req("F19")
def test_a_later_launch_starts_a_new_burst() -> None:
    chooser = single.LaunchChooser(burst_seconds=1.0)
    assert chooser.accept(100.0)
    assert not chooser.accept(100.5)  # another file of the same selection
    assert chooser.accept(103.0)  # the user opened something else afterwards
    assert not chooser.accept(103.2)


@pytest.mark.req("F19")
def test_launches_at_the_same_instant_keep_the_first_arrival() -> None:
    chooser = single.LaunchChooser()
    assert chooser.accept(100.0)
    assert not chooser.accept(100.0)


@pytest.mark.req("F19")
def test_process_start_time_is_in_the_past() -> None:
    import time

    started = single.process_start_time()
    assert time.time() - 24 * 3600 < started <= time.time()
