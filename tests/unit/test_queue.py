from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

queue_mod = require("clipper.core.queue", phase=6)
CutQueue, QueuedCutState = queue_mod.CutQueue, queue_mod.QueuedCutState

SOURCE = Path("videos/stream.mkv")


def filled():
    q = CutQueue()
    for start, end in ((30.0, 40.0), (10.0, 20.0), (10.0, 15.0)):
        q = q.added(start, end, SOURCE)
    return q


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_numbers_grow_and_are_never_reused() -> None:
    q = filled().removed(3)
    q = q.added(1.0, 2.0, SOURCE)
    assert [c.number for c in q.cuts] == [1, 2, 4]
    assert q.next_number == 5


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_names_are_two_digits_then_wider() -> None:
    assert queue_mod.queued_cut_name(3, SOURCE) == "clip_03_stream.mkv"
    assert queue_mod.queued_cut_name(100, SOURCE) == "clip_100_stream.mkv"
    assert filled().get(1).name == "clip_01_stream.mkv"


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_ordered_sorts_by_start_then_number() -> None:
    assert [c.number for c in filled().ordered()] == [2, 3, 1]
    assert [c.number for c in filled().cuts] == [1, 2, 3]  # insertion order is kept


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_pending_keeps_failed_and_drops_done() -> None:
    q = filled()
    q = q.marked(1, QueuedCutState.DONE, saved=Path("a"))
    q = q.marked(2, QueuedCutState.FAILED, error="boom")
    assert [c.number for c in q.pending()] == [2, 3]


@pytest.mark.req("F33")
@pytest.mark.phase(6)
@pytest.mark.parametrize("state", [QueuedCutState.DONE, QueuedCutState.FAILED])
def test_renamed_keeps_suffix_and_resets(state) -> None:
    q = filled().marked(1, state, saved=Path("a"), error="x")
    q = q.renamed(1, "goal", ".mkv")
    cut = q.get(1)
    assert cut.name == "goal.mkv"
    assert (cut.state, cut.saved, cut.error) == (QueuedCutState.PENDING, None, "")


@pytest.mark.req("F33")
@pytest.mark.phase(6)
@pytest.mark.parametrize("stem", ["", " a", "a.", "a/b", "a:b", "CON", "lpt1", "x\x01"])
def test_renamed_rejects_unusable_stems(stem: str) -> None:
    with pytest.raises(ValueError):
        filled().renamed(1, stem, ".mkv")


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_reranged_resets_the_state() -> None:
    q = filled().marked(1, QueuedCutState.DONE, saved=Path("a"))
    cut = q.reranged(1, 5.0, 6.0).get(1)
    assert (cut.start, cut.end) == (5.0, 6.0)
    assert (cut.state, cut.saved) == (QueuedCutState.PENDING, None)


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_unknown_numbers_raise_key_error() -> None:
    q = filled()
    for call in (q.get, q.removed):
        with pytest.raises(KeyError):
            call(99)
    with pytest.raises(KeyError):
        q.renamed(99, "a", ".mkv")


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_default_subfolder_and_folder() -> None:
    assert queue_mod.default_subfolder(Path("x/stream.mkv")) == "stream_clips"
    assert filled().with_folder(Path("out")).folder == Path("out")
