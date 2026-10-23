# Plan 003: Closing the window during a cut asks first and leaves no partial file

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ede318b..HEAD -- src/clipper/ui/main_window.py src/clipper/ui/dialogs.py tests/support/fakes.py tests/ui/test_main_window.py src/clipper/i18n TEST_PLAN.md`
> Plan 002 legitimately reorders three lines in `MainWindow.start_cut`. Any
> other mismatch with the excerpts below is a STOP condition.

## Status

- **Priority**: P1
- **Effort**: S–M
- **Risk**: LOW
- **Depends on**: plans/002-runner-reports-asynchronously.md (`cancel()` must always produce exactly one later `finished`)
- **Category**: bug
- **Planned at**: commit `ede318b`, 2026-10-23

## Why this matters

ADR 0005 promises: "Cancelled and failed cuts leave nothing behind." But `MainWindow` has no `closeEvent`. If the user closes the window while a cut is running:
- the app quits without a warning;
- the FFmpeg QProcess is killed when Qt tears down;
- `CutRunner._finish`, the only code that deletes the temp file, never runs.

The result is an orphan `<stem>.clipper-part<ext>` next to the output on every such close. The user also loses a long Accurate encode without being asked. After this plan, closing during a cut asks "Stop the cut and close?". **No** keeps the window open and the cut running. **Yes** cancels the cut, waits for the runner's `CANCELLED` (which deletes the temp file) and then closes.

## Current state

- **`src/clipper/ui/main_window.py`:** `MainWindow(QMainWindow)`. It has no `closeEvent`. The relevant pieces:
  - `Dialogs` Protocol, lines 67–76:
    ```python
    class Dialogs(Protocol):
        def error(self, title: str, text: str, details: str = "") -> None: ...
        def info(self, title: str, text: str) -> None: ...
        def confirm_overwrite(self, path: Path) -> bool: ...
        def choose_source(self) -> Path | None: ...
        def choose_output(self, suggested: Path) -> Path | None: ...
    ```
  - `__init__` sets `self._probe_token = 0` and `self._probing = False` (lines 106–107).
  - `_on_finished(self, result: CutResult)` (lines 539–562):
    - shows `dialogs.info` on success, a status message on cancel, and `dialogs.error` on failure;
    - then calls `self._refresh_actions()`.
- **`src/clipper/ui/dialogs.py`:** `QtDialogs`. `confirm_overwrite` (lines 37–45) is the exemplar to copy:
  ```python
  def confirm_overwrite(self, path: Path) -> bool:
      box = self._box(
          QMessageBox.Icon.Question,
          self.tr("File exists"),
          self.tr("{name} already exists.\nDo you want to replace it?").format(name=path.name),
      )
      box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
      box.setDefaultButton(QMessageBox.StandardButton.No)
      return box.exec() == QMessageBox.StandardButton.Yes
  ```
- **`tests/support/fakes.py`:** `FakeDialogs` (lines 120–145). It records calls in lists and returns configurable answers, e.g. `overwrite_answer = True` and `overwrite_prompts: list[Path]`. `FakeRunner` (lines 62–87) has `cancel_calls` and the test helper `finish(result)`.
- **`tests/ui/test_main_window.py`:** `harness()` fixture from `tests/ui/conftest.py`. The helpers are `click(widget)`, `result(status, output=None, tail="", code=0)`, `h.load()` and `h.child(name)`. The exemplar is `test_escape_cancels_a_running_cut` (around line 402):
  ```python
  def test_escape_cancels_a_running_cut(harness) -> None:
      h = harness()
      h.load()
      click(h.child("cutButton"))
      QTest.keyClick(h.window, Qt.Key.Key_Escape)
      assert h.runner.cancel_calls == 1
  ```
- **Translations:**
  - UI strings go through `self.tr(...)`. The catalogues are `src/clipper/i18n/clipper_pl.ts` (must be 100% translated: `tests/ui/test_i18n.py::test_polish_catalogue_is_complete`) and `clipper_en.ts` (identity translations).
  - Regenerate them with `uv run python scripts/translations.py update`. Then fill in each new `<translation type="unfinished"></translation>` by hand.
- **TEST_PLAN.md §5.5** lists the `dialogs` interface. TEST_PLAN §8 says that interface changes update §5 and the tests in the same change.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Lint | `uv run ruff check . && uv run ruff format --check .` | exit 0 |
| Types | `uv run pyright` | `0 errors` |
| UI tests | `uv run pytest tests/ui -q` | all pass |
| Update catalogues | `uv run python scripts/translations.py update` | exit 0, .ts files rewritten |
| Full suite | `uv run pytest -q` | all pass |

## Scope

**In scope:**
- `src/clipper/ui/main_window.py`
- `src/clipper/ui/dialogs.py`
- `tests/support/fakes.py` (`FakeDialogs` only)
- `tests/ui/test_main_window.py`
- `src/clipper/i18n/clipper_pl.ts`
- `src/clipper/i18n/clipper_en.ts`
- `TEST_PLAN.md` (§5.5)

**Out of scope:**
- `runner.py`: plan 002 already guarantees that `cancel()` produces exactly one later `CANCELLED`.
- `main.py`: no `aboutToQuit` hooks. The window's `closeEvent` is the single exit gate.
- Cleaning up stale `*.clipper-part.*` files from earlier crashes: a different feature. Don't add it.

## Git workflow

- Current branch. **Do NOT commit or push.** The owner commits (GPG-signed).

## Steps

### Step 1: Extend the Dialogs interface

1. Add `def confirm_quit_during_cut(self) -> bool: ...` to the `Dialogs` Protocol in `main_window.py`.
2. Implement it in `QtDialogs`, copying `confirm_overwrite`:
   - Title: `self.tr("Stop the cut?")`.
   - Text: `self.tr("A cut is still running. Stop it and close the app?\nThe unfinished clip will be deleted.")`.
   - Buttons Yes/No, default No.
3. In `FakeDialogs`, add `self.quit_answer = True` and `self.quit_prompts = 0` in `__init__`, plus:
   ```python
   def confirm_quit_during_cut(self) -> bool:
       self.quit_prompts += 1
       return self.quit_answer
   ```

**Verify**: `uv run pyright` → `0 errors`.

### Step 2: `closeEvent` and close-after-cancel

In `MainWindow`:
1. In `__init__`, add `self._close_when_idle = False`, next to `self._probing`.
2. Add a new section above `# ===... views`, following the file's `# ====...` section style:
   ```python
   def closeEvent(self, event: QCloseEvent) -> None:
       if not self.runner.is_running():
           event.accept()
           return
       event.ignore()
       if self._close_when_idle or not self.dialogs.confirm_quit_during_cut():
           return
       self._close_when_idle = True
       self._cancel()  # the window closes when the runner reports back
   ```
   Import `QCloseEvent` from `PySide6.QtGui`.
3. At the very top of `_on_finished`, add:
   ```python
   if self._close_when_idle:
       self.close()
       return
   ```
   This skips the dialogs on the way out. A cut that happened to *succeed* just before the cancel arrived is kept, because the runner already committed it.

**Verify**: `uv run pytest tests/ui/test_main_window.py -q` → all existing tests pass.

### Step 3: Translations

1. Run `uv run python scripts/translations.py update`.
2. In `clipper_pl.ts`, fill in the two new messages:
   - "Stop the cut?" → `Przerwać przycinanie?`
   - The long text → `Przycinanie wciąż trwa. Przerwać je i zamknąć aplikację?\nNiedokończony klip zostanie usunięty.`
   - Keep the `\n` as a real newline, matching how the existing "{name} already exists.\nDo you want to replace it?" entry is stored in the file.
   - Remove `type="unfinished"`.
3. In `clipper_en.ts`, set each new translation to the source text and remove `type="unfinished"`.

**Verify**: `uv run pytest tests/ui/test_i18n.py -q` → all pass.

### Step 4: Tests and TEST_PLAN

1. Write the tests below.
2. In TEST_PLAN §5.5 `dialogs`, add `confirm_quit_during_cut() -> bool`.
3. Add a sentence: "Closing the window during a cut asks first; on Yes the cut is cancelled and the window closes after `finished`."

**Verify**: `uv run pytest -q` → all pass.

## Test plan

Add these to `tests/ui/test_main_window.py`, next to `test_escape_cancels_a_running_cut`. Each test calls `h.window.show()` before `h.window.close()`. All are marked `@pytest.mark.req("A2", "F11")`.

1. **`test_closing_while_idle_does_not_ask`:** `h.load()`, `show()`, `close()`.
   - `h.dialogs.quit_prompts == 0`
   - `not h.window.isVisible()`
2. **`test_closing_during_a_cut_can_be_refused`:** set `h.dialogs.quit_answer = False`, load, click `cutButton`, `show()`, `close()`.
   - `quit_prompts == 1`
   - `h.runner.cancel_calls == 0`
   - `h.window.isVisible()`
3. **`test_closing_during_a_cut_cancels_then_closes`:** load, click `cutButton`, `show()`, `close()`.
   - `cancel_calls == 1` and `h.window.isVisible()`, because the window waits for the runner.
   - Then `h.runner.finish(result(CutStatus.CANCELLED, code=None))`.
   - `not h.window.isVisible()`
   - `h.dialogs.errors == []` and `h.dialogs.infos == []`

## Done criteria

- [ ] ruff (check and format) exits 0; `uv run pyright` reports `0 errors`
- [ ] `uv run pytest -q` exits 0, with 3 new tests passing and `test_polish_catalogue_is_complete` passing
- [ ] `grep -n "def closeEvent" src/clipper/ui/main_window.py` returns one line
- [ ] Manual check, with `vendor/ffmpeg` present:
  1. `uv run python -m clipper "<a long video>"` and choose Accurate mode.
  2. Click Cut, then close the window and answer **Yes**. The window closes within a few seconds, and no `*.clipper-part.*` file is left in the output folder.
  3. Repeat and answer **No**. The cut continues and finishes normally.
- [ ] Only in-scope files changed, plus `plans/README.md`

## STOP conditions

- Plan 002 is not done: `runner.py` still calls `process.start()` directly inside `start()`. This plan relies on its contract.
- `close()` on the harness window doesn't trigger `closeEvent` in the offscreen test platform. Report it; don't switch to calling `closeEvent` directly without saying so.
- `lupdate` rewrites unrelated entries, or marks existing translations obsolete. Report the diff instead of hand-repairing large parts of the .ts files.

## Maintenance notes

- Phase 4's single-instance server and the Phase 5 settings dialog must not bypass `closeEvent`; for example, they must not call `QApplication.quit()` directly while a cut runs.
- If a job queue arrives later, `closeEvent` should ask once for the whole queue.
- Reviewer: check that `event.ignore()` happens on every path where a cut is running, including a second close request while waiting.
