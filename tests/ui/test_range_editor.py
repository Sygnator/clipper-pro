"""RangeEditor on its own: the two time fields and their one path into the Session."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QHBoxLayout, QWidget

from tests.support.builders import media_info
from tests.support.phase import require

session_mod = require("clipper.core.session", phase=2)
range_editor = require("clipper.ui.range_editor", phase=2)

pytestmark = [pytest.mark.phase(2)]


@dataclass
class Fields:
    editor: Any
    session: Any
    changes: list[None]  # one entry per Session notification
    host: QWidget


@pytest.fixture
def fields(qtbot, tmp_path: Path) -> Fields:
    session = session_mod.Session()
    session.load(tmp_path / "film.mp4", media_info(100.0))
    host = QWidget()
    layout = QHBoxLayout(host)
    editor = range_editor.RangeEditor(session, host)
    layout.addWidget(editor.start_edit)
    layout.addWidget(editor.end_edit)
    qtbot.addWidget(host)
    host.show()
    qtbot.waitExposed(host)
    changes: list[None] = []
    session.subscribe(lambda: changes.append(None))
    return Fields(editor, session, changes, host)


def type_text(field, text: str) -> None:
    """Type into a field without committing it, as a paste would."""
    field.setText(text)
    field.setModified(True)


def press_enter(field) -> None:
    QTest.keyClick(field, Qt.Key.Key_Return)


@pytest.mark.req("F6", "F7")
def test_enter_commits_one_field_and_normalises_it(fields: Fields) -> None:
    start = fields.editor.start_edit
    type_text(start, "1:02,5")
    press_enter(start)
    assert fields.session.start == 62.5
    assert start.text() == "00:01:02.500"
    assert not start.isModified()


@pytest.mark.req("A4", "F7")
def test_unparseable_text_is_flagged_and_not_applied(fields: Fields) -> None:
    start = fields.editor.start_edit
    emitted: list[None] = []
    fields.editor.validity_changed.connect(lambda: emitted.append(None))
    type_text(start, "abc")
    press_enter(start)
    assert start.property("invalid") is True
    assert not fields.editor.is_valid()
    assert fields.session.start == 0.0
    assert fields.changes == []
    assert len(emitted) == 1
    type_text(start, "10")
    press_enter(start)
    assert start.property("invalid") is False
    assert fields.editor.is_valid()
    assert fields.session.start == 10.0
    assert len(emitted) == 2


@pytest.mark.req("A3")
def test_commit_puts_both_fields_in_with_one_change(fields: Fields) -> None:
    ed = fields.editor
    type_text(ed.end_edit, "10")
    press_enter(ed.end_edit)
    fields.changes.clear()
    type_text(ed.start_edit, "20")
    type_text(ed.end_edit, "30")
    assert ed.commit() is True
    assert (fields.session.start, fields.session.end) == (20.0, 30.0)
    assert len(fields.changes) == 1
    assert ed.start_edit.text() == "00:00:20.000"
    assert ed.end_edit.text() == "00:00:30.000"
    assert not ed.start_edit.isModified()
    assert not ed.end_edit.isModified()


@pytest.mark.req("A4")
def test_a_field_that_does_not_parse_stops_the_commit(fields: Fields) -> None:
    ed = fields.editor
    type_text(ed.start_edit, "20")
    type_text(ed.end_edit, "xx")
    assert ed.commit() is False
    assert (fields.session.start, fields.session.end) == (0.0, 100.0)
    assert fields.changes == []
    assert ed.end_edit.property("invalid") is True


@pytest.mark.req("A3", "A4")
def test_a_failed_commit_keeps_the_other_typed_time(fields: Fields) -> None:
    ed = fields.editor
    type_text(ed.start_edit, "20")
    type_text(ed.end_edit, "xx")
    assert ed.commit() is False
    assert ed.start_edit.text() == "20"
    assert ed.start_edit.isModified()
    type_text(ed.end_edit, "30")
    press_enter(ed.end_edit)
    assert fields.session.end == 30.0
    assert ed.start_edit.text() == "20"
    assert ed.commit() is True
    assert (fields.session.start, fields.session.end) == (20.0, 30.0)


@pytest.mark.req("A3")
def test_commit_with_nothing_typed_changes_nothing(fields: Fields) -> None:
    assert fields.editor.commit() is True
    assert fields.changes == []


@pytest.mark.req("A3", "F6")
def test_typed_times_are_not_clamped_against_each_other(fields: Fields) -> None:
    ed = fields.editor
    type_text(ed.start_edit, "50")
    type_text(ed.end_edit, "40")
    assert ed.commit() is True
    assert (fields.session.start, fields.session.end) == (50.0, 40.0)
    type_text(ed.end_edit, "5:00")
    press_enter(ed.end_edit)
    assert fields.session.end == 100.0


@pytest.mark.req("A4", "F6")
def test_set_start_and_set_end_replace_typed_text(fields: Fields) -> None:
    ed = fields.editor
    type_text(ed.start_edit, "abc")
    press_enter(ed.start_edit)
    assert ed.start_edit.property("invalid") is True
    ed.set_start(12.0)
    assert fields.session.start == 12.0
    assert ed.start_edit.text() == "00:00:12.000"
    assert ed.start_edit.property("invalid") is False
    assert ed.is_valid()
    type_text(ed.start_edit, "33")
    ed.set_end(40.0)
    assert fields.session.end == 40.0
    assert ed.end_edit.text() == "00:00:40.000"
    assert ed.start_edit.text() == "33"
    assert ed.start_edit.isModified()


@pytest.mark.req("F6")
def test_session_changes_show_in_clean_fields_only(fields: Fields) -> None:
    ed = fields.editor
    type_text(ed.end_edit, "7")
    fields.session.set_range(5.0, 50.0)
    assert ed.start_edit.text() == "00:00:05.000"
    assert ed.end_edit.text() == "7"
    type_text(ed.start_edit, "zz")
    press_enter(ed.start_edit)
    fields.session.set_range(6.0, 50.0)
    assert ed.start_edit.text() == "zz"


@pytest.mark.req("A4", "F7")
def test_a_failed_commit_clears_the_flag_of_a_corrected_field(fields: Fields) -> None:
    ed = fields.editor
    for field in (ed.start_edit, ed.end_edit):
        type_text(field, "xx")
        press_enter(field)
    type_text(ed.start_edit, "20")
    assert ed.commit() is False
    assert ed.start_edit.property("invalid") is False
    assert ed.end_edit.property("invalid") is True
    type_text(ed.end_edit, "30")
    press_enter(ed.end_edit)
    assert ed.is_valid()
    assert ed.start_edit.text() == "20"
    assert ed.commit() is True
    assert (fields.session.start, fields.session.end) == (20.0, 30.0)


@pytest.mark.req("A3")
def test_a_new_source_replaces_typed_and_invalid_text(fields: Fields, tmp_path: Path) -> None:
    ed = fields.editor
    type_text(ed.start_edit, "20")
    type_text(ed.end_edit, "xx")
    assert ed.commit() is False
    fields.session.load(tmp_path / "other.mp4", media_info(50.0))
    assert ed.start_edit.text() == "00:00:00.000"
    assert ed.end_edit.text() == "00:00:50.000"
    assert not ed.start_edit.isModified()
    assert ed.is_valid()
    assert ed.commit() is True
    assert (fields.session.start, fields.session.end) == (0.0, 50.0)
