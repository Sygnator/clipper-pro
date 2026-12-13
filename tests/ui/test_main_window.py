from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QAction, QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest

from tests.support.builders import media_info
from tests.support.phase import require

session_mod = require("clipper.core.session", phase=2)
runner_mod = require("clipper.core.ffmpeg.runner", phase=2)
probe = require("clipper.core.ffmpeg.probe", phase=2)
timecode = require("clipper.core.timecode", phase=2)
readiness_mod = require("clipper.core.ffmpeg.readiness", phase=2)

CutMode, CutStatus, CutResult = session_mod.CutMode, runner_mod.CutStatus, runner_mod.CutResult

pytestmark = [pytest.mark.phase(2)]


def commit(edit, text: str) -> None:
    """Type into a field and press Enter.

    Non-ASCII text is pasted with setText(): QTest.keyClicks() kills the process on
    non-ASCII characters (PySide6 6.8.3, Windows, exit code 127).
    """
    edit.setFocus()
    if text.isascii():
        edit.selectAll()
        QTest.keyClick(edit, Qt.Key.Key_Delete)
        QTest.keyClicks(edit, text)
    else:
        edit.setText(text)
        edit.setModified(True)
    QTest.keyClick(edit, Qt.Key.Key_Return)


def click(widget) -> None:
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def drop(window, paths: list[Path]) -> None:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    pos = QPointF(window.width() / 2, window.height() / 2)
    enter = QDragEnterEvent(pos.toPoint(), Qt.DropAction.CopyAction, mime,
                            Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)  # fmt: skip
    window.dragEnterEvent(enter)
    assert enter.isAccepted()
    window.dropEvent(
        QDropEvent(
            pos,
            Qt.DropAction.CopyAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )


def result(status, output: Path | None = None, tail: str = "", code: int | None = 0):
    return CutResult(status=status, output=output, exit_code=code, stderr_tail=tail)


# ------------------------------------------------------------------------ start-up


@pytest.mark.req("F5")
def test_initial_state(harness) -> None:
    h = harness()
    assert "Clipper Pro" in h.window.windowTitle()
    assert not h.child("cutButton").isEnabled()
    assert not h.child("cancelButton").isEnabled()
    assert h.child("progressBar").value() == h.child("progressBar").minimum()
    assert not h.child("ffmpegMissingBanner").isVisible()
    assert h.dialogs.errors == []


@pytest.mark.req("F13", "A10")
def test_missing_ffmpeg_shows_a_banner_not_a_modal(harness) -> None:
    h = harness(tools_found=False)
    assert h.child("ffmpegMissingBanner").isVisible()
    assert h.dialogs.errors == []  # does not block start-up
    h.load()
    assert not h.child("cutButton").isEnabled()


def banner_for(harness, ffmpeg) -> str:
    h = harness(ffmpeg=ffmpeg)
    banner = h.child("ffmpegMissingBanner")
    assert banner.isVisible()
    return banner.text()


@pytest.mark.req("F13", "A10")
def test_banner_names_the_places_searched(harness) -> None:
    text = banner_for(harness, readiness_mod.NotFound((r"C:\one", "PATH")))
    assert "not found" in text
    assert r"C:\one, PATH" in text


@pytest.mark.req("F13", "F14")
def test_banner_says_when_ffmpeg_is_too_old(harness) -> None:
    path = Path("C:/old/ffmpeg.exe")
    text = banner_for(harness, readiness_mod.Unsupported(path, (5, 1), "5.1.2"))
    assert "5.1" in text
    assert "6.0 or newer" in text
    assert str(path) in text
    assert "not found" not in text


@pytest.mark.req("F13", "F14")
def test_banner_says_when_ffmpeg_does_not_run(harness) -> None:
    path = Path("C:/bad/ffmpeg.exe")
    text = banner_for(harness, readiness_mod.DoesNotRun(path))
    assert "does not run" in text
    assert str(path) in text
    assert "not found" not in text


# --------------------------------------------------------------------------- loading


@pytest.mark.req("F1", "F4", "F5")
def test_open_button_uses_the_file_dialog(harness) -> None:
    h = harness()
    h.dialogs.next_source = h.make_source("wybrany.mkv")
    h.prober.auto = media_info(30)
    click(h.child("openButton"))
    assert h.session.source is None  # the answer comes from the event loop
    h.settle()
    assert h.session.source == h.dialogs.next_source
    assert h.prober.calls == [h.dialogs.next_source]


@pytest.mark.req("F1")
def test_cancelled_file_dialog_changes_nothing(harness) -> None:
    h = harness()
    h.dialogs.next_source = None
    click(h.child("openButton"))
    assert h.prober.calls == []
    assert h.session.source is None


@pytest.mark.req("F4", "F5", "F7")
def test_loading_fills_every_view(harness) -> None:
    h = harness()
    src = h.load(duration=83.25)
    assert h.child("startEdit").text() == "00:00:00.000"
    assert h.child("endEdit").text() == "00:01:23.250"
    assert Path(h.child("outputEdit").text()) == src.with_name("clip_film wakacyjny.mp4")
    assert h.player.loaded == [src]
    assert h.child("timeline").range() == (0.0, 83.25)
    assert h.child("cutButton").isEnabled()


@pytest.mark.req("A9", "F4")
def test_probe_is_asynchronous_and_status_says_so(harness) -> None:
    h = harness()
    src = h.make_source()
    h.window.open_file(src)  # prober has no answer yet
    assert h.prober.calls == [src]
    assert h.session.source is None
    assert h.child("statusLabel").text()  # e.g. "Reading video…"
    assert not h.child("cutButton").isEnabled()
    h.prober.succeed(media_info(10))
    assert h.session.source == src
    assert h.child("cutButton").isEnabled()


@pytest.mark.req("A9", "F12")
def test_probe_failure_shows_stderr_and_keeps_previous_file(harness) -> None:
    h = harness()
    first = h.load(50, "first.mp4")
    broken = h.make_source("broken.mp4")
    h.prober.auto = None
    h.window.open_file(broken)
    h.prober.fail(probe.ProbeError("ffprobe failed", stderr="moov atom not found"))
    assert len(h.dialogs.errors) == 1
    assert "moov atom not found" in h.dialogs.errors[0][2]
    assert h.session.source == first


@pytest.mark.req("A9")
def test_a_late_probe_answer_for_a_previous_file_is_ignored(harness) -> None:
    h = harness()
    first, second = h.make_source("first.mp4"), h.make_source("second.mp4")
    h.window.open_file(first)
    h.window.open_file(second)
    h.prober.succeed(media_info(10))  # first's answer, after second was opened
    assert h.session.source is None
    assert h.player.loaded == []
    assert not h.child("cutButton").isEnabled()  # still reading second
    h.prober.succeed(media_info(20))
    assert h.session.source == second
    assert h.player.loaded == [second]


@pytest.mark.req("F3")
def test_missing_file_is_reported_without_probing(harness, tmp_path: Path) -> None:
    h = harness()
    h.window.open_file(tmp_path / "does not exist.mp4")
    assert h.prober.calls == []
    assert len(h.dialogs.errors) == 1


@pytest.mark.req("F3")
def test_relative_paths_are_resolved(harness, monkeypatch: pytest.MonkeyPatch) -> None:
    h = harness()
    src = h.make_source("rel.mp4")
    monkeypatch.chdir(src.parent)
    h.prober.auto = media_info(10)
    h.window.open_file(Path("rel.mp4"))
    h.settle()
    assert h.prober.calls == [src.resolve()]
    assert h.session.source == src.resolve()


@pytest.mark.req("F2")
def test_drop_opens_only_the_first_file(harness) -> None:
    h = harness()
    first = h.make_source("folder ze spacją/zażółć 1.mp4")
    second = h.make_source("second.mp4")
    h.prober.auto = media_info(10)
    assert h.window.acceptDrops()
    drop(h.window, [first, second])
    assert h.prober.calls == [first]


# ----------------------------------------------------------------------- time fields


@pytest.mark.req("F6", "F7")
def test_enter_commits_and_normalises_a_time(harness) -> None:
    h = harness()
    h.load(100)
    commit(h.child("startEdit"), "1:02,5")
    assert h.session.start == 62.5
    assert h.child("startEdit").text() == "00:01:02.500"
    assert h.child("timeline").range()[0] == 62.5


@pytest.mark.req("F6")
def test_focus_out_commits(harness, qtbot) -> None:
    h = harness()
    h.load(100)
    end = h.child("endEdit")
    end.setFocus()
    end.selectAll()
    QTest.keyClicks(end, "42")
    h.child("startEdit").setFocus()
    qtbot.waitUntil(lambda: h.session.end == 42.0, timeout=2_000)
    assert end.text() == "00:00:42.000"


@pytest.mark.req("F6")
def test_typed_times_clamp_to_the_video(harness) -> None:
    h = harness()
    h.load(100)
    commit(h.child("endEdit"), "5:00")
    assert h.session.end == 100.0
    assert h.child("endEdit").text() == "00:01:40.000"


@pytest.mark.req("F7")
def test_invalid_text_is_flagged_and_not_applied(harness) -> None:
    h = harness()
    h.load(100)
    start = h.child("startEdit")
    commit(start, "abc")
    assert start.property("invalid") is True
    assert h.session.start == 0.0
    assert not h.child("cutButton").isEnabled()
    commit(start, "10")
    assert start.property("invalid") is False
    assert h.child("cutButton").isEnabled()


@pytest.mark.req("A3", "F6")
def test_inverted_range_disables_cut_instead_of_clamping(harness) -> None:
    h = harness()
    h.load(100)
    commit(h.child("endEdit"), "40")
    commit(h.child("startEdit"), "50")
    assert (h.session.start, h.session.end) == (50.0, 40.0)
    assert not h.child("cutButton").isEnabled()
    commit(h.child("endEdit"), "60")
    assert h.child("cutButton").isEnabled()


@pytest.mark.req("A3", "A4", "F6")
def test_cut_commits_both_fields_atomically(harness) -> None:
    """Regression for A3: range 0-10, type start=20 and end=30, press Cut -> clip 20-30."""
    h = harness()
    h.load(100)
    commit(h.child("endEdit"), "10")
    for name, text in (("startEdit", "20"), ("endEdit", "30")):  # pasted, not committed
        h.child(name).setText(text)
        h.child(name).setModified(True)
    click(h.child("cutButton"))
    assert len(h.runner.jobs) == 1
    argv = h.runner.jobs[0].argv
    assert argv[argv.index("-ss") + 1] == "20.000"
    assert argv[argv.index("-t") + 1] == "10.000"


@pytest.mark.req("A4", "F7")
def test_unparseable_field_blocks_the_cut(harness) -> None:
    h = harness()
    h.load(100)
    h.child("startEdit").setText("12:xx")
    h.child("startEdit").setModified(True)
    click(h.child("cutButton"))
    assert h.runner.jobs == []
    assert h.child("startEdit").property("invalid") is True


# ---------------------------------------------------------------------------- output


@pytest.mark.req("F8")
def test_save_as_dialog_sets_the_output(harness) -> None:
    h = harness()
    src = h.load()
    h.dialogs.next_output = h.tmp / "inne" / "wynik.mkv"
    click(h.child("saveAsButton"))
    assert h.dialogs.output_suggestions == [src.with_name("clip_film wakacyjny.mp4")]
    assert h.session.output == h.dialogs.next_output
    assert Path(h.child("outputEdit").text()) == h.dialogs.next_output


@pytest.mark.req("F8")
def test_typed_output_path(harness) -> None:
    h = harness()
    h.load()
    target = h.tmp / "ręcznie.mp4"
    commit(h.child("outputEdit"), str(target))
    assert h.session.output == target
    commit(h.child("outputEdit"), "")
    assert not h.child("cutButton").isEnabled()


@pytest.mark.req("F8")
def test_relative_output_is_next_to_the_source(harness) -> None:
    h = harness()
    src = h.load()
    commit(h.child("outputEdit"), "klip.mp4")
    assert h.session.output == src.parent / "klip.mp4"
    assert h.child("outputEdit").text() == str(src.parent / "klip.mp4")


@pytest.mark.req("F8")
def test_output_folder_disables_cut_with_a_reason(harness) -> None:
    h = harness()
    h.load()
    commit(h.child("outputEdit"), str(h.tmp))
    assert not h.child("cutButton").isEnabled()
    assert h.child("problemLabel").text() != ""


@pytest.mark.req("A5")
def test_output_equal_to_source_disables_cut(harness) -> None:
    h = harness()
    src = h.load()
    commit(h.child("outputEdit"), str(src))
    assert not h.child("cutButton").isEnabled()
    click(h.child("cutButton"))
    assert h.runner.jobs == []


@pytest.mark.req("F8")
@pytest.mark.parametrize(("answer", "started"), [(True, 1), (False, 0)])
def test_existing_output_asks_before_overwriting(harness, answer: bool, started: int) -> None:
    h = harness()
    src = h.load()
    existing = src.with_name("clip_film wakacyjny.mp4")
    existing.write_bytes(b"OLD")
    h.dialogs.overwrite_answer = answer
    click(h.child("cutButton"))
    assert h.dialogs.overwrite_prompts == [existing]
    assert len(h.runner.jobs) == started


@pytest.mark.req("F8")
def test_no_overwrite_prompt_for_a_new_file(harness) -> None:
    h = harness()
    h.load()
    click(h.child("cutButton"))
    assert h.dialogs.overwrite_prompts == []
    assert len(h.runner.jobs) == 1


@pytest.mark.req("F15", "F8")
def test_mode_selector_drives_the_job(harness) -> None:
    h = harness()
    h.load()
    combo = h.child("modeCombo")
    combo.setCurrentIndex(combo.findData(CutMode.ACCURATE))
    assert h.session.mode is CutMode.ACCURATE
    click(h.child("cutButton"))
    assert "libx264" in h.runner.jobs[0].argv


# ------------------------------------------------------------------------- running


@pytest.mark.req("F10", "F11")
def test_running_state_and_progress(harness) -> None:
    h = harness()
    h.load()
    click(h.child("cutButton"))
    assert not h.child("cutButton").isEnabled()
    assert h.child("cancelButton").isEnabled()
    assert not h.child("openButton").isEnabled()
    bar = h.child("progressBar")
    h.runner.progress.emit(0.5)
    assert (bar.value() - bar.minimum()) / (bar.maximum() - bar.minimum()) == pytest.approx(
        0.5, abs=0.01
    )
    assert h.child("statusLabel").text()


@pytest.mark.req("F9", "F10")
def test_success_reports_the_output_path(harness) -> None:
    h = harness()
    h.load()
    click(h.child("cutButton"))
    out = h.runner.jobs[0].final_output
    h.runner.progress.emit(1.0)
    h.runner.finish(result(CutStatus.SUCCEEDED, out))
    assert h.dialogs.errors == []
    assert str(out) in h.child("statusLabel").text()
    assert not h.child("showInFolderButton").isHidden()
    requested = []
    h.window.show_in_folder_requested.connect(requested.append)
    click(h.child("showInFolderButton"))
    assert requested == [out]
    assert h.child("cutButton").isEnabled()
    assert not h.child("cancelButton").isEnabled()
    assert h.child("openButton").isEnabled()


@pytest.mark.req("F9", "F10")
def test_success_flashes_the_taskbar(harness, monkeypatch) -> None:
    import clipper.ui.main_window as main_window

    alerts = []

    class FakeApplication:
        @staticmethod
        def alert(widget, duration=0) -> None:
            alerts.append(widget)

    monkeypatch.setattr(main_window, "QApplication", FakeApplication)
    h = harness()
    h.load()
    click(h.child("cutButton"))
    h.runner.finish(result(CutStatus.SUCCEEDED, h.runner.jobs[0].final_output))
    assert alerts == [h.window]


@pytest.mark.req("F11", "F12")
def test_show_in_folder_only_after_success(harness) -> None:
    h = harness()
    h.load()
    button = h.child("showInFolderButton")
    assert button.isHidden()
    click(h.child("cutButton"))
    h.runner.finish(result(CutStatus.SUCCEEDED, h.runner.jobs[-1].final_output))
    assert not button.isHidden()
    click(h.child("cutButton"))
    assert button.isHidden()
    h.runner.finish(result(CutStatus.FAILED, tail="x", code=1))
    assert button.isHidden()
    click(h.child("cutButton"))
    h.runner.finish(result(CutStatus.CANCELLED, code=None))
    assert button.isHidden()
    click(h.child("cutButton"))
    h.runner.finish(result(CutStatus.SUCCEEDED, h.runner.jobs[-1].final_output))
    assert not button.isHidden()
    h.load(name="drugi.mp4")
    assert button.isHidden()


@pytest.mark.req("A1", "F11")
def test_cancel_shows_no_error(harness) -> None:
    """Regression for A1: cancelling used to end with a 'Błąd ffmpeg' dialog."""
    h = harness()
    h.load()
    click(h.child("cutButton"))
    click(h.child("cancelButton"))
    assert h.runner.cancel_calls == 1
    h.runner.finish(result(CutStatus.CANCELLED, code=None))
    assert h.dialogs.errors == []
    assert h.child("showInFolderButton").isHidden()
    assert h.child("statusLabel").text()
    assert h.child("progressBar").value() == h.child("progressBar").minimum()
    assert h.child("cutButton").isEnabled()
    assert not h.child("cancelButton").isEnabled()


@pytest.mark.req("F12")
def test_failure_shows_the_stderr_tail(harness) -> None:
    h = harness()
    h.load()
    click(h.child("cutButton"))
    tail = "\n".join(f"line {i}" for i in range(20))
    h.runner.finish(result(CutStatus.FAILED, tail=tail, code=1))
    assert len(h.dialogs.errors) == 1
    assert h.dialogs.errors[0][2] == tail
    assert h.child("cutButton").isEnabled()


@pytest.mark.req("F12")
def test_failure_hint_follows_the_job_mode(harness) -> None:
    h = harness()
    h.load()
    click(h.child("cutButton"))  # the default Fast mode
    h.session.set_mode(CutMode.ACCURATE)  # the combo is disabled while cutting
    h.runner.finish(result(CutStatus.FAILED, tail="x", code=1))
    assert "try Accurate mode" in h.dialogs.errors[-1][1]


@pytest.mark.req("F11")
def test_escape_cancels_a_running_cut(harness) -> None:
    h = harness()
    h.load()
    click(h.child("cutButton"))
    QTest.keyClick(h.window, Qt.Key.Key_Escape)
    assert h.runner.cancel_calls == 1


@pytest.mark.req("A2", "F11")
def test_closing_while_idle_does_not_ask(harness) -> None:
    h = harness()
    h.load()
    h.window.show()
    h.window.close()
    assert h.dialogs.quit_prompts == 0
    assert not h.window.isVisible()


@pytest.mark.req("A2", "F11")
def test_closing_during_a_cut_can_be_refused(harness) -> None:
    h = harness()
    h.dialogs.quit_answer = False
    h.load()
    click(h.child("cutButton"))
    h.window.show()
    h.window.close()
    assert h.dialogs.quit_prompts == 1
    assert h.runner.cancel_calls == 0
    assert h.window.isVisible()


@pytest.mark.req("A2", "F11")
def test_closing_during_a_cut_cancels_then_closes(harness) -> None:
    h = harness()
    h.load()
    click(h.child("cutButton"))
    h.window.show()
    h.window.close()
    assert h.runner.cancel_calls == 1
    assert h.window.isVisible()  # waits for the runner to clean up
    h.window.close()  # a second request while waiting neither asks nor closes
    assert h.dialogs.quit_prompts == 1
    assert h.window.isVisible()
    h.runner.finish(result(CutStatus.CANCELLED, code=None))
    assert not h.window.isVisible()
    assert h.dialogs.errors == []
    assert h.child("showInFolderButton").isHidden()


# ---------------------------------------------------------------- player + shortcuts


@pytest.mark.req("F17")
def test_shortcuts_drive_the_player_and_range(harness) -> None:
    h = harness()
    h.load(100)
    timeline = h.child("timeline")
    timeline.setFocus()
    QTest.keyClick(timeline, Qt.Key.Key_Space)
    assert h.player.playing
    QTest.keyClick(timeline, Qt.Key.Key_Space)
    assert not h.player.playing
    QTest.keyClick(timeline, Qt.Key.Key_Right)
    QTest.keyClick(timeline, Qt.Key.Key_Left)
    assert h.player.steps == [1, -1]
    h.player.move_to(12.0)
    QTest.keyClick(timeline, Qt.Key.Key_I)
    h.player.move_to(30.0)
    QTest.keyClick(timeline, Qt.Key.Key_O)
    assert (h.session.start, h.session.end) == (12.0, 30.0)
    assert h.child("startEdit").text() == "00:00:12.000"
    QTest.keyClick(timeline, Qt.Key.Key_Home)
    assert h.player.seeks[-1] == 12.0
    QTest.keyClick(timeline, Qt.Key.Key_End)
    assert h.player.seeks[-1] == 30.0


@pytest.mark.req("F17", "F18", "N2")
def test_range_is_locked_during_a_cut(harness) -> None:
    h = harness()
    h.load(100)
    click(h.child("cutButton"))
    assert not h.child("timeline").isEnabled()
    h.player.move_to(12.0)
    QTest.keyClick(h.window, Qt.Key.Key_I)
    QTest.keyClick(h.window, Qt.Key.Key_O)
    assert (h.session.start, h.session.end) == (0.0, 100.0)
    seeks = list(h.player.seeks)
    QTest.keyClick(h.window, Qt.Key.Key_Home)
    QTest.keyClick(h.window, Qt.Key.Key_End)
    assert h.player.seeks == seeks
    QTest.keyClick(h.window, Qt.Key.Key_Space)
    assert not h.player.playing
    QTest.keyClick(h.window, Qt.Key.Key_Escape)  # cancelling still works
    assert h.runner.cancel_calls == 1


@pytest.mark.req("A4", "F6")
def test_set_to_playhead_replaces_invalid_text(harness) -> None:
    h = harness()
    h.load(100)
    commit(h.child("startEdit"), "abc")
    assert h.child("startEdit").property("invalid") is True
    h.player.move_to(0.0)
    click(h.child("setStartButton"))
    assert h.child("startEdit").text() == "00:00:00.000"
    assert h.child("startEdit").property("invalid") is False
    assert h.child("cutButton").isEnabled()


@pytest.mark.req("F17", "F7")
def test_letters_typed_in_a_field_are_not_shortcuts(harness) -> None:
    h = harness()
    h.load(100)
    h.player.move_to(50.0)
    start = h.child("startEdit")
    start.setFocus()
    QTest.keyClick(start, Qt.Key.Key_I)
    assert h.session.start == 0.0  # 'I' went into the field, not to "set in-point"


@pytest.mark.req("F17", "F18")
def test_playhead_follows_the_player(harness) -> None:
    h = harness()
    h.load(100)
    h.player.move_to(33.3)
    assert h.child("timeline").playhead() == pytest.approx(33.3)


# --------------------------------------------------------- external opens (phase 4)


@pytest.mark.phase(4)
@pytest.mark.req("F19")
def test_external_open_loads_the_last_file_when_idle(harness) -> None:
    h = harness()
    a, b = h.make_source("a.mp4"), h.make_source("b.mp4")
    h.prober.auto = media_info(10)
    h.window.open_external([str(a), str(b)])
    h.settle()
    assert h.session.source == b


@pytest.mark.phase(4)
@pytest.mark.req("F19")
def test_external_open_during_a_cut_does_not_interrupt_it(harness) -> None:
    h = harness()
    first = h.load()
    click(h.child("cutButton"))
    other = h.make_source("other.mp4")
    h.window.open_external([str(other)])
    assert h.session.source == first
    assert h.runner.cancel_calls == 0
    assert h.child("statusLabel").text()  # tells the user why the file was not opened


# ----------------------------------------------------------------------- phase 3


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A11")
def test_keyframes_arrive_in_the_background_and_predict_the_fast_start(harness) -> None:
    h = harness()
    h.load(10)
    assert h.keyframer.calls == [h.session.source]
    timeline, label = h.child("timeline"), h.child("effectiveStartLabel")
    commit(h.child("startEdit"), "5")
    assert timeline.keyframes() == ()
    assert label.text() == ""  # nothing is predicted before the scan ends
    assert h.child("cutButton").isEnabled()  # and cutting doesn't wait for it

    h.keyframer.succeed((0.0, 2.0, 4.0, 6.0, 8.0))
    assert timeline.keyframes() == (0.0, 2.0, 4.0, 6.0, 8.0)
    assert "00:00:04.000" in label.text()
    commit(h.child("startEdit"), "4")
    assert label.text() == ""  # starting on a keyframe: nothing to warn about
    commit(h.child("startEdit"), "5")
    h.session.set_mode(CutMode.ACCURATE)
    assert label.text() == ""


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_no_scan_when_the_probe_already_has_keyframes(harness) -> None:
    h = harness()
    h.load(10, keyframes=(0.0, 5.0))
    assert h.keyframer.calls == []


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_late_keyframes_of_a_previous_file_are_ignored(harness) -> None:
    h = harness()
    h.load(10)
    h.load(20, name="drugi film.mp4")
    h.keyframer.succeed((0.0, 1.0))  # the first file's scan answers late
    assert h.child("timeline").keyframes() == ()
    h.keyframer.succeed((0.0, 5.0))
    assert h.child("timeline").keyframes() == (0.0, 5.0)


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_a_failed_keyframe_scan_is_quiet(harness) -> None:
    h = harness()
    h.load(10)
    h.keyframer.fail(probe.ProbeError("ffprobe failed", stderr="boom"))
    assert h.dialogs.errors == []
    assert h.child("cutButton").isEnabled()


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A11")
def test_snap_toggle_needs_fast_mode_and_keyframes(harness) -> None:
    h = harness()
    h.load(10)
    snap = h.child("snapCheck")
    assert not snap.isEnabled()
    h.keyframer.succeed((0.0, 2.0))
    assert snap.isEnabled()
    click(snap)
    assert h.child("timeline").snap_to_keyframes()
    h.session.set_mode(CutMode.ACCURATE)
    assert not snap.isEnabled()
    h.session.set_mode(CutMode.FAST_COPY)
    click(h.child("cutButton"))
    assert h.runner.is_running()
    assert not snap.isEnabled()  # locked during a cut like the rest of the range controls


@pytest.mark.req("F23")
def test_settings_menu_asks_for_settings_and_is_off_during_a_cut(harness, qtbot) -> None:
    from PySide6.QtGui import QAction

    h = harness()
    action = h.window.findChild(QAction, "settingsAction")
    assert action is not None
    with qtbot.waitSignal(h.window.settings_requested, timeout=1000):
        action.trigger()
    h.load()
    click(h.child("cutButton"))
    assert not action.isEnabled()
    h.runner.finish(result(CutStatus.CANCELLED, code=None))
    assert action.isEnabled()


@pytest.mark.req("F1")
def test_ctrl_o_opens_the_file_dialog(harness) -> None:
    h = harness()
    h.dialogs.next_source = h.make_source()
    QTest.keyClick(h.window, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)
    assert len(h.prober.calls) == 1


@pytest.mark.req("F17")
def test_shift_arrows_seek_a_second_and_ctrl_enter_cuts(harness) -> None:
    h = harness()
    h.load(100)
    h.player.move_to(10.0)
    QTest.keyClick(h.window, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert h.player.seeks[-1] == 11.0
    QTest.keyClick(h.window, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
    assert h.player.seeks[-1] == 10.0
    QTest.keyClick(h.window, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    assert len(h.runner.jobs) == 1


# ---------------------------------------------------------------- shortcuts window


def window_shortcuts(window) -> set[str]:
    """Every menu shortcut, written as in the README (arrows as ←/→)."""
    from PySide6.QtGui import QKeySequence

    found = set()
    for menu in window._menus:
        for action in menu.actions():
            if not action.shortcut().isEmpty():
                text = action.shortcut().toString(QKeySequence.SequenceFormat.PortableText)
                found.add(text.replace("Left", "←").replace("Right", "→"))
    return found


@pytest.mark.req("F17")
def test_f1_opens_a_list_of_every_shortcut(harness) -> None:
    from PySide6.QtWidgets import QDialog, QLabel

    h = harness()
    assert "F1" in h.child("dropHint").text()
    QTest.keyClick(h.window, Qt.Key.Key_F1)
    dialog = h.window.findChild(QDialog, "shortcutsDialog")
    assert dialog is not None
    assert dialog.isVisible()
    assert not dialog.isModal()  # a cheat sheet that can stay open
    text = dialog.findChild(QLabel, "shortcutsTable").text()
    for title, rows in h.window.shortcut_sections():
        assert title in text
        for keys, what in rows:
            assert keys in text
            assert what in text
    assert "Ctrl+Enter" in text
    assert "Ctrl+wheel" in text  # the mouse gestures no menu can show
    dialog.close()
    QTest.keyClick(h.window, Qt.Key.Key_F1)
    assert h.window.findChildren(QDialog, "shortcutsDialog") == [dialog]
    assert dialog.isVisible()


@pytest.mark.req("F17")
def test_hints_name_the_real_shortcuts(harness) -> None:
    h = harness()
    assert h.child("playButton").toolTip().endswith("(Space)")
    assert h.child("frameBackButton").toolTip().endswith("(←)")
    assert h.child("setStartButton").text().endswith("(I)")
    assert h.child("setEndButton").text().endswith("(O)")
    assert h.child("openButton").toolTip().endswith("(Ctrl+O)")


@pytest.mark.req("F17")
def test_readme_lists_the_same_shortcuts_as_the_menus(harness) -> None:
    readme = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")
    table = readme.split("### Keyboard shortcuts", 1)[1].split("\n## ", 1)[0]
    listed = set()
    for line in table.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 2 and cells[0] not in ("Key", "---"):
            listed.update(key.strip() for key in cells[0].split(" / "))
    assert listed == window_shortcuts(harness().window)


@pytest.mark.req("F29")
def test_update_notice_is_hidden_and_help_has_check_for_updates(harness, qtbot) -> None:
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QWidget

    h = harness()
    notice = h.window.findChild(QWidget, "updateNotice")
    assert notice is not None
    assert notice.isHidden()
    action = h.window.findChild(QAction, "checkUpdatesAction")
    assert action is not None
    with qtbot.waitSignal(h.window.update_check_requested, timeout=1000):
        action.trigger()


# -------------------------------------------------- File -> Close and the source to the trash


def finish_cut(h, status=CutStatus.SUCCEEDED, write_output: bool = True):
    """Start a cut and finish it with ``status``; returns the source and the output."""
    source = h.session.source
    click(h.child("cutButton"))
    out = h.runner.jobs[-1].final_output
    if write_output:
        out.write_bytes(b"clip")
    h.runner.finish(result(status, out if status is CutStatus.SUCCEEDED else None))
    return source, out


def close_action(h) -> QAction:
    action = h.window.findChild(QAction, "closeAction")
    assert action is not None
    return action


@pytest.mark.req("F30")
def test_close_releases_the_video(harness) -> None:
    h = harness()
    source = h.load()
    close_action(h).trigger()
    assert h.player.unloads == 1
    assert h.session.source is None
    assert h.window.preview.currentIndex() == 0
    assert h.child("sourceLabel").text() == "No video loaded"
    assert not h.child("cutButton").isEnabled()
    assert h.keyframer.cancel_calls >= 1
    assert source.name in h.child("statusLabel").text()
    assert not close_action(h).isEnabled()


@pytest.mark.req("F30")
def test_close_does_nothing_during_a_cut(harness) -> None:
    h = harness()
    h.load()
    click(h.child("cutButton"))
    assert not close_action(h).isEnabled()
    h.window.close_file()
    assert h.player.unloads == 0
    assert h.session.source is not None


@pytest.mark.req("F30")
def test_close_while_the_probe_is_pending(harness) -> None:
    h = harness()
    h.prober.auto = None
    h.window.open_file(h.make_source())
    assert close_action(h).isEnabled()
    h.window.close_file()
    h.prober.succeed(media_info(10))
    assert h.session.source is None


@pytest.mark.req("F31")
def test_the_trash_box_is_off_by_default_and_follows_the_setting(harness) -> None:
    h = harness()
    assert not h.child("trashSourceCheck").isChecked()
    h.window.set_trash_source(True)
    assert h.child("trashSourceCheck").isChecked()


@pytest.mark.req("F31")
def test_a_successful_cut_moves_the_source_to_the_trash(harness) -> None:
    h = harness()
    source = h.load()
    h.window.set_trash_source(True)
    _, out = finish_cut(h)
    assert h.trash.calls == [source]
    assert h.player.unloads == 1
    assert h.session.source is None
    assert str(out) in h.child("statusLabel").text()
    assert not h.child("showInFolderButton").isHidden()
    assert h.dialogs.errors == []


@pytest.mark.req("F31")
@pytest.mark.parametrize("case", ["unticked", "cancelled", "failed", "no output file"])
def test_the_source_stays_when_nothing_was_saved(harness, case: str) -> None:
    h = harness()
    h.load()
    h.window.set_trash_source(case != "unticked")
    if case == "cancelled":
        finish_cut(h, CutStatus.CANCELLED)
    elif case == "failed":
        finish_cut(h, CutStatus.FAILED)
    else:
        finish_cut(h, write_output=case == "unticked")
    assert h.trash.calls == []
    assert h.player.unloads == 0


@pytest.mark.req("F31")
def test_the_decision_is_taken_when_the_cut_starts(harness) -> None:
    h = harness()
    source = h.load()
    h.window.set_trash_source(True)
    click(h.child("cutButton"))
    assert not h.child("trashSourceCheck").isEnabled()
    h.window.trash_check.setChecked(False)
    out = h.runner.jobs[0].final_output
    out.write_bytes(b"clip")
    h.runner.finish(result(CutStatus.SUCCEEDED, out))
    assert h.trash.calls == [source]


@pytest.mark.req("F31")
def test_a_failed_move_is_retried(harness, monkeypatch) -> None:
    import clipper.ui.main_window as main_window

    monkeypatch.setattr(main_window, "TRASH_RETRY_MS", 1)
    h = harness()
    h.load()
    h.window.set_trash_source(True)
    h.trash.answers = [False, True]
    finish_cut(h)
    h.qtbot.waitUntil(lambda: len(h.trash.calls) == 2)
    assert h.dialogs.errors == []


@pytest.mark.req("F31")
def test_the_source_is_left_when_the_move_keeps_failing(harness, monkeypatch) -> None:
    import clipper.ui.main_window as main_window

    monkeypatch.setattr(main_window, "TRASH_RETRY_MS", 1)
    h = harness()
    h.load()
    h.window.set_trash_source(True)
    h.trash.answers = [False] * main_window.TRASH_ATTEMPTS
    finish_cut(h)
    h.qtbot.waitUntil(lambda: len(h.dialogs.errors) == 1)
    assert len(h.trash.calls) == main_window.TRASH_ATTEMPTS


@pytest.mark.req("F31")
def test_opening_a_file_stops_pending_attempts(harness, monkeypatch) -> None:
    import clipper.ui.main_window as main_window

    monkeypatch.setattr(main_window, "TRASH_RETRY_MS", 50)
    h = harness()
    h.load()
    h.window.set_trash_source(True)
    h.trash.answers = [False] * 10
    finish_cut(h)
    h.load(name="drugi.mp4")
    h.qtbot.wait(300)
    assert len(h.trash.calls) == 1
    assert h.dialogs.errors == []
