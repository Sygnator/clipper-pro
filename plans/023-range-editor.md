# Plan 023: One module, `RangeEditor`, owns the two time fields and their one path into the Session

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 52b69ac..HEAD -- src/clipper/ui/main_window.py src/clipper/ui/range_editor.py src/clipper/core/session.py src/clipper/core/timecode.py src/clipper/i18n/clipper_pl.ts src/clipper/i18n/clipper_en.ts tests/ui/test_main_window.py tests/ui/test_range_editor.py tests/ui/conftest.py REBUILD_PLAN.md`
> If an in-scope file changed since this plan was written, compare the
> "Current state" excerpts with the live code. A mismatch is a STOP condition.

## Status

- **Priority**: P2
- **Effort**: S–M
- **Risk**: LOW (the window's tests for the time fields stay unchanged and must pass; one translated string moves to a new context)
- **Depends on**: none (plan 022 is DONE, merged in `52b69ac`)
- **Category**: tech-debt (architecture)
- **Planned at**: commit `52b69ac`, 2026-10-29
- **Issue**: #28

## Why this matters

The start and end time fields are one concept, "two time fields that commit together into the Session's Range", but they have no module of their own. Their logic lives in `MainWindow` (`src/clipper/ui/main_window.py`, 910 lines) and exists twice: once for a single field committed by Enter or focus-out, and once, inline, in `start_cut`, which is the only copy that commits both fields atomically. The fields' state (`isModified()` and the `invalid` property) is read in four places, and "set the start/end at the Playhead" is the same method written twice.

After this plan, `src/clipper/ui/range_editor.py` holds a `RangeEditor` that owns both fields, their edited and invalid state, and a single path into the Session (`Session.set_range`). `MainWindow` places the fields in its layout, asks the editor to commit before a cut, asks whether it is valid, and passes the Playhead position to it. The behaviour behind requirements A3 ("typing both times can't produce a silently wrong range") and A4 ("a time that fails to parse stops the cut") gets focused tests that don't need the whole window.

## Decisions (made by the planner; implement exactly this)

1. **`RangeEditor` is a `QObject`, not a `QWidget`.** It creates the two `QLineEdit`s and exposes them as `start_edit` and `end_edit`. `MainWindow` keeps its layout grid (the "Start:"/"End:" labels, the two "Set to playhead" buttons, the length label and the effective-start label stay where they are). Reason: the buttons' texts name the window's menu shortcuts, and the grid mixes in labels that aren't part of the fields; a widget would have to take those in as arguments for no gain. The editor is parented to the window, so it lives as long as the window.
2. **One commit path.** Every change the editor makes to the Range goes through one private method that calls `Session.set_range(start, end)`. Committing one field passes the other bound's current Session value. This is equivalent to the old `set_start`/`set_end` calls, because `set_range` clamps each bound to `[0, duration]` independently and never against the other (ADR 0006, quoted below).
3. **The editor renders its own fields.** It subscribes to the Session and rewrites a field's text from the Session only when that field is neither edited nor invalid (the same rule `MainWindow._refresh` uses today). It also re-renders after each commit, so a typed `1:02,5` becomes `00:01:02.500` even when the value didn't change.
4. **The editor tells the window when validity changes** through a Qt signal, `validity_changed = Signal()`. The window connects it to `_refresh_actions` (today `_set_invalid` calls `self._refresh_actions()` directly).
5. **Guards stay in the window.** "No Source loaded" and "a cut is running" are window state. The window keeps one `_set_at_playhead(set_bound)` method with those guards, and calls `range_editor.set_start` or `range_editor.set_end` with `self.player.position`.
6. **The stylesheet stays in the window.** `window_style()` keeps the rule `QLineEdit[invalid="true"] { … }`. A window stylesheet applies to every child widget, so the editor only sets the property and re-polishes the field.
7. **One deliberate behaviour fix** (it is the A3 bug class, so it belongs here):
   - **Today:** in `start_cut`, if the start field holds a typed `20` and the end field holds `xx`, the loop clears the start field's "modified" flag before it finds that the end field fails. The cut stops, but the start field is now "clean". The next Session change (for example, fixing the end and pressing Enter) re-renders the start field from the Session and silently replaces the typed `20` with the old start. A cut after that uses the wrong start.
   - **After this plan:** the editor parses every edited field first and clears their flags only if all of them parse. A field that parsed keeps its text and its edited state when another field fails, so the next commit still includes it.

## Current state

### `src/clipper/ui/main_window.py` (910 lines)

Imports used only by the time fields (line 57):

```python
from clipper.core.timecode import TimecodeError, format_time, parse_time
```

`format_time` is still used elsewhere in the window (`_on_player_position`, `_refresh`, `_effective_start_text`, `_media_summary`); `TimecodeError` and `parse_time` are used only by the time-field code below.

The stylesheet (lines 68–78) — stays unchanged:

```python
def window_style(tokens: ThemeTokens) -> str:
    t = tokens
    return f"""
QLineEdit[invalid="true"] {{ border: 1px solid {t.error}; background: {t.error_bg}; }}
...
```

The menu actions for I and O (lines 428–436):

```python
        self.set_start_action = action(
            self.tr("Set the &start at the playhead"),
            "setStartAction",
            self._set_start_at_playhead,
            "I",
        )
        self.set_end_action = action(
            self.tr("Set the &end at the playhead"), "setEndAction", self._set_end_at_playhead, "O"
        )
```

`_build_menus()` runs *before* `_build()` (line 160), so `self.range_editor` does not exist yet when the actions are created. A `lambda` that reads `self.range_editor` when triggered is fine.

The range row in `_build` (lines 248–280):

```python
        # --- range
        range_grid = QGridLayout()
        self.start_edit = self._time_edit("startEdit")
        self.end_edit = self._time_edit("endEdit")
        set_start = named(
            QPushButton(self._hint(self.tr("Set to playhead"), self.set_start_action)),
            "setStartButton",
        )
        set_start.clicked.connect(self._set_start_at_playhead)
        set_end = named(
            QPushButton(self._hint(self.tr("Set to playhead"), self.set_end_action)),
            "setEndButton",
        )
        set_end.clicked.connect(self._set_end_at_playhead)
        ...
        range_grid.addWidget(QLabel(self.tr("Start:")), 0, 0)
        range_grid.addWidget(self.start_edit, 0, 1)
        range_grid.addWidget(set_start, 0, 2)
        range_grid.addWidget(QLabel(self.tr("End:")), 0, 3)
        range_grid.addWidget(self.end_edit, 0, 4)
        range_grid.addWidget(set_end, 0, 5)
        ...
        self.set_buttons = (set_start, set_end)
```

The field factory (lines 518–525):

```python
    def _time_edit(self, name: str) -> QLineEdit:
        edit = named(QLineEdit(), name)
        edit.setPlaceholderText("HH:MM:SS.mmm")
        edit.setToolTip(self.tr("Seconds, MM:SS or HH:MM:SS, with . or , before fractions"))
        edit.setMaximumWidth(130)
        edit.setProperty("invalid", False)
        edit.editingFinished.connect(lambda: self._on_time_edited(edit))
        return edit
```

Single-field commit (lines 598–624):

```python
    # ================================================================== editing
    def _on_time_edited(self, edit: QLineEdit) -> None:
        if edit.isModified() or edit.property("invalid"):
            self._commit_time(edit)

    def _commit_time(self, edit: QLineEdit) -> float | None:
        try:
            value = parse_time(edit.text())
        except TimecodeError:
            self._set_invalid(edit, True)
            return None
        self._set_invalid(edit, False)
        edit.setModified(False)
        if edit is self.start_edit:
            self.session.set_start(value)
        else:
            self.session.set_end(value)
        self._refresh()  # show the normalised text even if the value didn't change
        return value

    def _set_invalid(self, edit: QLineEdit, invalid: bool) -> None:
        if edit.property("invalid") == invalid:
            return
        edit.setProperty("invalid", invalid)
        edit.style().unpolish(edit)
        edit.style().polish(edit)
        self._refresh_actions()
```

Set at Playhead, twice (lines 670–684):

```python
    def _set_start_at_playhead(self) -> None:
        if self.session.source is None or self.runner.is_running():
            return
        self._set_invalid(self.start_edit, False)
        self.start_edit.setModified(False)
        self.session.set_start(self.player.position)
        self._refresh()  # show the normalised text even if the value didn't change

    def _set_end_at_playhead(self) -> None:
        if self.session.source is None or self.runner.is_running():
            return
        self._set_invalid(self.end_edit, False)
        self.end_edit.setModified(False)
        self.session.set_end(self.player.position)
        self._refresh()  # show the normalised text even if the value didn't change
```

The atomic copy in `start_cut` (lines 703–732):

```python
    def start_cut(self) -> None:
        if self.runner.is_running() or self.tools is None or self.opener.reading:
            return
        if self.session.source is None:
            return
        # Commit both fields together, so typing start and end in any order works (A3),
        # and refuse to cut if either one doesn't parse (A4).
        start, end = self.session.start, self.session.end
        failed = False
        for edit in (self.start_edit, self.end_edit):
            if not (edit.isModified() or edit.property("invalid")):
                continue
            try:
                value = parse_time(edit.text())
            except TimecodeError:
                self._set_invalid(edit, True)
                failed = True
                continue
            self._set_invalid(edit, False)
            edit.setModified(False)
            if edit is self.start_edit:
                start = value
            else:
                end = value
        if failed:
            self.status.setText(self.tr("Fix the highlighted time before cutting."))
            return
        self.session.set_range(start, end)
        self._commit_output()
        self._refresh()

        job = plan_cut(self.session, self.tools.ffmpeg)
        ...
```

Rendering in `_refresh` (lines 819–823):

```python
    def _refresh(self) -> None:
        s = self.session
        for edit, value in ((self.start_edit, s.start), (self.end_edit, s.end)):
            if not edit.isModified() and not edit.property("invalid"):
                edit.setText(format_time(value))
        if not self.output_edit.isModified():
            ...
```

The validity check in `_blocking_reason` (lines 862–870):

```python
    def _blocking_reason(self) -> str | None:
        if self.tools is None:
            return self.tr("FFmpeg was not found.")
        if self.opener.reading:
            return self.tr("Reading the video…")
        if any(e.property("invalid") for e in (self.start_edit, self.end_edit)):
            return self.tr("Fix the highlighted time.")
        ...
```

Enabling in `_refresh_actions` (lines 899–908):

```python
        for widget in (
            self.start_edit,
            self.end_edit,
            *self.set_buttons,
            ...
        ):
            widget.setEnabled(loaded and not running)
```

The output field (`self.output_edit`, `_commit_output`, `_choose_output`, and the `isModified()` check in `_refresh`) also uses `isModified`/`setModified`. **It is out of scope and must stay exactly as it is.**

### `src/clipper/core/session.py`: the Range setters and the listener convention

```python
    def set_start(self, seconds: float) -> None:          # line 193
        self._update(start=self._clamp(seconds))

    def set_end(self, seconds: float) -> None:
        self._update(end=self._clamp(seconds))

    def set_range(self, start: float, end: float) -> None:
        """Set both bounds with a single notification. Neither is clamped to the other."""
        self._update(start=self._clamp(start), end=self._clamp(end))

    def _clamp(self, seconds: float) -> float:
        return min(max(float(seconds), 0.0), self.duration)
```

`Session.subscribe(listener)` (line 165) calls `listener()` with no arguments after every change and returns an unsubscribe function. `_update` notifies only if a field actually changed. `TimelineWidget.__init__` subscribes the same way (`session.subscribe(self._on_session_changed)`, `src/clipper/ui/timeline.py:96`).

### Documented decisions to stay consistent with

- `docs/adr/0006-no-cross-clamping.md`: "`Session.set_start` and `set_end` clamp only to [0, duration]. An inverted or empty Range is reported as `Problem.EMPTY_RANGE`: the fields show an error state and Cut is disabled until the user fixes it." The editor must never clamp one bound against the other.
- `GLOSSARY.md`: **Range** is "the in-point (start) and out-point (end) in seconds". **Playhead** is "the current playback position, which is independent of the Range". Use these words in docstrings and comments (not "selection", "cursor").
- `TEST_PLAN.md:288-289`: `A3 | Typing both times can't produce a silently wrong range` and `A4 | A time that fails to parse stops the cut`. Tests claim requirements with `@pytest.mark.req("A3")`; `tests/test_traceability.py` checks every ID a test claims exists.

### `tests/ui/test_main_window.py`: the window tests that cover the fields

These must pass **unchanged** after the refactor: `test_enter_commits_and_normalises_a_time`, `test_focus_out_commits`, `test_typed_times_clamp_to_the_video`, `test_invalid_text_is_flagged_and_not_applied`, `test_inverted_range_disables_cut_instead_of_clamping`, `test_cut_commits_both_fields_atomically`, `test_unparseable_field_blocks_the_cut`, `test_shortcuts_drive_the_player_and_range`, `test_range_is_locked_during_a_cut`, `test_set_to_playhead_replaces_invalid_text`, `test_letters_typed_in_a_field_are_not_shortcuts`, `test_hints_name_the_real_shortcuts`. They find the fields by object name (`h.child("startEdit")`, `h.child("endEdit")`) and read `field.property("invalid")`, so the object names and the property stay.

### Translations

`self.tr(...)` uses the class name as the translation context. Today the field tooltip is in context `MainWindow` in both catalogues, e.g. `src/clipper/i18n/clipper_pl.ts:341-345`:

```xml
    <message>
        <location filename="../ui/main_window.py" line="522"/>
        <source>Seconds, MM:SS or HH:MM:SS, with . or , before fractions</source>
        <translation>Sekundy, MM:SS lub HH:MM:SS; ułamki po kropce lub przecinku</translation>
    </message>
```

In `clipper_en.ts` the translation is the source text itself. Moving the string into `RangeEditor` moves it to a new context `RangeEditor`; `scripts/translations.py update` (which runs `pyside6-lupdate … -no-obsolete`) drops the old entry and adds the new one as `type="unfinished"`. `tests/ui/test_i18n.py` fails while any message is unfinished.

### Conventions

- Every module starts with a docstring and `from __future__ import annotations` (see `src/clipper/ui/shortcuts_dialog.py`, `src/clipper/core/opening.py`).
- Comments are short and explain *why*. Match the density of `main_window.py`.
- UI tests: `pytestmark = [pytest.mark.phase(2)]`, the module under test imported with `require("clipper.ui.<module>", phase=2)` from `tests.support.phase`, and each test tagged with `@pytest.mark.req(...)`. See the top of `tests/ui/test_about_dialog.py` and `tests/ui/test_main_window.py`. Use `tests.support.builders.media_info(duration)` to build `MediaInfo`.

## Commands you will need

Run every command from the repo root (or the worktree root). `uv` is not available, so use the venv:

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `.venv/Scripts/python.exe -m ruff check .` | `All checks passed!` |
| Format | `.venv/Scripts/python.exe -m ruff format --check .` | `N files already formatted` |
| Types | `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | `0 errors` |
| Tests | `.venv/Scripts/python.exe -m pytest -q` | all pass (baseline: 492 passed, 5 skipped) |
| Self-test | `.venv/Scripts/python.exe -m clipper --self-test` | exit 0 |
| Translations | `.venv/Scripts/python.exe scripts/translations.py update` | exit 0; rewrites both `.ts` files |

If you see a `UnicodeEncodeError` (cp1250) in tool output, set `PYTHONIOENCODING=utf-8` for that command. Do not set `CLIPPER_FFMPEG_DIR`; the default FFmpeg discovery works.

## Scope

**In scope** (the only files you may modify):
- `src/clipper/ui/range_editor.py` (create)
- `src/clipper/ui/main_window.py`
- `tests/ui/test_range_editor.py` (create)
- `src/clipper/i18n/clipper_pl.ts`, `src/clipper/i18n/clipper_en.ts` (regenerated by the script, then one translation filled in each)
- `REBUILD_PLAN.md` (one line in the module map)
- `plans/README.md` (your status row only)

**Out of scope** (do NOT touch, even though they look related):
- `src/clipper/core/session.py` and `src/clipper/core/timecode.py`: the Session API and the parser are correct; the editor only calls them.
- The output field (`output_edit`, `_commit_output`, `_choose_output`) in `main_window.py`: it has its own `isModified` logic and is not part of the Range.
- `window_style()` in `main_window.py`: the `invalid` stylesheet rule stays there.
- `tests/ui/test_main_window.py` and `tests/ui/conftest.py`: the window tests must pass unchanged. If one fails, fix the code, not the test.
- `src/clipper/ui/timeline.py`: the timeline handles write to the Session directly; that is a separate path and stays.
- `.qm` files: they are gitignored build output.

## Git workflow

- Branch: `chore/28-range-editor`.
- Do **not** commit, push or open a PR. The owner commits (GPG-signed) from commands the reviewer hands over. Leave the changes in the working tree.

## Steps

### Step 1: Create `src/clipper/ui/range_editor.py`

Write the module with this shape. The names, signatures and behaviour are load-bearing; you may adjust line wrapping for `ruff format`.

```python
"""The Range's two time fields: what they show, whether they parse, and how they reach the Session.

Every change goes into the Session through one path, ``Session.set_range``. A cut
commits both fields together, so start and end can be typed in any order (A3), and
a field that doesn't parse stops the commit (A4). Neither bound is clamped against
the other (ADR 0006). The window's stylesheet draws fields whose ``invalid``
property is true.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QLineEdit

from clipper.core.session import Session
from clipper.core.timecode import TimecodeError, format_time, parse_time


class RangeEditor(QObject):
    """Owns the start and end fields; the window only places them in its layout."""

    validity_changed = Signal()  # a field became invalid, or valid again

    def __init__(self, session: Session, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self.start_edit = self._field("startEdit")
        self.end_edit = self._field("endEdit")
        session.subscribe(self._render)
        self._render()

    def is_valid(self) -> bool:
        """False while either field holds text that didn't parse."""
        return not (_invalid(self.start_edit) or _invalid(self.end_edit))

    def commit(self) -> bool:
        """Put both edited fields into the Session with one change.

        Returns False, and leaves the Session alone, if either field doesn't parse.
        """
        return self._commit((self.start_edit, self.end_edit))

    def set_start(self, seconds: float) -> None:
        """Set the start, replacing whatever was typed in its field."""
        self._clear(self.start_edit)
        self._apply(seconds, self.session.end)

    def set_end(self, seconds: float) -> None:
        """Set the end, replacing whatever was typed in its field."""
        self._clear(self.end_edit)
        self._apply(self.session.start, seconds)

    def _field(self, name: str) -> QLineEdit:
        field = QLineEdit()
        field.setObjectName(name)
        field.setPlaceholderText("HH:MM:SS.mmm")
        field.setToolTip(self.tr("Seconds, MM:SS or HH:MM:SS, with . or , before fractions"))
        field.setMaximumWidth(130)
        field.setProperty("invalid", False)
        field.editingFinished.connect(lambda: self._commit((field,)))
        return field

    def _commit(self, fields: tuple[QLineEdit, ...]) -> bool:
        start, end = self.session.start, self.session.end
        edited: list[QLineEdit] = []
        failed = False
        for field in fields:
            if not (field.isModified() or _invalid(field)):
                continue
            try:
                value = parse_time(field.text())
            except TimecodeError:
                self._set_invalid(field, True)
                failed = True
                continue
            edited.append(field)
            if field is self.start_edit:
                start = value
            else:
                end = value
        if failed:
            return False  # the fields that did parse keep their text for the next commit
        if not edited:
            return True
        for field in edited:
            self._clear(field)
        self._apply(start, end)
        return True

    def _apply(self, start: float, end: float) -> None:
        self.session.set_range(start, end)
        self._render()  # show the normalised text even if the value didn't change

    def _clear(self, field: QLineEdit) -> None:
        self._set_invalid(field, False)
        field.setModified(False)

    def _render(self) -> None:
        s = self.session
        for field, value in ((self.start_edit, s.start), (self.end_edit, s.end)):
            if not field.isModified() and not _invalid(field):
                field.setText(format_time(value))

    def _set_invalid(self, field: QLineEdit, invalid: bool) -> None:
        if _invalid(field) == invalid:
            return
        field.setProperty("invalid", invalid)
        field.style().unpolish(field)  # re-apply the stylesheet's [invalid="true"] rule
        field.style().polish(field)
        self.validity_changed.emit()


def _invalid(field: QLineEdit) -> bool:
    return bool(field.property("invalid"))
```

Notes for this step:
- `_clear` must run **before** `_apply`, so the Session's notification re-renders the cleared field (the old code clears first too).
- The `lambda` in `_field` captures the local `field`; each call has its own, so there is no late-binding bug.
- Committing one field with `set_range(value, session.end)` is the same as the old `set_start(value)`: `set_range` clamps each bound to `[0, duration]` on its own, and `session.end` is already within that interval.

**Verify**: `.venv/Scripts/python.exe -m ruff check src/clipper/ui/range_editor.py` → `All checks passed!`; `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe src/clipper/ui/range_editor.py` → `0 errors`.

### Step 2: Write `tests/ui/test_range_editor.py`

Write the tests listed in the "Test plan" section below. Use this fixture and these helpers:

```python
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
    return Fields(editor, session, changes)


def type_text(field, text: str) -> None:
    """Type into a field without committing it, as a paste would."""
    field.setText(text)
    field.setModified(True)


def press_enter(field) -> None:
    QTest.keyClick(field, Qt.Key.Key_Return)
```

Use `qtbot.waitSignal(f.editor.validity_changed)` or a counter connected to `validity_changed` to check the signal.

If `press_enter` does not commit a field in this standalone host (the field's text doesn't change after Enter), STOP and report; do not switch the tests to calling private methods.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/ui/test_range_editor.py` → all pass (9 tests).

### Step 3: Switch `MainWindow` to the editor

Edit `src/clipper/ui/main_window.py`:

1. **Imports.** Change line 57 to `from clipper.core.timecode import format_time`. Add `from clipper.ui.range_editor import RangeEditor` next to the other `clipper.ui` imports (alphabetical order: after `clipper.player.base`, before `clipper.ui.shortcuts_dialog`; `ruff check` enforces isort order).
2. **Actions** (lines 428–436): connect the slots through the new window method:
   ```python
   self.set_start_action = action(
       self.tr("Set the &start at the playhead"),
       "setStartAction",
       lambda: self._set_at_playhead(self.range_editor.set_start),
       "I",
   )
   self.set_end_action = action(
       self.tr("Set the &end at the playhead"),
       "setEndAction",
       lambda: self._set_at_playhead(self.range_editor.set_end),
       "O",
   )
   ```
   Keep the texts exactly as they are (they are translated in context `MainWindow`).
3. **The range row in `_build`** (lines 248–280): replace the two `self._time_edit(...)` lines with
   ```python
   self.range_editor = RangeEditor(self.session, self)
   self.range_editor.validity_changed.connect(self._refresh_actions)
   ```
   connect the buttons with `set_start.clicked.connect(lambda: self._set_at_playhead(self.range_editor.set_start))` and the same for `set_end`/`set_end`, and add `self.range_editor.start_edit` / `self.range_editor.end_edit` to the grid in place of `self.start_edit` / `self.end_edit`. Do not keep `self.start_edit` / `self.end_edit` attributes on the window.
4. **Delete** `_time_edit` (lines 518–525), `_on_time_edited`, `_commit_time`, `_set_invalid` (lines 599–624), `_set_start_at_playhead` and `_set_end_at_playhead` (lines 670–684).
5. **Add** one method in the `# ===== player` section, where the two deleted methods were:
   ```python
   def _set_at_playhead(self, set_bound: Callable[[float], None]) -> None:
       if self.session.source is None or self.runner.is_running():
           return
       set_bound(self.player.position)
   ```
   (`Callable` is already imported from `collections.abc`.)
6. **`start_cut`** (lines 708–732): replace everything from the `# Commit both fields together…` comment down to and including `self.session.set_range(start, end)` with
   ```python
   # Both fields go into the Session together (A3); one that doesn't parse stops the cut (A4).
   if not self.range_editor.commit():
       self.status.setText(self.tr("Fix the highlighted time before cutting."))
       return
   ```
   Keep the two lines after it (`self._commit_output()` and `self._refresh()`) and everything below unchanged.
7. **`_refresh`** (lines 820–823): delete the `for edit, value in ((self.start_edit, s.start), …)` loop and its two body lines. Keep `s = self.session` (it's used below).
8. **`_blocking_reason`** (line 867): replace the `any(e.property("invalid") …)` condition with `if not self.range_editor.is_valid():`.
9. **`_refresh_actions`** (lines 899–908): replace `self.start_edit, self.end_edit,` with `self.range_editor.start_edit, self.range_editor.end_edit,`.

**Verify**:
- `git grep -n 'property("invalid")' -- src/clipper/ui/main_window.py` → no output.
- `git grep -nE "parse_time|TimecodeError|_set_invalid|_commit_time|_on_time_edited|_time_edit|_set_start_at_playhead|_set_end_at_playhead|self\.start_edit|self\.end_edit" -- src/clipper/ui/main_window.py` → no output.
- `git grep -n "set_range\|set_start(\|set_end(" -- src/clipper/ui/main_window.py` → no output (the window no longer writes the Range itself).
- `.venv/Scripts/python.exe -m pytest -q tests/ui` → all pass, with `tests/ui/test_main_window.py` unchanged (`git diff --stat -- tests/ui/test_main_window.py tests/ui/conftest.py` → empty).

### Step 4: Move the tooltip's translation

1. Run `.venv/Scripts/python.exe scripts/translations.py update`. Both `.ts` files are rewritten: every `<location … line="…"/>` for `main_window.py` shifts, the `MainWindow` entry for "Seconds, MM:SS or HH:MM:SS, with . or , before fractions" disappears, and a new `<context><name>RangeEditor</name>…` appears with that message marked `type="unfinished"`. The line-number churn is expected.
2. In `src/clipper/i18n/clipper_pl.ts`, set the new message's translation to exactly `Sekundy, MM:SS lub HH:MM:SS; ułamki po kropce lub przecinku` and remove `type="unfinished"`.
3. In `src/clipper/i18n/clipper_en.ts`, set it to the source text `Seconds, MM:SS or HH:MM:SS, with . or , before fractions` and remove `type="unfinished"`.

**Verify**:
- `git grep -c 'type="unfinished"' -- src/clipper/i18n/` → no output (no file has a match).
- `git diff -- src/clipper/i18n/ | grep "^[-+] *<translation"` → shows only the two added `RangeEditor` translations and the two removed `MainWindow` ones for this string (no other translation text changed).
- `.venv/Scripts/python.exe -m pytest -q tests/ui/test_i18n.py` → all pass.

If the update rewrites or loses any *other* translation text, STOP and report.

### Step 5: Update the module map in `REBUILD_PLAN.md`

`REBUILD_PLAN.md:92` lists a module that was never built:

```
    time_edit.py          timecode field: validate on Enter/focus-out
```

Replace that line with (keep the column alignment of the surrounding lines):

```
    range_editor.py       the Range's two time fields: parse, flag, commit together (A3, A4)
```

**Verify**: `git grep -n "time_edit.py" -- REBUILD_PLAN.md` → no output; `git grep -n "range_editor.py" -- REBUILD_PLAN.md` → one line.

### Step 6: The full gate

Run every command in "Commands you will need" except the translations script.

**Verify**: ruff `All checks passed!`; format clean; pyright `0 errors`; pytest `501 passed, 5 skipped` (492 + 9 new); self-test exit 0. Then run `.venv/Scripts/python.exe -m pytest -q tests/ui` three times in a row; all three pass.

## Test plan

New file `tests/ui/test_range_editor.py`, nine tests, using the fixture and helpers from Step 2. Model the file layout on `tests/ui/test_about_dialog.py` (module-level `require`, `pytestmark`, `@pytest.mark.req` on each test).

| # | Test name | Requirement marks | What it checks |
|---|---|---|---|
| 1 | `test_enter_commits_one_field_and_normalises_it` | `"F6", "F7"` | `type_text(start, "1:02,5")`, `press_enter(start)` → `session.start == 62.5`, `start.text() == "00:01:02.500"`, `start.isModified()` is False. |
| 2 | `test_unparseable_text_is_flagged_and_not_applied` | `"A4", "F7"` | Count `validity_changed` emissions. `type_text(start, "abc")`, `press_enter(start)` → `start.property("invalid") is True`, `editor.is_valid()` is False, `session.start == 0.0`, `changes == []`, one emission. Then `type_text(start, "10")`, `press_enter(start)` → invalid False, `is_valid()` True, `session.start == 10.0`, two emissions in total. |
| 3 | `test_commit_puts_both_fields_in_with_one_change` | `"A3"` | Commit end to `10` first (type + Enter), then clear `changes`. `type_text(start, "20")`, `type_text(end, "30")`, `editor.commit()` → returns True, `(session.start, session.end) == (20.0, 30.0)`, `len(changes) == 1`, both fields show `00:00:20.000` / `00:00:30.000` and are not modified. |
| 4 | `test_a_field_that_does_not_parse_stops_the_commit` | `"A4"` | `type_text(start, "20")`, `type_text(end, "xx")`, `editor.commit()` → returns False; `(session.start, session.end) == (0.0, 100.0)`; `changes == []`; end is invalid. |
| 5 | `test_a_failed_commit_keeps_the_other_typed_time` | `"A3", "A4"` | The deliberate fix. Same set-up as test 4, `commit()` → False. Then: `start.text() == "20"` and `start.isModified()` is True. `type_text(end, "30")`, `press_enter(end)` → `session.end == 30.0` and `start.text()` is still `"20"`. `editor.commit()` → True and `(session.start, session.end) == (20.0, 30.0)`. (This fails against the old `start_cut` logic.) |
| 6 | `test_commit_with_nothing_typed_changes_nothing` | `"A3"` | `editor.commit()` on a fresh editor → True, `changes == []`. |
| 7 | `test_typed_times_are_not_clamped_against_each_other` | `"A3", "F6"` | `type_text(start, "50")`, `type_text(end, "40")`, `commit()` → True, `(session.start, session.end) == (50.0, 40.0)` (ADR 0006: no cross-clamping). Also `type_text(end, "5:00")` + Enter → `session.end == 100.0` (clamped to the duration only). |
| 8 | `test_set_start_and_set_end_replace_typed_text` | `"A4", "F6"` | `type_text(start, "abc")`, `press_enter(start)` (now invalid). `editor.set_start(12.0)` → `session.start == 12.0`, `start.text() == "00:00:12.000"`, invalid False, `is_valid()` True. Then `type_text(start, "33")` (not committed) and `editor.set_end(40.0)` → `session.end == 40.0`, `end.text() == "00:00:40.000"`, and `start.text()` is still `"33"` with `start.isModified()` True. |
| 9 | `test_session_changes_show_in_clean_fields_only` | `"F6"` | `type_text(end, "7")` (edited, not committed). `session.set_range(5.0, 50.0)` (as a timeline drag would) → `start.text() == "00:00:05.000"`, `end.text() == "7"`. Then make start invalid (`type_text(start, "zz")`, Enter) and call `session.set_range(6.0, 50.0)` → `start.text() == "zz"`. |

Every requirement ID used above already exists in `TEST_PLAN.md` (A3, A4, F6, F7), so `tests/test_traceability.py` keeps passing; do not edit `TEST_PLAN.md`.

The window tests listed under "Current state" stay unchanged and must pass.

**Verification**: `.venv/Scripts/python.exe -m pytest -q` → `501 passed, 5 skipped`.

## Done criteria

All must hold:

- [ ] `.venv/Scripts/python.exe -m ruff check .` → `All checks passed!`
- [ ] `.venv/Scripts/python.exe -m ruff format --check .` → no file would be reformatted
- [ ] `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → `0 errors`
- [ ] `.venv/Scripts/python.exe -m pytest -q` → `501 passed, 5 skipped`, including the 9 tests in `tests/ui/test_range_editor.py`
- [ ] `.venv/Scripts/python.exe -m clipper --self-test` → exit 0
- [ ] `git grep -n 'property("invalid")' -- src/clipper/ui/main_window.py` → no output
- [ ] `git grep -nE "parse_time|TimecodeError|set_range|set_start\(|set_end\(" -- src/clipper/ui/main_window.py` → no output (the window has no commit path of its own for the time fields)
- [ ] `git grep -n "session.set_range" -- src/clipper/ui/range_editor.py` → exactly one line
- [ ] `git grep -c 'type="unfinished"' -- src/clipper/i18n/` → no output
- [ ] `git diff --stat -- tests/ui/test_main_window.py tests/ui/conftest.py src/clipper/core` → empty
- [ ] `git status --short` lists only: `src/clipper/ui/main_window.py`, `src/clipper/ui/range_editor.py`, `tests/ui/test_range_editor.py`, the two `.ts` files, `REBUILD_PLAN.md`, `plans/README.md` (and this plan file if it is still untracked)

## STOP conditions

Stop and report back (do not improvise) if:

- The code at the locations in "Current state" doesn't match the excerpts.
- A window test in `tests/ui/test_main_window.py` fails after Step 3 and the fix seems to need a change to the test, to `conftest.py`, or to `Session`.
- `press_enter` doesn't commit a field in the standalone host of `test_range_editor.py` (Step 2).
- `scripts/translations.py update` changes any translation text other than the moved tooltip, or fails to find `pyside6-lupdate`.
- Pyright reports an error about `self.range_editor` being used before it is assigned (the actions are built before `_build`); do not reorder `_build_menus()` and `_build()` to work around it.
- A test run aborts the interpreter ("Fatal Python error: Aborted", exit 3). Re-run once with `-X faulthandler`, keep the whole log, and report.

## Maintenance notes

- **The one path.** Any new way of changing the Range from the fields (for example, nudging a bound by a frame with a key) belongs in `RangeEditor` and must go through `_apply` → `Session.set_range`. The timeline handles still write to the Session directly; the editor picks those changes up through its Session subscription.
- **Who decides "valid".** `RangeEditor.is_valid()` only means "both fields parse". Whether the Range itself is usable (empty or inverted) is still `Session.problems()` → `Problem.EMPTY_RANGE`, shown by the window. Keep the two apart.
- **Review focus.** Check that `_clear` runs before `_apply` in every path (otherwise a field keeps stale text after the Session changes), that the window's guards in `_set_at_playhead` match the old ones, and the deliberate fix in test 5.
- **Not changed, possible follow-up:** a field that is invalid when a new Source loads keeps its invalid text (the old window did the same, because `_refresh` skipped invalid fields). If that turns out to confuse users, `RangeEditor` could clear both fields when the Source changes.
- **Lifetime.** The editor subscribes to the Session and never unsubscribes, like `TimelineWidget`. Both live as long as the window and the Session. If the window is ever rebuilt while the Session survives, both will need to unsubscribe.
