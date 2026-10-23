# Plan 006: The range is locked while a cut runs, and the fields always show the Session

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ede318b..HEAD -- src/clipper/ui/main_window.py src/clipper/ui/timeline.py tests/ui/test_main_window.py tests/ui/test_timeline.py`
> Plans 002, 003 and 004 legitimately change `main_window.py` (`start_cut`
> ordering, `closeEvent`/`_close_when_idle`, `_commit_output`/`_problem_text`).
> The excerpts below must still match.

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW
- **Depends on**: plans/003-close-during-cut.md (same file; apply in sequence)
- **Category**: bug
- **Planned at**: commit `ede318b`, 2026-10-23

## Why this matters

There are three small inconsistencies between what the window shows and what is actually cut.

1. **The range can still change during a cut.** `_refresh_actions` disables the time fields and buttons while a cut runs, but not the timeline. The I/O, Home/End and Space shortcuts aren't gated either. A user can drag a handle or press I mid-cut: the Session and the Length label change while FFmpeg keeps cutting the old range. Space restarts the playback that `start_cut` deliberately paused.
2. **"Set to playhead" can leave stale text.** It clears the field's red `invalid` mark and its `modified` flag, then calls `session.set_start(position)`. When the value doesn't change, the Session sends no notification, so `_refresh` never rewrites the field. Example: type `abc`, Tab away (the field turns red), then press "Set to playhead (I)" while the playhead sits at the current start. The field still shows `abc`, but it's no longer red and Cut is enabled.
3. **The failure hint reads the wrong mode.** `_on_finished` suggests "try Accurate mode" based on `session.mode`, not on the mode of the job that actually failed.

## Current state

**`src/clipper/ui/main_window.py`:**
- Set-to-playhead (lines 458–468):
  ```python
  def _set_start_at_playhead(self) -> None:
      if self.session.source is not None:
          self._set_invalid(self.start_edit, False)
          self.start_edit.setModified(False)
          self.session.set_start(self.player.position)

  def _set_end_at_playhead(self) -> None:
      if self.session.source is not None:
          self._set_invalid(self.end_edit, False)
          self.end_edit.setModified(False)
          self.session.set_end(self.player.position)
  ```
- `_commit_time` (lines 398–411) already does the right thing: it ends with `self._refresh()  # show the normalised text even if the value didn't change`.
- Player helpers (lines 443–456):
  ```python
  def _toggle_play(self) -> None:
      if self.session.source is None:
          return
      ...
  def _seek_to(self, seconds: float) -> None:
      if self.session.source is not None:
          self.player.seek(min(max(seconds, 0.0), self.session.duration))
  ```
- `_refresh_actions` (lines 618–638) ends with this loop:
  ```python
  for widget in (
      self.start_edit,
      self.end_edit,
      *self.set_buttons,
      self.back_button,
      self.play_button,
      self.forward_button,
  ):
      widget.setEnabled(loaded and not running)
  ```
  `self.timeline` is created in `_build` (line 191) and is missing from this loop.
- Failure hint (lines 549–556):
  ```python
  else:
      self.progress.setValue(0)
      self.status.setText(self.tr("Cutting failed."))
      hint = ""
      if self.session.mode is CutMode.FAST_COPY:
          hint = ...
  ```
- The shortcut table is in `_install_shortcuts` (lines 293–310). Lambdas call `self.player.step_frame(±1)`, `self._seek_by(±1.0)` and `self._seek_to(...)`.

**Other files:**
- **`src/clipper/ui/timeline.py`:** `TimelineWidget.mousePressEvent` (line 88) returns early if `self._session.source is None`. A disabled QWidget receives no mouse events, so `setEnabled(False)` is enough to lock it.
- **`CutResult`** has no `mode`. The window must remember the mode of the job it started. `start_cut` holds `job` (a `CutJob` with `.mode`) right before `self.runner.start(job)`.
- **Test exemplars:** `tests/ui/test_main_window.py`:
  - `test_shortcuts_drive_the_player_and_range` (around line 414) drives keys with `QTest.keyClick(timeline, Qt.Key.Key_I)` after `h.player.move_to(12.0)`;
  - `test_failure_shows_the_stderr_tail` (around line 390);
  - helpers `commit`, `click`, `result`, and `FakePlayer` attributes `playing`, `seeks`, `steps`.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Lint | `uv run ruff check . && uv run ruff format --check .` | exit 0 |
| Types | `uv run pyright` | `0 errors` |
| UI tests | `uv run pytest tests/ui -q` | all pass |
| Full | `uv run pytest -q` | all pass |

## Scope

**In scope:**
- `src/clipper/ui/main_window.py`
- `tests/ui/test_main_window.py`

**Out of scope:**
- `timeline.py`: disabling it from the window is enough.
- Frame stepping and the ±1 s seek during a cut: these only move the preview, not the range. Leave them working; the preview is useful while waiting.
- `CutResult`: don't add a `mode` field (it's a core contract, TEST_PLAN §5.3).
- No new UI strings, so no translation work.

## Git workflow

- Current branch. **Do NOT commit or push.** The owner commits (GPG-signed).

## Steps

### Step 1: Set-to-playhead always refreshes

1. In both `_set_*_at_playhead` methods, replace the `if self.session.source is not None:` guard with `if self.session.source is None or self.runner.is_running(): return`.
2. Append `self._refresh()` after the `session.set_*` call, with the same comment style as `_commit_time`.

**Verify**: `uv run pytest tests/ui/test_main_window.py -q` → all pass.

### Step 2: Lock the range and playback during a cut

1. Add `self.timeline` to the `_refresh_actions` loop shown above.
2. Gate `_toggle_play` and the Home/End shortcuts:
   - In `_toggle_play`, change the guard to `if self.session.source is None or self.runner.is_running(): return`.
   - For Home/End, wrap the lambdas in a new method:
     ```python
     def _seek_to_bound(self, seconds: float) -> None:
         if not self.runner.is_running():
             self._seek_to(seconds)
     ```
     Use it as `lambda: self._seek_to_bound(self.session.start)` and `lambda: self._seek_to_bound(self.session.end)`.

**Verify**: `uv run pytest tests/ui -q` → all pass.

### Step 3: The failure hint uses the job's mode

1. In `__init__`, add `self._running_mode: CutMode | None = None`.
2. In `start_cut`, set `self._running_mode = job.mode` right before `self.runner.start(job)`.
3. In `_on_finished`, replace `self.session.mode is CutMode.FAST_COPY` with `self._running_mode is CutMode.FAST_COPY`.

**Verify**: `uv run pyright` → `0 errors`.

### Step 4: Tests

Write the tests below.

**Verify**: `uv run pytest -q` → all pass.

## Test plan

Add these to `tests/ui/test_main_window.py`:
1. **`test_set_to_playhead_replaces_invalid_text`** (`@pytest.mark.req("A4", "F6")`):
   - `h.load(100)`; `commit(h.child("startEdit"), "abc")` → the field is invalid.
   - `h.player.move_to(0.0)`; `click(h.child("setStartButton"))`.
   - `h.child("startEdit").text() == "00:00:00.000"`.
   - `h.child("startEdit").property("invalid") is False`.
2. **`test_range_is_locked_during_a_cut`** (`@pytest.mark.req("F17", "F18", "N2")`):
   - Load, then click `cutButton`.
   - `not h.child("timeline").isEnabled()`.
   - `h.player.move_to(12.0)`, then press I on the window: `QTest.keyClick(h.window, Qt.Key.Key_I)` → `h.session.start == 0.0`.
   - Space → `not h.player.playing`.
3. **`test_failure_hint_follows_the_job_mode`** (`@pytest.mark.req("F12")`):
   - Load, start a cut in the default Fast mode.
   - While it runs, set the mode combo to Accurate. Use `h.session.set_mode(CutMode.ACCURATE)`, because the combo is disabled.
   - `h.runner.finish(result(CutStatus.FAILED, tail="x", code=1))`.
   - The error text (`h.dialogs.errors[-1][1]`) still contains the Accurate-mode hint. Compare with the English string "try Accurate mode"; tests run untranslated.

## Done criteria

- [ ] ruff (check and format) exits 0; `uv run pyright` reports `0 errors`
- [ ] `uv run pytest -q` exits 0, with 3 new tests passing
- [ ] `grep -n "self.session.mode is CutMode.FAST_COPY" src/clipper/ui/main_window.py` returns nothing
- [ ] Only in-scope files changed, plus `plans/README.md`

## STOP conditions

- `test_shortcuts_drive_the_player_and_range` or `test_escape_cancels_a_running_cut` fails. Esc must keep working during a cut; only I/O/Home/End/Space are gated.
- Disabling the timeline makes `test_playhead_follows_the_player` fail. The playhead must still be painted while disabled; report it if not.

## Maintenance notes

- Any new control that edits the range (Phase 3 zoom, keyframe snapping) must be added to the `_refresh_actions` lock list.
- Phase 3's timeline `keyPressEvent`, if added, must respect `isEnabled()`.
