# Plan 033: File → Close, and an optional move of the source to the Recycle Bin after a successful cut

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. A reviewer dispatched you and maintains
> `plans/README.md`: do not edit it.
>
> **Do not commit or push.** The repository owner makes GPG-signed commits personally.
>
> **Drift check (run first)**: `git diff --stat e43dc90..HEAD -- src/clipper/core/session.py src/clipper/core/opening.py src/clipper/player src/clipper/ui/main_window.py src/clipper/ui/settings_dialog.py src/clipper/platform/settings.py src/clipper/main.py tests/support/fakes.py tests/ui/conftest.py`
> It must print nothing. If it prints anything, compare the "Current state"
> excerpts against the live code; on a mismatch, treat it as a STOP condition.

## Status

- **Priority**: P2
- **Effort**: M
- **Risk**: MED (the app moves a user's file; the Recycle Bin makes it recoverable)
- **Depends on**: none
- **Category**: direction
- **Planned at**: commit `e43dc90`, 2026-12-13
- **Issue**: #17

## Why this matters

Tester feedback: once the wanted part is cut out, the source is junk to them. Removing it takes several steps today, and Explorer can't even delete it while the video is open, because the player holds the file. Others keep their sources, so this must be optional and off by default.

After this plan:
1. **File → Close video (Ctrl+W)** releases the video (the player, the keyframe scan, the thumbnails) and returns the window to the "no file" state. Useful on its own.
2. A checkbox next to the **Cut** button, **"Move the source to the Recycle Bin after cutting"** (on Linux: "to the trash"). When it is ticked and the cut **succeeds**, the app closes the video, then moves the source to the Recycle Bin. The window is ready for the next file.
3. A setting in the Settings dialog decides whether the box starts ticked. It is **off by default**.

## Safety rules — do not relax any of them

- **Recycle Bin / freedesktop trash only** (`QFile.moveToTrash`). Never `unlink`, `os.remove` or a permanent delete, not even as a fallback.
- Only after a cut whose `CutResult.status` is `SUCCEEDED`, whose `result.output` is not `None` and **exists as a file**, and when the output is **not the same file** as the source (`is_same_file`). Never on cancel or failure.
- The decision is taken **when the cut starts**: ticking or unticking the box during a cut changes nothing, and the box is disabled during a cut anyway.
- If moving fails (a network share, no trash, the file still in use), retry a few times (see Design), then **leave the file**, say so in the status line, and show an error dialog. The clip itself is never touched.
- Opening any file while attempts are still pending stops them (the source stays).

## Design (decided while planning)

- **Releasing the file works at once.** Verified on Windows 11 with PySide6 in this repo's venv (2026-12-13): after `QMediaPlayer.setSource(QUrl())` the source can be renamed immediately, and `QFile.moveToTrash` then returns `True`. A running ffprobe keyframe scan or ffmpeg thumbnail job is killed asynchronously, so a first attempt can still fail with the file in use: hence the retries. `QFile.moveToTrash(str)` returns a plain `bool` in this PySide6.
- **New seams** (all small):
  - `Player.unload()`: stops playback and releases the file.
  - `Session.clear()`: back to "no source"; the cut mode is kept.
  - `SourceOpener.close()`: forgets the current open (a pending probe answer is dropped) and cancels the keyframe scan. `Keyframer` becomes a `Protocol` with `__call__` and `cancel()`; the real `KeyframeProber` already has `cancel()`.
  - `clipper/platform/trash.py`: `move_to_trash(path) -> bool`, a thin, logged wrapper around `QFile.moveToTrash`. `MainWindow` takes it as an injected `trash` callable so the UI tests use a fake and **never touch a real Recycle Bin**.
  - The timeline already cancels its thumbnail jobs when the Session's source changes (`TimelineWidget._on_session_changed` calls `cancel_all()`), so `Session.clear()` covers thumbnails without new code.
- **Retries:** `TRASH_ATTEMPTS = 10`, `TRASH_RETRY_MS = 300` (module constants in `main_window.py`), scheduled with `QTimer.singleShot` (ADR 0004: no threads, no sleeping).
- **The setting:** `AppSettings.trash_source: bool`, default `False`, stored like `thumbnails` (`"true"`/`"false"`). The Settings dialog has a checkbox for it. `SettingsChanges` gets `trash_source_changed: bool = False`. When the dialog changes it, `main.py` sets the window's box to the new value at once.
- **Words per platform:** Windows says "Recycle Bin", Linux and others say "trash". Each sentence is a separate literal `self.tr(...)` string (the translation tools need literals); pick with `sys.platform == "win32"`.

## Current state (excerpts at `e43dc90`)

`src/clipper/player/qt_player.py`, the only real player:
```python
    def load(self, path: Path) -> None:
        self._fps = DEFAULT_FPS
        self._position = 0.0
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self.position_changed.emit(0.0)
```
`src/clipper/player/base.py` declares `class Player(Protocol)` with `position_changed`, `duration_changed`, `playing_changed`, `error`, `position`, `playing`, `widget()`, `load()`, `play()`, `pause()`, `seek()` and `step_frame()`.

`src/clipper/core/session.py`: `Session.load(source, media)` calls `self._update(source=..., media=..., start=0.0, end=float(media.duration), output=default_output_path(source))`. `_update(**fields)` assigns the private fields, then notifies the listeners once if `_snapshot()` changed. `is_same_file(a, b)` lives in the same module.

`src/clipper/core/opening.py`:
```python
type Keyframer = Callable[
    [Path, Callable[[tuple[float, ...]], None], Callable[[ProbeError], None]], None
]
...
class SourceOpener:
    def __init__(self, session, prober, keyframer=None, *, report): ...
        self._opening = 0  # bumped by every open(); only the latest probe answer counts
        self._reading = False
    def open(self, path):
        self._opening += 1
        ticket = self._opening
        def succeeded(media):
            if ticket != self._opening:
                return
            ...
```
`src/clipper/core/ffmpeg/probe.py:224` `class KeyframeProber(QObject)` has `__call__(source, on_success, on_failure)` and `cancel()` ("Forget the current request; its callbacks will not run. A running scan is killed.").

`src/clipper/ui/main_window.py` (892 lines):
- Constructor keyword arguments: `session, player, runner, prober, dialogs, ffmpeg, keyframer=None, thumbnails=None`. State: `self._running_mode`, `self._saved_output`.
- `_build()`: `self.preview` is a `QStackedWidget`: index 0 is `self.drop_hint`, index 1 is the player widget. The run row is `run_row.addWidget(self.progress, 1); run_row.addWidget(self.cut_button); run_row.addWidget(self.cancel_button)`.
- `_build_menus()`: an inner `action(text, name, slot, *shortcuts)` helper. The File menu is `menu(self.tr("&File"), self.open_action, self.settings_action, None, quit_action)`.
- `_on_open_event` handles `Loaded(path)` by `self._set_saved_output(None)`, `self.player.load(path)`, `self.preview.setCurrentIndex(1)`, status "Loaded {name}.".
- `start_cut()` sets `self._running_mode = job.mode`, `self._set_saved_output(None)`, `self.runner.start(job)`.
- `_on_finished(result)` handles `SUCCEEDED`: progress full, status `self.tr("Saved {path}").format(path=result.output)`, `self._set_saved_output(result.output)`, `QApplication.alert(self)`; then `CANCELLED` and failure branches; then `self._refresh_actions()`.
- `_refresh()` updates `source_label`, `media_info_label`, `length_label` and the position label **only when `s.source is not None`**, so today nothing resets them (the Session could never go back to no source).
- `_refresh_actions()` enables widgets from `running` and `loaded`; `self.open_action.setEnabled(not running)`.

`src/clipper/main.py`, in `run_gui`: `MainWindow(session=..., player=QtPlayer(app), ..., thumbnails=...)`, and `open_settings()` runs the dialog, then `if accepted and apply_changes(dialog.changes, settings, ...)`.

`src/clipper/ui/settings_dialog.py`: `SettingsChanges(theme_changed, mode_changed, restart_required)` is a frozen dataclass, built positionally in `accept()`. Checkboxes follow this pattern:
```python
        self.thumbnails_check = QCheckBox(self.tr("Show thumbnails on the timeline"))
        self.thumbnails_check.setObjectName("thumbnailsCheck")
        self.thumbnails_check.setToolTip(self.tr("They can take a long time to load on 4K videos."))
        self.thumbnails_check.setChecked(settings.thumbnails)
        ...
        form.addRow(self.thumbnails_check)
```

`src/clipper/platform/settings.py`, the pattern to copy:
```python
    @property
    def thumbnails(self) -> bool:
        """Timeline thumbnails; off by default because they load slowly on 4K videos."""
        value = self._qs.value("thumbnails")
        if isinstance(value, bool):
            return value
        return isinstance(value, str) and value.lower() == "true"

    @thumbnails.setter
    def thumbnails(self, value: bool) -> None:
        self._qs.setValue("thumbnails", "true" if value else "false")
```

Tests: `tests/support/fakes.py` has `FakePlayer` (records `loaded`, `seeks`, `steps`), `FakeProber` (pending answers; `succeed()`/`fail()`), `FakeKeyframer(FakeProber)`, `FakeDialogs` (records `errors` as `(title, text, details)`). `tests/ui/conftest.py` builds a `Harness` dataclass (`window, session, player, runner, prober, dialogs, keyframer, thumbnails, tmp, qtbot`) passed positionally, and `h.load()` opens a fake file. `tests/ui/test_main_window.py` has `click()` and `result(status, output=None, tail="", code=0)` helpers; `test_success_reports_the_output_path` (line ~428) is the exemplar for a cut that finishes. `tests/unit/test_opening.py` has the `Rig` fixture.

## Commands you will need

```
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m clipper --self-test
.venv\Scripts\python.exe scripts\translations.py update
.venv\Scripts\python.exe scripts\translations.py build
```
In Git Bash use forward slashes: `.venv/Scripts/python.exe -m pytest -q`. `uv` is not installed. The `.qm` files are gitignored; build them before running the UI tests.

## Scope

In scope:
- `src/clipper/player/base.py`, `src/clipper/player/qt_player.py`
- `src/clipper/core/session.py`, `src/clipper/core/opening.py`
- `src/clipper/platform/trash.py` (new), `src/clipper/platform/settings.py`
- `src/clipper/ui/main_window.py`, `src/clipper/ui/settings_dialog.py`, `src/clipper/main.py`
- `src/clipper/i18n/clipper_pl.ts`, `src/clipper/i18n/clipper_en.ts`
- `tests/support/fakes.py`, `tests/ui/conftest.py`, `tests/ui/test_main_window.py`, `tests/ui/test_settings_dialog.py`, `tests/unit/test_session.py`, `tests/unit/test_opening.py`, `tests/unit/test_settings_store.py`, `tests/integration/test_trash.py` (new)
- `TEST_PLAN.md`, `docs/adr/0011-source-to-trash.md` (new), `README.md` (the shortcuts table only)

Out of scope (do not touch): `plans/`, `site/`, `.github/`, `core/ffmpeg/*` (the `KeyframeProber` already has `cancel()`), `ui/timeline.py` (it already cancels thumbnails on a source change), the update-check code, packaging.

## Steps

### Step 1: `Session.clear()`

In `session.py`, after `load()`:
```python
    def clear(self) -> None:
        """Back to no Source (File → Close). The cut mode is kept."""
        self._update(source=None, media=None, start=0.0, end=0.0, output=None)
```
Tests in `tests/unit/test_session.py` (match the file's style and markers): after `load` then `clear`: `source is None`, `media is None`, `start == end == 0.0`, `output is None`, the mode set before is kept, `problems() == [Problem.NO_SOURCE]`, listeners notified exactly once; `clear()` on an empty Session notifies nobody.

Verify: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_session.py` passes.

### Step 2: `SourceOpener.close()` and the `Keyframer` protocol

In `opening.py`, replace the `Keyframer` type alias with a protocol (keep the name; `Protocol` from `typing`):
```python
class Keyframer(Protocol):
    """Finds a Source's Keyframes in the background; ``KeyframeProber`` in the app."""

    def __call__(
        self,
        path: Path,
        on_success: Callable[[tuple[float, ...]], None],
        on_failure: Callable[[ProbeError], None],
        /,
    ) -> None: ...

    def cancel(self) -> None:
        """Forget the current scan: its callbacks won't run, and a running scan is killed."""
        ...
```
Add to `SourceOpener`:
```python
    def close(self) -> None:
        """Forget the latest open: a probe answer still on its way is dropped, and the
        Keyframe scan is cancelled, so no child process keeps the file open."""
        self._opening += 1
        self._reading = False
        if self._keyframer is not None:
            self._keyframer.cancel()
```
In `tests/support/fakes.py`, give `FakeKeyframer` a `cancel_calls` counter and a `cancel()` that increments it (keep it a `FakeProber` subclass; add an `__init__` that calls `super().__init__(...)` and sets the counter).

Tests in `tests/unit/test_opening.py` using `Rig`:
- `close()` while a probe is pending: a later `prober.succeed(media_info(10))` adds no `Loaded` event and the Session stays empty; `opener.reading` is `False` right after `close()`.
- `close()` after a load calls `keyframer.cancel()` once.

Verify: `pytest -q tests/unit/test_opening.py` passes; `pyright` reports 0 errors (`KeyframeProber` must satisfy the protocol; if pyright says it doesn't, STOP).

### Step 3: `Player.unload()`

`base.py`: add `def unload(self) -> None: ...` with the docstring "Stop and release the file, so it can be moved or deleted."
`qt_player.py`:
```python
    def unload(self) -> None:
        self._player.stop()
        self._player.setSource(QUrl())
        self._fps = DEFAULT_FPS
        self._position = 0.0
        self.position_changed.emit(0.0)
```
`FakePlayer`: `self.unloads = 0` in `__init__`; `unload()` increments it, sets `position = 0.0` and `playing = False`.

### Step 4: `platform/trash.py`

```python
"""Moving a file to the Recycle Bin (Windows) or the freedesktop trash (Linux), never deleting it."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QFile

log = logging.getLogger(__name__)


def move_to_trash(path: Path) -> bool:
    """True when ``path`` is now in the trash. False leaves it where it was."""
    moved = bool(QFile.moveToTrash(str(path)))
    if not moved:
        log.warning("could not move %s to the trash", path)
    return moved
```
`tests/integration/test_trash.py`: one test only, with no side effects: a path that doesn't exist gives `False`. **Do not add a test that moves a real file**: it would fill the developer's Recycle Bin on every run. Mark it `@pytest.mark.phase(6)` and `@pytest.mark.req("F31")`.

### Step 5: The setting and the Settings dialog

`settings.py`: `trash_source` property + setter copying `thumbnails` exactly (default `False`), docstring: "Tick "Move the source to the Recycle Bin" when the app starts. Off by default."

`settings_dialog.py`:
- `SettingsChanges` gets a fourth field `trash_source_changed: bool = False`.
- A checkbox after `thumbnails_check`, object name `trashSourceCheck`. Text: Windows `self.tr("Move the source to the Recycle Bin after cutting")`, otherwise `self.tr("Move the source to the trash after cutting")`. Tooltip (one string on every platform): `self.tr("Sets the box next to the Cut button when Clipper Pro starts. The source goes there only after the clip has been saved.")`. Checked from `settings.trash_source`. `form.addRow(...)` it after the thumbnails row.
- In `accept()`: compute `trash_changed = self.trash_source_check.isChecked() != s.trash_source` before assigning, assign `s.trash_source`, and pass `trash_changed` to `SettingsChanges` (keyword `trash_source_changed=`).
- Update the module docstring's list ("language, theme, default cut mode, thumbnails, the source to the Recycle Bin, update check and the file-manager menu"); keep it wrapped under 100 columns.

Tests: `tests/unit/test_settings_store.py` (default `False`, round trip, a garbage value reads `False`), `tests/ui/test_settings_dialog.py` (the box reflects the setting; ticking it and accepting writes `True` and sets `changes.trash_source_changed`; accepting unchanged leaves it `False`). Follow the existing `thumbnails` tests in both files.

### Step 6: `MainWindow`: Close, the box, the move

Imports: `import sys`, `QTimer` from `PySide6.QtCore`, `is_same_file` from `clipper.core.session`, `from clipper.platform.trash import move_to_trash`.

Constants next to `PROGRESS_STEPS`: `TRASH_ATTEMPTS = 10` and `TRASH_RETRY_MS = 300`, with a comment: a killed keyframe or thumbnail job can hold the file for a moment.

Constructor: two new keyword arguments at the end, `trash: Callable[[Path], bool] = move_to_trash` and `trash_source: bool = False`. Store `self._trash = trash`. New state: `self._trash_after = False`, `self._running_source: Path | None = None`, `self._trash_ticket = 0`.

**Close action** in `_build_menus()`, right after `self.open_action`:
```python
        self.close_action = action(
            self.tr("&Close video"), "closeAction", self.close_file, "Ctrl+W"
        )
```
File menu becomes `self.open_action, self.close_action, self.settings_action, None, quit_action`.

**The box** in `_build()`, in the run row **between the progress bar and the Cut button**:
```python
        self.trash_check = named(QCheckBox(self._trash_text()), "trashSourceCheck")
        self.trash_check.setToolTip(...)
        self.trash_check.setChecked(trash_source)
```
`trash_source` must reach `_build()`: store it as `self._trash_source_default` before `_build()` runs, or set the box's state right after `_build()`. Tooltip: Windows `self.tr("After a successful cut, the source video goes to the Recycle Bin, where you can restore it. The clip is kept.")`, otherwise the same sentence with "trash". `_trash_text()` returns the Windows or the other literal (`"Move the source to the Recycle Bin after cutting"` / `"Move the source to the trash after cutting"`).

Public method:
```python
    def set_trash_source(self, checked: bool) -> None:
        """Settings changed the default: tick or untick the box next to Cut."""
        self.trash_check.setChecked(checked)
```

**`close_file()`** (public; also used by the move):
```python
    def close_file(self) -> None:
        """File → Close: release the video and go back to the "no file" state."""
        if self.runner.is_running():
            return
        name = self.session.source.name if self.session.source is not None else None
        self._release_source()
        if name is not None:
            self.status.setText(self.tr("Closed {name}.").format(name=name))
```
```python
    def _release_source(self) -> None:
        """Let go of the file: the player, the probe and the Keyframe scan, then the
        Session (the timeline cancels its thumbnail jobs when the Source goes away)."""
        self.player.unload()
        self.opener.close()
        self.session.clear()
        self.preview.setCurrentIndex(0)
        self.progress.setValue(0)
        self._refresh()
```
Do **not** clear `_saved_output` here: after a move, "Show in folder" must still point at the new clip.

**`_refresh()`**: add an `else:` branch to `if s.source is not None:` that resets `source_label` to `self.tr("No video loaded")` (the same literal as in `_build()`), its tooltip to `""`, and `media_info_label`, `length_label` and `position_label` to `""`.

**`_refresh_actions()`**: `self.close_action.setEnabled((loaded or self.opener.reading) and not running)` and `self.trash_check.setEnabled(not running)`.

**`open_file()`**: first line of the method body after the path check passes (just before `self.opener.open(path)`), add `self._trash_ticket += 1` so pending move attempts stop.

**`start_cut()`**: next to `self._running_mode = job.mode`, add `self._running_source = self.session.source` and `self._trash_after = self.trash_check.isChecked()`.

**`_on_finished()`**, in the `SUCCEEDED` branch, after the existing lines (status, `_set_saved_output`, alert):
```python
            source = self._running_source
            output = result.output
            if (
                self._trash_after
                and source is not None
                and output is not None
                and output.is_file()
                and not is_same_file(output, source)
            ):
                self._release_source()
                self._trash_ticket += 1
                self._move_to_trash(source, output, self._trash_ticket, TRASH_ATTEMPTS)
```
```python
    def _move_to_trash(self, source: Path, output: Path, ticket: int, attempts: int) -> None:
        if ticket != self._trash_ticket:  # another file was opened meanwhile: keep the source
            return
        saved = self.tr("Saved {path}").format(path=output)
        if self._trash(source):
            self.status.setText(f"{saved}. {self._trashed_text()}")
            return
        if attempts > 1:
            QTimer.singleShot(  # pyright: ignore[reportUnknownMemberType]
                TRASH_RETRY_MS, lambda: self._move_to_trash(source, output, ticket, attempts - 1)
            )
            return
        self.status.setText(f"{saved}. {self._not_trashed_text()}")
        self.dialogs.error(self.tr("Source not moved"), self._not_trashed_details(source), str(source))
```
Texts (Windows literal / other literal, each a separate `self.tr`):
- `_trashed_text()`: "The source was moved to the Recycle Bin." / "The source was moved to the trash."
- `_not_trashed_text()`: "The source could not be moved to the Recycle Bin." / "The source could not be moved to the trash."
- `_not_trashed_details(source)`: "The clip was saved, but “{name}” could not be moved to the Recycle Bin. It was left where it was." / the same with "trash", `.format(name=source.name)`.

Check how `"Saved {path}"` is used today: if the existing status has no trailing period, the f-string above adds one; keep it as written.

### Step 7: Wire it in `main.py`

- `MainWindow(..., trash_source=settings.trash_source)` (leave `trash` at its default, the real `move_to_trash`).
- In `open_settings()`, right after `accepted = dialog.exec()` and `dialog.deleteLater()`, before the `if accepted and apply_changes(...)` line:
```python
        if accepted and dialog.changes.trash_source_changed:
            window.set_trash_source(settings.trash_source)
```

### Step 8: Fakes, harness and the window's tests

- `tests/support/fakes.py`: add
```python
class FakeTrash:
    """The ``trash(path) -> bool`` seam. Answers from ``answers`` in order, then True."""

    def __init__(self) -> None:
        self.calls: list[Path] = []
        self.answers: list[bool] = []

    def __call__(self, path: Path) -> bool:
        self.calls.append(Path(path))
        return self.answers.pop(0) if self.answers else True
```
- `tests/ui/conftest.py`: build a `FakeTrash()`, pass `trash=trash` to `MainWindow` (**every harness window must get the fake**), and add a `trash: FakeTrash` field to `Harness` right after `thumbnails` (update the positional construction to match).
- `tests/ui/test_main_window.py`, new tests marked `@pytest.mark.req(...)` (F30 for Close, F31 for the move), using `click()`/`result()`. For a successful cut, create the output file first: `out = h.runner.jobs[0].final_output; out.write_bytes(b"clip")`.
  1. Close: after `h.load()`, `h.window.findChild(QAction, "closeAction").trigger()` → `h.player.unloads == 1`, `h.session.source is None`, `h.window.preview.currentIndex() == 0`, `sourceLabel` text is "No video loaded", `cutButton` disabled, `h.keyframer.cancel_calls >= 1`, status contains the file name.
  2. Close is disabled during a cut, and `close_file()` called during a cut changes nothing.
  3. Close while the probe is pending (`h.prober.auto = None`, `h.window.open_file(h.make_source())`): `closeAction` is enabled; after `close_file()`, `h.prober.succeed(media_info(10))` loads nothing.
  4. The box starts unticked, and ticked with `trash_source=True` (build a window with `harness()` and call `set_trash_source(True)`, or pass the argument if the harness allows it; don't change the harness's signature beyond the `trash` fake).
  5. Ticked + `SUCCEEDED` with an existing output → `h.trash.calls == [source]`, `h.player.unloads == 1`, `h.session.source is None`, status contains the output path, `showInFolderButton` is visible.
  6. Not moved: unticked; `CANCELLED`; `FAILED`; `SUCCEEDED` whose output file doesn't exist. `h.trash.calls == []` in each.
  7. The decision is taken at the start: tick, start the cut, untick via `h.window.trash_check.setChecked(False)` while running, finish `SUCCEEDED` → moved. And the box is disabled while running.
  8. Retry: `h.trash.answers = [False, True]`, `monkeypatch.setattr(main_window, "TRASH_RETRY_MS", 1)` → `qtbot.waitUntil(lambda: len(h.trash.calls) == 2)`, no error dialog.
  9. Gives up: `h.trash.answers = [False] * main_window.TRASH_ATTEMPTS` with the short retry → waits until `len(h.dialogs.errors) == 1`, then `len(h.trash.calls) == TRASH_ATTEMPTS`.
  10. Opening a file stops pending attempts: answers `[False] * 10`, `TRASH_RETRY_MS` = 50, then `h.load(name="drugi.mp4")` right after the cut finishes; wait 300 ms (`h.qtbot.wait(300)`); `len(h.trash.calls) == 1` and no error dialog.
  Access `qtbot` as `h.qtbot`. Import the module under test with `import clipper.ui.main_window as main_window` inside the test, as `test_success_flashes_the_taskbar` does.
- If an existing test asserts the exact File menu or the exact shortcut list, update it for Close (Ctrl+W).

Verify: `pytest -q tests/ui` passes.

### Step 9: Translations, requirements, docs

- `scripts/translations.py update`, then translate every new entry in `clipper_pl.ts` (no `type="unfinished"` left), then `build`. Polish (the app calls the Cut button "Przytnij"):
  - "&Close video" → "&Zamknij wideo"; "Closed {name}." → "Zamknięto {name}."
  - "Move the source to the Recycle Bin after cutting" → "Po przycięciu przenieś źródło do Kosza"; the trash variant → "Po przycięciu przenieś źródło do kosza"
  - Window tooltips → "Po udanym przycięciu źródło trafia do Kosza, skąd można je przywrócić. Klip zostaje." / "… do kosza, …"
  - Settings tooltip → "Ustawia pole obok przycisku Przytnij przy starcie Clipper Pro. Źródło trafia tam dopiero po zapisaniu klipu."
  - "The source was moved to the Recycle Bin." → "Źródło przeniesiono do Kosza." / "… do kosza."
  - "The source could not be moved to the Recycle Bin." → "Nie udało się przenieść źródła do Kosza." / "… do kosza."
  - "Source not moved" → "Nie przeniesiono źródła"
  - "The clip was saved, but “{name}” could not be moved to the Recycle Bin. It was left where it was." → "Klip zapisano, ale nie udało się przenieść „{name}” do Kosza. Plik został na miejscu." / "… do kosza. …"
  - `clipper_en.ts`: follow what the file does for existing entries (`update` handles it; leave English entries as the tool leaves them).
- `TEST_PLAN.md` §2 requirements table, after F29:
  - `| F30 | File → Close video (Ctrl+W) releases the video (player, probe, keyframe scan, thumbnails) and returns to the "no file" state | issue #17 | 6 | auto |`
  - `| F31 | Optional: after a successful cut, the source goes to the Recycle Bin (Linux: the trash), never deleted; off by default (Settings), decided when the cut starts, retried, reported when it fails | issue #17, ADR 0011 | 6 | auto |`
  - In the contracts section (§5), add `Player.unload()`, `Session.clear()`, `SourceOpener.close()` and `platform.trash.move_to_trash(path) -> bool` where the neighbouring entries for those modules are, one line each, in the existing style.
- `docs/adr/0011-source-to-trash.md`, in the style of `docs/adr/0005-temp-file-atomic-replace.md` (read it first): the context (tester request), the decision (the Safety rules above, the retries, off by default), and the options rejected: a permanent delete (not recoverable), and a "Delete source" button (an extra step, and the player still holds the file).
- `README.md` shortcuts table: a row `| Ctrl+W | Close the video |` after `Ctrl+O`.

### Step 10: The full gate

Run all five commands from "Commands you will need" (plus `translations.py build` before pytest). Expected: ruff "All checks passed!", format clean, pyright `0 errors`, pytest all passed (more than 617), self-test ends with `self-test OK`.

## Test plan

Unit: `Session.clear`, `SourceOpener.close`, `AppSettings.trash_source`. UI: Close, the box, every safety rule, retry, giving up, a newer open stopping attempts, the Settings checkbox. Integration: `move_to_trash` on a missing file. The real Recycle Bin and the real player release are the owner's manual check (they need a real file and a real Recycle Bin).

## Done criteria

- The full gate passes as in Step 10.
- `grep -rn "unlink\|os.remove\|remove(" src/clipper/ui/main_window.py src/clipper/platform/trash.py` finds nothing new.
- `grep -c 'type="unfinished"' src/clipper/i18n/clipper_pl.ts` prints `0`.
- `git status` shows only files listed in Scope.

## STOP conditions

- `KeyframeProber` doesn't satisfy the new `Keyframer` protocol and the fix would need changes in `core/ffmpeg/`.
- The architecture test (`tests/unit/test_architecture.py`) fails because of an import this plan asks for.
- Any existing test fails for a reason other than the File menu or shortcut list gaining Close.
- `QFile.moveToTrash` doesn't return a `bool` in this PySide6.

## Maintenance notes

- With the cut queue (#1), the source must go to the trash only after **the whole queue** succeeds: move the decision from `_on_finished` to the queue's end.
- Anything new that opens the source in the background (a waveform job, #2) must be cancelled in `_release_source()`, or the move will need its retries every time.
- Never add a fallback that deletes the file when the trash fails.
