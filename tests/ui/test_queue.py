"""The Cut queue in the window: the Clips panel, Cut all and leaving a Source (ADR 0012)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from tests.support.phase import require

queue_mod = require("clipper.core.queue", phase=6)
require("clipper.ui.queue_panel", phase=6)
runner_mod = require("clipper.core.ffmpeg.runner", phase=2)
CutStatus, CutResult = runner_mod.CutStatus, runner_mod.CutResult
QueuedCutState = queue_mod.QueuedCutState

pytestmark = [pytest.mark.phase(6), pytest.mark.req("F33")]


def click(widget) -> None:
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def result(status, output: Path | None = None, tail: str = ""):
    return CutResult(status=status, output=output, exit_code=0, stderr_tail=tail)


def add(h, start: float, end: float) -> int:
    h.session.set_range(start, end)
    click(h.child("addToQueueButton"))
    return max(c.number for c in h.session.queue.cuts)


def action(h, name: str) -> QAction:
    found = h.window.findChild(QAction, name)
    assert found is not None
    return found


def finish_job(h, status=CutStatus.SUCCEEDED, tail: str = "", write: bool = True) -> None:
    """End the job the runner is on."""
    job = h.runner.jobs[-1]
    out = job.final_output
    if status is CutStatus.SUCCEEDED and write:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"clip")
    h.runner.finish(result(status, out if status is CutStatus.SUCCEEDED else None, tail))


def two_clips(h) -> tuple[Path, int, int]:
    source = h.load(100, "stream.mkv")
    return source, add(h, 10, 20), add(h, 30, 40)


def row_item(h, number: int):
    lst = h.child("queueList")
    for i in range(lst.count()):
        item = lst.item(i)
        if item.data(Qt.ItemDataRole.UserRole) == number:
            return lst, item
    raise AssertionError(number)


# ---------------------------------------------------------------- adding and the panel


def test_the_panel_is_hidden_until_the_first_add(harness) -> None:
    h = harness()
    assert h.child("queuePanel").isHidden()
    h.load(100, "stream.mkv")
    assert h.child("queuePanel").isHidden()
    h.session.set_range(10, 20)
    QTest.keyClick(h.window, Qt.Key.Key_Q)
    assert not h.child("queuePanel").isHidden()
    assert h.session.queue.get(1).name == "clip_01_stream.mkv"
    assert (h.session.queue.get(1).start, h.session.queue.get(1).end) == (10, 20)
    click(h.child("addToQueueButton"))
    assert h.session.queue.get(2).name == "clip_02_stream.mkv"
    assert "(2)" in h.child("queueTitle").text()


def test_add_is_disabled_for_an_empty_range_and_works_without_ffmpeg(harness) -> None:
    h = harness(tools_found=False)
    h.load(100)
    assert h.child("addToQueueButton").isEnabled()
    h.session.set_range(50, 50)
    assert not h.child("addToQueueButton").isEnabled()
    h.session.set_range(10, 20)
    click(h.child("addToQueueButton"))
    assert len(h.session.queue.cuts) == 1


def test_ctrl_l_shows_an_empty_panel_with_a_hint(harness) -> None:
    h = harness()
    h.load()
    QTest.keyClick(h.window, Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier)
    assert not h.child("queuePanel").isHidden()
    assert h.child("queueEmptyHint").isVisible()
    assert "Q" in h.child("queueEmptyHint").text()
    assert action(h, "toggleQueueAction").isChecked()
    QTest.keyClick(h.window, Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier)
    assert h.child("queuePanel").isHidden()
    assert not action(h, "toggleQueueAction").isChecked()


def test_removing_the_last_entry_hides_the_panel(harness) -> None:
    h = harness()
    h.load()
    number = add(h, 10, 20)
    h.child("queueList")  # exists
    h.window.queue_panel.select(number)
    action(h, "removeQueuedAction").trigger()
    assert h.session.queue.cuts == ()
    assert h.child("queuePanel").isHidden()


def test_clicking_a_row_seeks_to_its_start(harness) -> None:
    h = harness()
    _, _first, second = two_clips(h)
    lst, item = row_item(h, second)
    h.player.seeks.clear()
    click(lst.itemWidget(item))
    assert h.player.seeks[-1] == 30
    assert h.window.queue_panel.selected_number() == second


def test_f2_renames_in_place(harness) -> None:
    h = harness()
    _, first, _ = two_clips(h)
    h.window.queue_panel.select(first)
    QTest.keyClick(h.window, Qt.Key.Key_F2)
    edit = h.child("queueRenameEdit")
    edit.setText("gol")
    QTest.keyClick(edit, Qt.Key.Key_Return)
    assert h.session.queue.get(first).name == "gol.mkv"


def test_an_unusable_name_keeps_the_editor_open(harness) -> None:
    h = harness()
    _, first, _ = two_clips(h)
    h.window.queue_panel.select(first)
    QTest.keyClick(h.window, Qt.Key.Key_F2)
    edit = h.child("queueRenameEdit")
    edit.setText("a/b")
    QTest.keyClick(edit, Qt.Key.Key_Return)
    assert h.session.queue.get(first).name == "clip_01_stream.mkv"
    assert h.window.findChild(QLineEdit, "queueRenameEdit") is not None
    assert "can't be used" in h.child("statusLabel").text()


# ---------------------------------------------------------------- edit range


def test_edit_range_loads_and_updates_the_entry(harness) -> None:
    h = harness()
    _, first, _ = two_clips(h)
    h.session.set_range(50, 60)  # the draft
    h.window.edit_queued_cut(first)
    assert h.child("startEdit").text() == "00:00:10.000"
    assert h.child("endEdit").text() == "00:00:20.000"
    assert h.child("addToQueueButton").text() == "Update clip 01"
    assert not h.child("cancelEditButton").isHidden()
    h.session.set_range(10, 25)
    click(h.child("addToQueueButton"))
    assert h.session.queue.get(first).end == 25
    assert (h.session.start, h.session.end) == (50, 60)
    assert h.child("addToQueueButton").text() == "Add to queue"
    assert h.child("cancelEditButton").isHidden()


def test_esc_cancels_the_edit_and_restores_the_draft(harness) -> None:
    h = harness()
    _, first, _ = two_clips(h)
    h.session.set_range(50, 60)
    h.window.edit_queued_cut(first)
    h.session.set_range(10, 25)
    QTest.keyClick(h.window, Qt.Key.Key_Escape)
    assert h.session.queue.get(first).end == 20
    assert (h.session.start, h.session.end) == (50, 60)
    assert h.child("cutAllButton").isEnabled()


def test_cut_all_is_blocked_while_editing(harness) -> None:
    h = harness()
    _, first, _ = two_clips(h)
    h.window.edit_queued_cut(first)
    assert not h.child("cutAllButton").isEnabled()
    assert "Finish editing" in h.child("cutAllButton").toolTip()


# ---------------------------------------------------------------- cut all


def test_cut_all_runs_the_jobs_one_after_another(harness) -> None:
    h = harness()
    two_clips(h)
    click(h.child("cutAllButton"))
    assert len(h.runner.jobs) == 1
    assert "Clip 1 of 2" in h.child("statusLabel").text()
    assert not h.child("addToQueueButton").isEnabled()
    assert not h.child("queueList").isEnabled()
    assert not h.child("timeline").isEnabled()
    assert not h.child("playButton").isEnabled()
    finish_job(h)
    assert len(h.runner.jobs) == 2
    finish_job(h)
    assert len(h.runner.jobs) == 2
    assert [c.state for c in h.session.queue.ordered()] == [QueuedCutState.DONE] * 2
    assert "2 of 2" in h.child("statusLabel").text()
    assert not h.child("showInFolderButton").isHidden()
    assert h.child("cutAllButton").text() == "Cut all (0)"
    assert not h.child("cutAllButton").isEnabled()
    assert h.child("addToQueueButton").isEnabled()


def test_a_failed_entry_does_not_stop_the_run(harness) -> None:
    h = harness()
    _, first, second = two_clips(h)
    click(h.child("cutAllButton"))
    finish_job(h, CutStatus.FAILED, tail="boom\nbad thing")
    finish_job(h)
    assert h.session.queue.get(first).state is QueuedCutState.FAILED
    assert h.session.queue.get(second).state is QueuedCutState.DONE
    _, item = row_item(h, first)
    assert "bad thing" in item.toolTip()
    assert h.dialogs.errors == []
    assert "Failed: 01" in h.child("statusLabel").text()
    assert h.child("cutAllButton").text() == "Cut all (1)"


def test_cancel_skips_the_rest(harness) -> None:
    h = harness()
    two_clips(h)
    click(h.child("cutAllButton"))
    finish_job(h, CutStatus.CANCELLED)
    assert len(h.runner.jobs) == 1
    assert [c.state for c in h.session.queue.ordered()] == [QueuedCutState.PENDING] * 2
    assert "Cancelled" in h.child("statusLabel").text()


def test_existing_files_are_asked_about_once(harness) -> None:
    h = harness()
    source, _, _ = two_clips(h)
    (source.parent / "clip_01_stream.mkv").write_bytes(b"old")
    (source.parent / "clip_02_stream.mkv").write_bytes(b"old")
    h.dialogs.overwrite_all_answer = False
    click(h.child("cutAllButton"))
    assert h.dialogs.overwrite_all_prompts == [
        [source.parent / "clip_01_stream.mkv", source.parent / "clip_02_stream.mkv"]
    ]
    assert h.runner.jobs == []
    h.dialogs.overwrite_all_answer = True
    click(h.child("cutAllButton"))
    assert len(h.runner.jobs) == 1
    assert len(h.dialogs.overwrite_all_prompts) == 2


def test_duplicate_names_block_the_run(harness) -> None:
    h = harness()
    _, first, second = two_clips(h)
    h.session.rename_queued_cut(first, "same")
    h.session.rename_queued_cut(second, "same")
    click(h.child("cutAllButton"))
    assert h.runner.jobs == []
    assert "same file name" in h.child("statusLabel").text()


def test_the_subfolder_checkbox_puts_the_clips_in_a_new_folder(harness, qtbot) -> None:
    h = harness()
    source, _, _ = two_clips(h)
    with qtbot.waitSignal(h.window.queue_subfolder_changed, timeout=1000) as signal:
        h.child("queueSubfolderCheck").setChecked(True)
    assert signal.args == [True]
    assert h.child("queueSubfolderEdit").text() == "stream_clips"
    click(h.child("cutAllButton"))
    assert h.runner.jobs[0].final_output.parent == source.parent / "stream_clips"


def test_change_folder_stops_following_the_output_field(harness) -> None:
    h = harness()
    source, _, _ = two_clips(h)
    h.dialogs.next_folder = h.tmp / "elsewhere"
    click(h.child("queueFolderButton"))
    assert h.dialogs.folder_suggestions == [source.parent]
    h.session.set_output(h.tmp / "other" / "clip.mkv")
    click(h.child("cutAllButton"))
    assert h.runner.jobs[0].final_output.parent == h.tmp / "elsewhere"


def test_the_folder_follows_the_output_field_by_default(harness) -> None:
    h = harness()
    two_clips(h)
    h.session.set_output(h.tmp / "other" / "clip.mkv")
    click(h.child("cutAllButton"))
    assert h.runner.jobs[0].final_output.parent == h.tmp / "other"


# ---------------------------------------------------------------- the source to the trash


def test_the_source_goes_to_the_trash_after_a_fully_saved_run(harness) -> None:
    h = harness()
    source, _, _ = two_clips(h)
    h.window.set_trash_source(True)
    click(h.child("cutAllButton"))
    h.window.trash_check.setChecked(False)  # too late: decided at the start
    finish_job(h)
    assert h.trash.calls == []
    finish_job(h)
    assert h.trash.calls == [source]


def test_the_source_stays_when_one_clip_failed(harness) -> None:
    h = harness()
    two_clips(h)
    h.window.set_trash_source(True)
    click(h.child("cutAllButton"))
    finish_job(h, CutStatus.FAILED)
    finish_job(h)
    assert h.trash.calls == []
    assert h.player.unloads == 0


# ---------------------------------------------------------------- leaving the source


def test_opening_another_file_asks_when_cuts_are_pending(harness) -> None:
    h = harness()
    source, _, _ = two_clips(h)
    other = h.make_source("other.mp4")
    h.dialogs.discard_answer = False
    h.window.open_file(other)
    assert h.dialogs.discard_prompts == [2]
    assert h.session.source == source
    assert len(h.session.queue.cuts) == 2
    h.dialogs.discard_answer = True
    h.window.open_file(other)
    h.settle()
    assert h.session.source == other
    assert h.session.queue.cuts == ()
    assert h.child("queuePanel").isHidden()


def test_close_asks_too_but_not_when_everything_is_done(harness) -> None:
    h = harness()
    two_clips(h)
    h.dialogs.discard_answer = False
    h.window.close_file()
    assert h.dialogs.discard_prompts == [2]
    assert h.session.source is not None
    click(h.child("cutAllButton"))
    finish_job(h)
    finish_job(h)
    h.window.close_file()
    assert h.dialogs.discard_prompts == [2]
    assert h.session.source is None


def test_a_single_cut_leaves_the_queue_alone(harness) -> None:
    h = harness()
    _, first, _ = two_clips(h)
    h.session.set_range(50, 60)
    click(h.child("cutButton"))
    assert not h.child("queueList").isEnabled()
    job = h.runner.jobs[-1]
    job.final_output.write_bytes(b"x")
    h.runner.finish(result(CutStatus.SUCCEEDED, job.final_output))
    assert len(h.session.queue.cuts) == 2
    assert h.session.queue.get(first).state is QueuedCutState.PENDING


def test_double_clicking_a_row_edits_its_range(harness) -> None:
    h = harness()
    _, first, _ = two_clips(h)
    lst, item = row_item(h, first)
    row = lst.itemWidget(item)
    click(row)  # a real double-click is a click first, then the second press
    QTest.mouseDClick(row, Qt.MouseButton.LeftButton)
    assert h.child("addToQueueButton").text() == "Update clip 01"
    assert h.child("endEdit").text() == "00:00:20.000"


def test_the_menu_removes_and_shows_a_saved_clip(harness, qtbot) -> None:
    h = harness()
    _, first, second = two_clips(h)
    click(h.child("cutAllButton"))
    finish_job(h)
    finish_job(h)
    lst, item = row_item(h, first)
    row = lst.itemWidget(item)
    assert row.show_action.isEnabled()
    with qtbot.waitSignal(h.window.show_in_folder_requested, timeout=1000) as signal:
        row.show_action.trigger()
    assert signal.args == [h.session.queue.get(first).saved]
    row.remove_action.trigger()
    assert [c.number for c in h.session.queue.cuts] == [second]


def test_renaming_a_done_entry_makes_it_pending_again(harness) -> None:
    h = harness()
    _, first, _ = two_clips(h)
    click(h.child("cutAllButton"))
    finish_job(h)
    finish_job(h)
    h.session.rename_queued_cut(first, "again")
    assert h.session.queue.get(first).state is QueuedCutState.PENDING
    assert h.child("cutAllButton").text() == "Cut all (1)"
