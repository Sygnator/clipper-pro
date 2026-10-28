# Plan 019: A successful cut is reported without a modal dialog

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 2e37827..HEAD -- src/clipper/ui/main_window.py src/clipper/ui/dialogs.py src/clipper/main.py src/clipper/platform tests/support/fakes.py tests/ui/test_main_window.py src/clipper/i18n`
> If an in-scope file changed since this plan was written, compare the
> "Current state" excerpts with the live code. A mismatch is a STOP condition.

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: direction (UX, tester feedback)
- **Planned at**: commit `2e37827`, 2026-10-28
- **Issue**: #16

## Why this matters

After every successful cut, the app opens a modal "Done" box with the output path, and the user has to close it with OK. The status line under the progress bar already says "Saved {path}". A tester who cuts many files in a row reported the box as one useless click per file. It was kept only for parity with the legacy Tk app, and that decision is now reversed.

After this plan:
- success shows the status line plus a **"Show in folder"** button that opens Explorer with the clip selected;
- if the window isn't in front, its taskbar button flashes.

Failures stay modal, because the user must see the stderr. Cancelling stays silent, as it is today.

**Owner's decision:** there is **no** setting to bring the dialog back. Don't add one.

## Current state

- `src/clipper/ui/main_window.py`: the main window. It owns no process logic. Things it can't do itself are injected (`Dialogs`, `Runner`, …) or sent out as signals that `main.py` handles.
  - Signals, lines 109–112:
    ```python
    # Menu requests the window can't serve itself; main.py owns settings and the app.
    settings_requested = Signal()
    about_requested = Signal()
    log_folder_requested = Signal()
    ```
  - `Dialogs` Protocol, lines 82–93. It includes `def info(self, title: str, text: str) -> None: ...` (line 85).
  - Status label, lines 318–320, the last widget before `self.setCentralWidget(central)`:
    ```python
    self.status = named(QLabel(), "statusLabel")
    self.status.setWordWrap(True)
    root.addWidget(self.status)
    ```
  - Loading, in `open_file`'s inner `succeeded` (lines 411–421): it sets the status to `"Loaded {name}."`.
  - `start_cut` (lines 592–634) ends with:
    ```python
    self.player.pause()
    self.progress.setValue(0)
    self.status.setText(self.tr("Cutting…"))
    self._running_mode = job.mode
    self.runner.start(job)
    self._refresh_actions()
    ```
  - `_on_finished` (lines 645–671), the success branch:
    ```python
    if result.status is CutStatus.SUCCEEDED:
        self.progress.setValue(PROGRESS_STEPS)
        self.status.setText(self.tr("Saved {path}").format(path=result.output))
        self.dialogs.info(
            self.tr("Done"), self.tr("The clip was saved:\n{path}").format(path=result.output)
        )
    ```
    `result.output` is a `Path | None` (`CutResult` in `src/clipper/core/ffmpeg/runner.py`). On success it is the final output path.
  - The `QApplication` isn't imported yet. The `PySide6.QtWidgets` import block is at lines 23–40.
- `src/clipper/ui/dialogs.py:34-35`: `QtDialogs.info` (a `QMessageBox` information box). Its **only** caller is `main_window.py:652`, as `grep -rn "\.info(" src` confirms.
- `src/clipper/main.py`: `run_gui()` wires the window.
  - Qt is imported inside the function (lines 166–168): `from PySide6.QtCore import QCoreApplication, QProcess, QTimer, QUrl` and `from PySide6.QtGui import QDesktopServices`.
  - The log-folder wiring is the pattern to copy (lines 293–295):
    ```python
    window.log_folder_requested.connect(
        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(dirs.log_dir)))
    )
    ```
  - `QProcess.startDetached(program, arguments)` is already used at line 326.
- `src/clipper/platform/`: OS-specific helpers (`paths.py`, `settings.py`, `shell_integration_win.py`, …).
  - For a pure function that takes the platform as a parameter, follow the pattern in `src/clipper/core/ffmpeg/locate.py:33`:
    ```python
    def executable_name(tool: str, platform: str = sys.platform) -> str:
        return f"{tool}.exe" if platform == "win32" else tool
    ```
- Architecture rules (`tests/unit/test_architecture.py`): never import `subprocess`, `threading` or `tkinter`. External programs run through `QProcess` (ADR 0004).
- Tests:
  - `tests/support/fakes.py:154-185`: `FakeDialogs` records `infos: list[tuple[str, str]]` (line 157) and has `info()` (lines 169–170).
  - `tests/ui/test_main_window.py`:
    - The `harness` fixture comes from `tests/ui/conftest.py`. `h.child("name")` finds a widget by objectName, `h.load()` opens a file, and `h.runner.finish(result(...))` ends a cut. `click(widget)` and `result(status, output, tail, code)` are helpers at the top of the file.
    - `test_success_reports_the_output_path` (line 375):
      ```python
      h.runner.finish(result(CutStatus.SUCCEEDED, out))
      assert len(h.dialogs.infos) == 1
      assert str(out) in h.dialogs.infos[0][1]
      ```
    - `assert h.dialogs.infos == []` appears at line 400 (`test_cancel_shows_no_error`) and line 476 (`test_closing_during_a_cut_cancels_then_closes`).
  - Tests cite requirement IDs with `@pytest.mark.req(...)` (the IDs come from `TEST_PLAN.md` §6). Keep the markers on the tests you edit. A new test may reuse its neighbours' IDs; never invent a new ID.
  - Unit-test exemplar: `tests/unit/test_locate.py`. It loads the module with `require("clipper.core.ffmpeg.locate", phase=1)` from `tests.support.phase` and parametrizes over `platform`.
- Translations:
  - The UI strings use `self.tr(...)`.
  - The catalogues are `src/clipper/i18n/clipper_pl.ts` and `clipper_en.ts`, with their compiled `.qm` files (both committed).
  - `scripts/translations.py update` runs `pyside6-lupdate -no-obsolete`; `build` runs `pyside6-lrelease`.
  - `tests/ui/test_i18n.py` fails if any entry is `unfinished`.

## Commands you will need

`uv` isn't installed on this machine. Run everything through the venv, from the repo root:

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `.venv\Scripts\python.exe -m ruff check .` | exit 0 |
| Format | `.venv\Scripts\python.exe -m ruff format --check .` | exit 0 |
| Types | `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | 0 errors |
| Window tests | `.venv\Scripts\python.exe -m pytest -q tests/ui/test_main_window.py` | all pass |
| All tests | `.venv\Scripts\python.exe -m pytest -q` | all pass |
| Self-test | `.venv\Scripts\python.exe -m clipper --self-test` | self-test OK |
| Translations | `.venv\Scripts\python.exe scripts/translations.py update`, then `… build` | exit 0 |

## Scope

**In scope** (the only files you may modify):
- `src/clipper/ui/main_window.py`
- `src/clipper/ui/dialogs.py`
- `src/clipper/platform/reveal.py` (create)
- `src/clipper/main.py`
- `src/clipper/i18n/clipper_pl.ts`, `clipper_en.ts`, `clipper_pl.qm`, `clipper_en.qm`
- `tests/support/fakes.py`
- `tests/ui/test_main_window.py`
- `tests/unit/test_reveal.py` (create)
- `plans/README.md` (your status row only)

**Out of scope** (don't touch):
- The failure dialog (`dialogs.error` in `_on_finished`) and the cancel branch. They stay as they are.
- A setting to bring back the success dialog (the owner decided against it), and `AppSettings` / `settings_dialog.py`.
- System-tray notifications.
- `BLUEPRINT.md`. It describes the *legacy* app, so its "On success it shows a dialog" line is historical.

## Git workflow

- Branch: `feature/16-no-success-dialog` (already created by the owner).
- **Don't commit or push.** The owner makes GPG-signed commits personally.

## Steps

### Step 1: A pure `reveal_command`

Create `src/clipper/platform/reveal.py`:

```python
"""How to show a file selected in the system file manager."""

from __future__ import annotations

import sys
from pathlib import Path


def reveal_command(path: Path, platform: str = sys.platform) -> tuple[str, list[str]] | None:
    """The program and arguments that open the file manager with ``path`` selected.

    None where there's no portable way to select a file; the caller opens the folder.
    """
    if platform == "win32":
        # Two arguments, as Qt Creator does: QProcess quotes the path, Explorer joins them.
        return "explorer.exe", ["/select,", str(path)]
    return None
```

Don't import Qt or `subprocess` here.

Create `tests/unit/test_reveal.py`, modelled on `tests/unit/test_locate.py`:
- `reveal = require("clipper.platform.reveal", phase=5)`.
- `test_windows_selects_the_file`: for `Path(r"C:\Filmy\film wakacyjny ż.mp4")` and `"win32"`, the result is `("explorer.exe", ["/select,", r"C:\Filmy\film wakacyjny ż.mp4"])`. Build the expected string with `str(path)`, so the test also passes on Linux.
- `test_other_platforms_have_no_command`: parametrize `"linux"` and `"darwin"`; the result is `None`.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/unit/test_reveal.py tests/unit/test_architecture.py` → all pass.

### Step 2: The window reports success without a dialog

In `src/clipper/ui/main_window.py`:

1. Add `QApplication` to the `PySide6.QtWidgets` import list (keep the list alphabetical).
2. Add a signal after `log_folder_requested`:
   ```python
   show_in_folder_requested = Signal(object)  # (path: Path) the saved clip
   ```
3. In `__init__`, next to the other private fields (`self._running_mode = None`), add `self._saved_output: Path | None = None`.
4. Replace the status block (lines 318–320) with a row:
   ```python
   status_row = QHBoxLayout()
   self.status = named(QLabel(), "statusLabel")
   self.status.setWordWrap(True)
   self.show_in_folder_button = named(
       QPushButton(self.tr("Show in folder")), "showInFolderButton"
   )
   self.show_in_folder_button.setToolTip(self.tr("Open the folder with the saved clip"))
   self.show_in_folder_button.clicked.connect(self._show_in_folder)
   self.show_in_folder_button.hide()
   status_row.addWidget(self.status, 1)
   status_row.addWidget(self.show_in_folder_button)
   root.addLayout(status_row)
   ```
5. Add a helper in the `# === cutting` section:
   ```python
   def _set_saved_output(self, path: Path | None) -> None:
       """Remember the last saved clip; the Show in folder button follows it."""
       self._saved_output = path
       self.show_in_folder_button.setVisible(path is not None)

   def _show_in_folder(self) -> None:
       if self._saved_output is not None:
           self.show_in_folder_requested.emit(self._saved_output)
   ```
6. Call `self._set_saved_output(None)`:
   - in `start_cut`, just before `self.runner.start(job)`;
   - in `open_file`'s `succeeded`, right after `self.session.load(path, media)`.
7. Replace the success branch of `_on_finished` with:
   ```python
   if result.status is CutStatus.SUCCEEDED:
       self.progress.setValue(PROGRESS_STEPS)
       self.status.setText(self.tr("Saved {path}").format(path=result.output))
       self._set_saved_output(result.output)
       QApplication.alert(self)  # flashes the taskbar button only if the window isn't active
   ```
   Leave the CANCELLED and FAILED branches unchanged. The button is already hidden from `start_cut`.
8. Delete `def info(self, title: str, text: str) -> None: ...` from the `Dialogs` Protocol.

**Verify**: `grep -n "dialogs.info\|def info" src/clipper/ui/main_window.py` → no output.

### Step 3: Remove the unused dialog

- Delete `QtDialogs.info` (lines 34–35) from `src/clipper/ui/dialogs.py`.
- Delete `info()` and the `self.infos` field from `FakeDialogs` in `tests/support/fakes.py`.

**Verify**: `grep -rn "def info\|\.infos\|dialogs\.info" src tests` → output only from `tests/ui/test_main_window.py`. You fix those lines in Step 5.

### Step 4: Wire the request in `main.py`

In `run_gui()`, right after the `log_folder_requested` wiring (around line 295), add:

```python
def show_in_folder(path: Path) -> None:
    command = reveal_command(path) if path.exists() else None
    if command is not None:
        QProcess.startDetached(*command)
    else:  # no file manager command here, or the clip was moved: open the folder
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

window.show_in_folder_requested.connect(show_in_folder)
```

- Add `from clipper.platform.reveal import reveal_command` to the function-local imports, next to `from clipper.platform.logs import …`.
- `QProcess`, `QUrl` and `QDesktopServices` are already imported there.
- If pyright complains that `QProcess.startDetached(*command)` doesn't match an overload, unpack explicitly: `program, arguments = command; QProcess.startDetached(program, arguments)`.

**Verify**: `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → 0 errors.

### Step 5: Tests for the window

In `tests/ui/test_main_window.py`:

1. Rewrite `test_success_reports_the_output_path` (keep `@pytest.mark.req("F9", "F10")`):
   - after `finish(SUCCEEDED, out)`:
     - `h.dialogs.errors == []`;
     - `str(out) in h.child("statusLabel").text()`;
     - `not h.child("showInFolderButton").isHidden()`.
   - Collect the signal: `requested = []`, `h.window.show_in_folder_requested.connect(requested.append)`, then `click(h.child("showInFolderButton"))`. Assert `requested == [out]`.
   - Keep the existing button-state assertions (Cut enabled, Cancel disabled, Open enabled).
2. In `test_cancel_shows_no_error` (line 400) and `test_closing_during_a_cut_cancels_then_closes` (line 476), replace `assert h.dialogs.infos == []` with `assert h.child("showInFolderButton").isHidden()`.
3. New test `test_success_flashes_the_taskbar` (`@pytest.mark.req("F9", "F10")`). Patch the **module attribute**, not the Shiboken class:
   ```python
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
   ```
4. New test `test_show_in_folder_only_after_success` (`@pytest.mark.req("F11", "F12")`):
   - At start, `showInFolderButton` is hidden.
   - After a SUCCEEDED cut, it's shown.
   - Start another cut (`click(h.child("cutButton"))`; answer the overwrite prompt with the default `FakeDialogs.overwrite_answer = True`). It's hidden again.
   - Finish that cut as `CutStatus.FAILED` (`tail="x", code=1`). It's still hidden.
   - Start another cut and finish it as `CutStatus.CANCELLED` (`code=None`). It's still hidden.
   - `h.load(name="drugi.mp4")` after a success also hides it.

   The first SUCCEEDED cut writes nothing to disk with the fake runner, so the overwrite prompt may not appear. That's fine either way.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/ui/test_main_window.py tests/unit/test_reveal.py` → all pass, including 3 new tests (plus the parametrized reveal cases).

### Step 6: Translations

1. Run `.venv\Scripts\python.exe scripts/translations.py update`. With `-no-obsolete`, it drops "Done" and "The clip was saved:\n{path}" and adds the two new strings.
2. In `src/clipper/i18n/clipper_pl.ts`, fill in:
   - "Show in folder" → "Pokaż w folderze";
   - "Open the folder with the saved clip" → "Otwórz folder z zapisanym klipem".
3. In `clipper_en.ts`, fill in the same English text. Look at how other entries in `clipper_en.ts` are filled and match them.
4. Remove `type="unfinished"` from both new entries in both files.
5. Run `.venv\Scripts\python.exe scripts/translations.py build`.

The update may reformat the `.ts` files (line numbers in `<location>`). That's expected churn.

**Verify**:
- `grep -c "unfinished" src/clipper/i18n/clipper_pl.ts src/clipper/i18n/clipper_en.ts` → `0` for both.
- `.venv\Scripts\python.exe -m pytest -q tests/ui/test_i18n.py` → all pass.

### Step 7: Full gate

Run every command in "Commands you will need". All must pass.

## Test plan

- `tests/unit/test_reveal.py` (new): the Windows command for a path with spaces and Polish letters, and `None` on linux/darwin.
- `tests/ui/test_main_window.py`:
  - the rewritten success test (no dialog, status, button, signal payload);
  - the new taskbar alert test;
  - the new button-lifecycle test (hidden at start, after a new cut, after FAILED/CANCELLED, after loading another file);
  - two edited assertions in the cancel and close tests.
- No test runs a real Explorer. `main.py`'s `show_in_folder` is wiring, checked by hand (see Done criteria).

## Done criteria

- [ ] `.venv\Scripts\python.exe -m ruff check .` exit 0
- [ ] `.venv\Scripts\python.exe -m ruff format --check .` exit 0
- [ ] `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` 0 errors
- [ ] `.venv\Scripts\python.exe -m pytest -q` all pass, including the new tests
- [ ] `.venv\Scripts\python.exe -m clipper --self-test` OK
- [ ] `grep -rn "dialogs\.info\|def info\|\.infos" src tests` → no matches
- [ ] `grep -c "unfinished" src/clipper/i18n/*.ts` → 0 for both
- [ ] `git status` shows only in-scope files
- [ ] Manual check (owner), `.venv\Scripts\python.exe -m clipper`:
  - a cut ends without a dialog;
  - "Show in folder" opens Explorer with the clip selected, for a path with spaces and Polish letters;
  - with another window focused, the taskbar button flashes when the cut ends;
  - a failing cut still shows the error dialog;
  - a cancelled cut shows no button.
- [ ] `plans/README.md` row for 019 updated

## STOP conditions

- The success branch of `_on_finished` or the `Dialogs` Protocol doesn't match the excerpts above.
- `grep -rn "\.info(" src` finds a caller of `dialogs.info` other than `main_window.py:652`. Removing `info` would then break it; report instead.
- Patching `clipper.ui.main_window.QApplication` breaks other window tests (a sign the module uses `QApplication` for something else by then).
- `pyside6-lupdate` isn't found by `scripts/translations.py`. Don't hand-edit the `.ts` structure; report.
- Making the tests pass seems to need a change to `CutRunner`, `CutResult` or the failure/cancel branches.

## Maintenance notes

- **Cut queue (#1):** when one source can produce several clips, decide whether "Show in folder" shows the last clip or the folder. The flash should fire once per queue, not once per clip.
- **Recycle Bin (#17):** this plan's status text ("Saved {path}") is where #17 will append "and the source was moved to the Recycle Bin". `_set_saved_output` stays valid, because the clip, not the source, is what gets revealed.
- **Linux (#7, 1.2.0):**
  - `reveal_command` returns `None` there, so the folder opens without selecting the file.
  - The freedesktop `org.freedesktop.FileManager1.ShowItems` D-Bus call could select it later. Add it in `reveal.py` behind the same function.
- **Reviewers should check:**
  - the button is hidden in every non-success path;
  - `QApplication.alert` is called only on success;
  - `QtDialogs.info` has no remaining caller.
