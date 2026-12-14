# Plan 035: Cut several clips from one Source through a Cut queue

> **Executor instructions**: This plan is delivered as **two pull requests**. Do Part A (PR 1, core) first; Part B (PR 2, UI) starts from an up-to-date `master` only after PR 1 is merged. Follow the steps of your part in order. Run every verification command and confirm the expected result before moving on. If anything in "STOP conditions" happens, stop and report; do not improvise. When done, update this plan's row in `plans/README.md`, unless a reviewer dispatched you and told you they maintain the index.
>
> **Drift check (run first)**:
> - Part A: `git diff --stat f62fb81..HEAD -- src/clipper/core/session.py src/clipper/core/ffmpeg/jobs.py tests/unit/test_session.py tests/unit/test_jobs.py tests/unit/test_architecture.py TEST_PLAN.md GLOSSARY.md docs/adr`
> - Part B: `git diff --stat f62fb81..HEAD -- src/clipper/ui src/clipper/platform/settings.py src/clipper/main.py tests/support/fakes.py tests/ui README.md`. Part A does not touch these files, so expect no output.
>
> If a file changed, compare the "Current state" excerpts with the live code. A mismatch is a STOP condition.

## Status

- **Priority**: P2
- **Effort**: L (Part A: M, Part B: L)
- **Risk**: MED (Part B changes the main window's cut flow and the timeline's mouse handling)
- **Depends on**: none. Plan 034 (the audio waveform) is merged; this plan is written against it.
- **Category**: direction
- **Planned at**: commit `f62fb81`, 2026-12-14
- **Issue**: #1

## Why this matters

Today the app makes one clip per Cut. To get five clips out of a two-hour stream, the user repeats Range → Output name → Cut → wait five times, typing a new name each time. With a Cut queue, the user marks the clips first: set a Range, press **Add to queue** (`Q`), move on. **Cut all** then writes them one after another, each to its own file, while the user can look away. The owner settled the design with the maintainer in a grilling session on 2026-12-14; the decisions are in the issue comment https://github.com/Sygnator/clipper-pro/issues/1#issuecomment-7692776736 and are inlined below as the spec. Don't re-open them. If one turns out to be impossible, that's a STOP.

## The spec (settled decisions)

**Scope.** One Source gives N **separate** files. Joining several ranges into one file (a "cut list") is out of scope. So is a "quick repeat" mode (the Output name advancing by itself after a single Cut). The design targets 2–15 clips; there is no hard limit.

**Model.**
- The existing editor (Range fields, Output field, Mode, Cut) stays exactly as it is and acts as a draft.
- **Add to queue** takes a *snapshot* of the current Range and appends a **Queued cut** to the **Cut queue**.
- The queue lives in the Session, in memory only.
- Opening another Source, **File → Close video** or quitting while some entries are not done asks first. The question gives the count of entries that are not done.
- Nothing survives a restart.

**Names and folder.**
- A Queued cut is named `clip_NN_<Source file name>`, e.g. `clip_03_stream.mkv`. NN is two digits, given once when the entry is added, and never renumbered or reused (`next_number` only grows).
- Rename edits the stem only: no folder, and the extension stays the Source's.
- The whole queue has **one folder**. By default it *follows the Output field's folder*, so a few clips land where a normal Cut would. **Change…** in the panel gives the queue its own folder, and from then on it stops following.
- **Save in a new folder [`<Source stem>_clips`]** checkbox: off by default, and its state is remembered in settings. The name is editable and resets for each Source. The subfolder is created when the run starts, by the runner's existing `mkdir`, and reused if it exists.

**Panel.**
- A **Clips** panel on the right of the video preview. It appears on the first Add and hides when the list becomes empty. **Clip → Show clip queue** (`Ctrl+L`) shows or hides it, also when empty (then with a hint).
- The list is sorted by start time (then by number). There is no drag and drop.
- Click an entry: select it and move the playhead to its start.
- Double-click or **Edit range**: load its Range into the editor. **Add to queue** then reads **Update clip NN** and a **Cancel edit** button appears. Esc or clicking another entry cancels the edit, and the editor gets back the Range it had before.
- Each row has a small `⋯` button with **Rename…** (F2, in place), **Edit range**, **Show in folder** (done entries only) and **Remove** (Del, no confirmation).
- Renaming or re-ranging an entry that is done or failed makes it pending again. A file already written stays on disk.

**Timeline.**
- Queued cuts are numbered, translucent bands in **one lane** under the track. Overlaps are allowed: alpha blending makes them darker. A tooltip lists every entry under the pointer.
- Done entries are dimmed. Clicking a band selects its entry.
- Bands can't be dragged in this version.
- **Clip → Show queued cuts on timeline** toggles the lane. It is remembered in settings and on by default.

**Running.**
- Cut mode is shared, read when **Cut all** starts. "Snap start to keyframes" is a timeline drag behaviour, not a cut setting, so it plays no part.
- There is one check before the run:
  - two entries with the same file name (case-insensitive), an entry whose file would be the Source, a folder that is a file, or an unusable subfolder name is a problem that blocks the run;
  - files that already exist go into **one** "Overwrite all / Cancel" dialog.
- Entries are cut one after another through the existing `CutRunner`. The bottom progress bar shows the whole run ("Clip 2 of 5 · 45%") and the running entry shows its own percent.
- A failed entry gets ✗, with FFmpeg's tail in its tooltip, and the run goes on. Cancel stops the current entry (its temp file is removed as today) and skips the rest.
- The status line sums up at the end. There is no modal dialog per failure.
- **Cut all (N)** counts only entries that are not done. The single **Cut** keeps working on the draft, independent of the queue.
- During a run, the editor, the list and the timeline are locked and playback is paused, **exactly as during a single Cut today**.
- **Source to Recycle Bin** (ADR 0011) applies once, after the run, only if every entry of that run was saved. The decision is taken when the run starts.
- Show in folder after the run reveals the first saved clip.

**Clip menu.**
- New actions: **Add to queue** (`Q`), **Rename queued clip** (`F2`), **Remove queued clip** (`Del`), **Show clip queue** (`Ctrl+L`, checkable), **Show queued cuts on timeline** (checkable, no key) and **Cut all** (`Ctrl+Shift+Enter`, plus `Ctrl+Shift+Return`).
- Esc also cancels a range edit when no cut is running.

## Current state

Files and roles:
- `src/clipper/core/session.py` (226 lines): `Session`, `MediaInfo`, `CutMode`, `Problem`, `default_output_path`, `temp_path_for`, `is_same_file`. Pure (no Qt), enforced by `tests/unit/test_architecture.py`.
- `src/clipper/core/ffmpeg/jobs.py` (83 lines): `CutOptions`, `CutJob`, `plan_cut(session, ffmpeg, options)`. Pure.
- `src/clipper/core/ffmpeg/runner.py`: `CutRunner(QObject)` runs one `CutJob`, signals `progress(float)` and `finished(CutResult)`, and makes the final file's parent folder (`job.final_output.parent.mkdir(parents=True, exist_ok=True)`). It clears its run *before* emitting `finished`, so starting the next job inside a `finished` slot is allowed. `FakeRunner.finish()` behaves the same.
- `src/clipper/ui/main_window.py` (~1020 lines): `MainWindow`, the `Runner` and `Dialogs` protocols, menus (`_build_menus`), the cut flow (`start_cut`, `_on_progress`, `_on_finished`), trash (`_move_to_trash`), `_refresh_actions`.
- `src/clipper/ui/timeline.py` (487 lines): `TimelineWidget`, with thumbnails and the waveform strip (plan 034).
- `src/clipper/ui/theme.py`: `timeline_colors(palette)`.
- `src/clipper/ui/dialogs.py`: `QtDialogs`, the production modal dialogs.
- `src/clipper/platform/settings.py`: `AppSettings`.
- `src/clipper/main.py`: builds `MainWindow` (lines 228–246) and connects its signals.

`session.py` today (the parts you will change):
```python
def default_output_path(source: Path) -> Path:
    return source.with_name(f"clip_{source.name}")
...
class Session:
    def __init__(self) -> None:
        self._source: Path | None = None
        self._media: MediaInfo | None = None
        self._start = 0.0
        self._end = 0.0
        self._output: Path | None = None
        self._mode = CutMode.FAST_COPY
        self._listeners: list[Listener] = []
...
    @property
    def effective_start(self) -> float | None:
        keyframes = self._media.keyframes if self._media else None
        if self._mode is not CutMode.FAST_COPY or not keyframes:
            return None
        return max((k for k in keyframes if k <= self._start + 1e-6), default=0.0)

    @property
    def keyframe_lead(self) -> float:
        effective = self.effective_start
        if effective is None or self._start - effective < MIN_LEAD_SECONDS:
            return 0.0
        return self._start - effective
...
    def load(self, source: Path, media: MediaInfo) -> None:
        ...
        self._update(source=source, media=media, start=0.0, end=float(media.duration),
                     output=default_output_path(source))

    def clear(self) -> None:
        self._update(source=None, media=None, start=0.0, end=0.0, output=None)
...
    def _update(self, **fields: object) -> None:
        """Assign the given private fields, then notify once if anything changed."""
        before = self._snapshot()
        for name, value in fields.items():
            setattr(self, f"_{name}", value)
        if self._snapshot() != before:
            for listener in list(self._listeners):
                listener()

    def _snapshot(self) -> tuple[object, ...]:
        return (self._source, self._media, self._start, self._end, self._output, self._mode)
```

`jobs.py` `plan_cut` (lines 52–83) builds argv from `session.start`, `session.end`, `session.output`, `session.mode` and `session.keyframe_lead`:
```python
    temp = temp_path_for(final)
    duration = session.end - session.start
    clip_duration = duration
    if session.mode is CutMode.FAST_COPY:
        codec = ["-c", "copy", "-avoid_negative_ts", "make_zero"]
        clip_duration = duration + session.keyframe_lead
    else:
        codec = _accurate_codec_args(final.suffix.lower(), options or CutOptions())
    argv = (
        str(ffmpeg), "-hide_banner", "-nostdin", "-y",
        "-ss", ffmpeg_seconds(session.start), "-i", str(source),
        "-t", ffmpeg_seconds(duration),
        *codec,
        "-progress", "pipe:1", "-nostats",
        str(temp),
    )  # fmt: skip
    return CutJob(argv, source, final, temp, clip_duration, session.mode)
```

`main_window.py` cut flow (abridged, read the live code):
- `start_cut()` commits the range editor and the Output field, calls `plan_cut`, asks `dialogs.confirm_overwrite(path)` if the file exists, then `player.pause()`, sets `_running_mode`, `_running_source` and `_trash_after = self.trash_check.isChecked()`, calls `runner.start(job)` and `_refresh_actions()`.
- `_on_finished(result)`:
  - first `if self._close_when_idle: self.close(); return`;
  - on SUCCEEDED: progress full, status `Saved {path}`, `_set_saved_output`, `QApplication.alert(self)`, and if `_trash_after` and the output is a file that isn't the source, `_release_source()` then `_move_to_trash(source, output, ticket, TRASH_ATTEMPTS)`;
  - on CANCELLED: status `Cancelled. No file was written.`;
  - on FAILED: an error dialog with a Fast-mode hint.
- `_move_to_trash(self, source, output, ticket, attempts)` builds `saved = self.tr("Saved {path}").format(path=output)` and retries with `QTimer.singleShot(TRASH_RETRY_MS, …)`.
- `_refresh_actions()` computes `running = self.runner.is_running()` and disables the Range fields, Set buttons, play/back/forward buttons and the timeline while running. **Playback and the timeline are locked during a cut; keep it that way for Cut all.**
- `_cancel()` (Esc, the Cancel button) cancels the runner if it is running.
- `open_file`, `close_file` and `closeEvent` are the three places a Source can be left. `_on_open_event` handles `Loaded`.
- `_build_menus()`: "Every shortcut lives on a menu action, so the menus, the hints and the shortcuts window agree." Actions are created with the local helper `action(text, object_name, slot, *shortcuts)`; menus with `menu(title, *actions)`, where `None` is a separator. The Clip menu today is `set_start_action, set_end_action, None, cut_action, cancel_action`.
- Layout (`_build`): one `QVBoxLayout`. `root.addWidget(self.preview, 1)` holds the drop hint and the player widget in a `QStackedWidget`.

`timeline.py` facts you need (plan 034 merged):
- `BASE_HEIGHT = 76` and `WAVEFORM_HEIGHT = 28`. `_base_height()` returns `BASE_HEIGHT + (WAVEFORM_HEIGHT if self._waveform_source is not None else 0)`, used by `sizeHint` and `minimumSizeHint`.
- `paintEvent`:
  - `track = QRectF(MARGIN, TRACK_TOP, self._usable_width(), height - 2 * TRACK_TOP)`;
  - the waveform strip is the bottom `WAVEFORM_HEIGHT` of `track`;
  - handles are `grip = QRectF(x - 3, 4, 6, height - 8)`;
  - the playhead line runs from `2` to `height - 2`.
- `mousePressEvent`: a left press either grabs a handle (`_handle_at`) or seeks the player and drags the playhead.
- `_on_session_changed()` resets the view when the Source changes, then `self.update()`.

Settings pattern (copy for the two new booleans): `thumbnails` reads `"true"`/`"false"` and is off by default. `update_check` is on by default: `return not (isinstance(value, str) and value.lower() == "false")`.

Conventions:
- `from __future__ import annotations`, full type hints, pyright strict-clean, line length 100 (ruff).
- Docstrings say *why*, in plain English.
- Widgets that tests find get an objectName through `named(widget, "name")`.
- UI strings go through `self.tr(...)` with `.format(...)` placeholders. **Avoid plural-dependent wording**: write "Saved clips: {saved} of {total}", not "Saved {n} clips". Existing code does the same, because the `.ts` files carry no plural forms.
- Every test carries `@pytest.mark.req("<ID>")` and, for new tests, `@pytest.mark.phase(6)`. New modules are imported in tests through `require("clipper.…", phase=6)` from `tests.support.phase`.
  - In a **new** test file (`test_queue.py`, `test_queue_run.py`, `tests/ui/test_queue.py`), do that at module level.
  - In an **existing** test file (`test_session.py`, `test_jobs.py`, `test_timeline.py`, `test_runner.py`), call `require(..., phase=6)` **inside** the new test or helper. A module-level call would skip the whole older module below phase 6; plan 034's review caught exactly this.
- Exemplars: `tests/unit/test_jobs.py` (the `make_session` helper), `tests/unit/test_session.py`, `tests/ui/test_main_window.py` (`click`, `commit`, `result`, `finish_cut`, the F31 trash tests at the end), `tests/ui/test_timeline.py`, `tests/ui/conftest.py` (the `harness` fixture).

Vocabulary from `GLOSSARY.md` you must use in code and docs:
- **Source**, **Session**, **Range** (avoid "selection", "segment", "clip range");
- **Output** ("the clip file a Cut job produces");
- **Cut job**, **Cut mode**, **Problem**, **Playhead**.

This plan adds **Cut queue** and **Queued cut**. "Clip" is a UI word only.

ADR constraints:
- ADR 0004: QProcess only, no threads.
- ADR 0005: temp file + `os.replace`, never damage an existing file. `CutRunner` already does this for every job.
- ADR 0006: no cross-clamping. An empty Range is a Problem, not silently fixed.
- ADR 0011: Recycle Bin only (never `unlink`), only after success, decided when the cut starts, retried.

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
- In Git Bash use forward slashes: `.venv/Scripts/python.exe -m pytest -q`. `uv` is not installed.
- The `.qm` files are gitignored, so run `translations.py build` before the UI tests.
- If the format check fails, run `ruff format <files you touched>`.
- Expected on success: ruff `All checks passed!`, format clean, pyright `0 errors`, pytest all passed with the count above the baseline (record the baseline before Step 1), and the self-test ends with `self-test OK`.

## Scope

**Part A (PR 1) — in scope:**
- `src/clipper/core/queue.py` (create)
- `src/clipper/core/queue_run.py` (create)
- `src/clipper/core/session.py`
- `src/clipper/core/ffmpeg/jobs.py`
- `tests/unit/test_queue.py` (create), `tests/unit/test_queue_run.py` (create), `tests/unit/test_session.py`, `tests/unit/test_jobs.py`, `tests/unit/test_architecture.py` (the `PURE` set only)
- `tests/integration/test_runner.py` (one new test)
- `TEST_PLAN.md` (row F33), `GLOSSARY.md`, `docs/adr/0012-cut-queue.md` (create)
- `plans/README.md` (status row)

**Part B (PR 2) — in scope:**
- `src/clipper/ui/queue_panel.py` (create)
- `src/clipper/ui/main_window.py`, `src/clipper/ui/timeline.py`, `src/clipper/ui/theme.py`, `src/clipper/ui/dialogs.py`
- `src/clipper/platform/settings.py`, `src/clipper/main.py`
- `src/clipper/i18n/clipper_pl.ts`, `src/clipper/i18n/clipper_en.ts`
- `tests/support/fakes.py`, `tests/ui/conftest.py` (only if a new harness option is needed), `tests/ui/test_queue.py` (create), `tests/ui/test_timeline.py`, `tests/ui/test_theme.py` (only if it lists the colour keys), `tests/unit/test_settings_store.py`
- `README.md` (features list, the shortcuts table)
- `plans/README.md` (status row)

**Out of scope (do NOT touch):**
- `src/clipper/core/ffmpeg/runner.py`: it already does everything a queued job needs. Changing it risks the single-cut path.
- `src/clipper/core/ffmpeg/process.py`, `waveform.py`, `thumbnails.py`.
- `site/` (the website): its feature list is updated separately by the owner.
- Any change to the single **Cut**'s behaviour, its dialogs or its texts, except the one `_move_to_trash` signature refactor in Step B6, which must leave its texts identical.
- Persisting the queue, dragging bands, per-entry Cut mode, a cut list (joined output), quick repeat. All are explicitly deferred.

## Git workflow

- Part A branch: `feature/1-cut-queue-core`. Part B branch: `feature/1-cut-queue-ui`. Each starts from an up-to-date `master`.
- Do not commit or push. The owner commits (GPG-signed) from commands the reviewer hands over. Commit style: a short imperative subject, e.g. `Close the video, and optionally move the source to the Recycle Bin (#17)`.
- PR 1 body says `Part of #1`. PR 2 body says `Closes #1` and has a `## Manual check (owner, before merge)` section (see the Test plan).

---

# Part A — core (PR 1)

### Step A1: `clipper/core/queue.py`: the Cut queue model

Create a pure module (no Qt, no imports from `clipper.core.session`, to avoid an import cycle):

```python
"""The Cut queue: several planned cuts of one Source, each to its own file (ADR 0012).

Pure and immutable: every change returns a new CutQueue, which the Session stores
and compares to decide whether to notify.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

_FORBIDDEN = set('<>:"/\\|?*')
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {
    f"LPT{i}" for i in range(1, 10)
}


class QueuedCutState(Enum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class QueuedCut:
    number: int  # given once on Add, never reused for this Source
    start: float
    end: float
    name: str  # the file name with its extension, no folder
    state: QueuedCutState = QueuedCutState.PENDING
    saved: Path | None = None  # the file written; set only when DONE
    error: str = ""  # FFmpeg's last lines; set only when FAILED
```

Functions and `CutQueue` (frozen dataclass with `cuts: tuple[QueuedCut, ...] = ()`, `folder: Path | None = None` (None = follow the Output field's folder) and `next_number: int = 1`):
- `queued_cut_name(number: int, source: Path) -> str` returns `f"clip_{number:02d}_{source.name}"`.
- `default_subfolder(source: Path) -> str` returns `f"{source.stem}_clips"`.
- `is_usable_file_name(text: str) -> bool` is True when all of these hold:
  - `text` is non-empty and equals `text.strip()`;
  - it doesn't end with `.`;
  - it has no character from `_FORBIDDEN` and no character below `" "`;
  - `text.split(".")[0].upper()` is not in `_RESERVED`.

  It is used for stems and folder names (Windows rules, also applied on Linux so a queue behaves the same everywhere).
- `CutQueue.ordered() -> tuple[QueuedCut, ...]` sorts by `(start, number)`.
- `CutQueue.pending() -> tuple[QueuedCut, ...]` is `ordered()` without DONE. FAILED counts as pending.
- `CutQueue.get(number) -> QueuedCut` raises `KeyError` if absent.
- `CutQueue.added(start, end, source) -> CutQueue` appends `QueuedCut(next_number, start, end, queued_cut_name(next_number, source))` and increments `next_number`.
- `CutQueue.removed(number) -> CutQueue` keeps `next_number`. Raises `KeyError` if absent.
- `CutQueue.renamed(number, stem, suffix) -> CutQueue`:
  - raises `ValueError` unless `is_usable_file_name(stem)`;
  - sets `name = stem + suffix`;
  - resets the entry to pending: `state=PENDING`, `saved=None`, `error=""`.
- `CutQueue.reranged(number, start, end) -> CutQueue` sets start and end and resets the entry to pending the same way.
- `CutQueue.marked(number, state, saved=None, error="") -> CutQueue`.
- `CutQueue.with_folder(folder: Path | None) -> CutQueue`.

Use `dataclasses.replace` for each change. Keep `cuts` in insertion order; only `ordered()` sorts.

**Verify**: `.venv/Scripts/python.exe -c "import clipper.core.queue as q; print(q.queued_cut_name(3, __import__('pathlib').Path('a/stream.mkv')))"` prints `clip_03_stream.mkv`.

### Step A2: the Session holds the queue

In `src/clipper/core/session.py`:
- Import `CutQueue` and `QueuedCutState` from `clipper.core.queue`.
- Add `self._queue = CutQueue()` in `__init__`, and add `self._queue` to `_snapshot()`.
- Add the properties:
  - `queue -> CutQueue`;
  - `queue_folder -> Path | None`: `self._queue.folder` if set, else `self._output.parent` if `self._output` is set, else `self._source.parent` if a source is loaded, else `None`. Docstring: "Where queued cuts go: the queue's own folder, or the Output field's folder (ADR 0012)".
- Keyframe lead for any start, without changing behaviour:
  - turn the body of `effective_start` into `def effective_start_at(self, start: float) -> float | None`, and make `effective_start` return `self.effective_start_at(self._start)`;
  - likewise `def keyframe_lead_at(self, start: float) -> float`, with `keyframe_lead` returning `self.keyframe_lead_at(self._start)`.
- `load()` and `clear()` also pass `queue=CutQueue()`.
- New methods. Each goes through `self._update(queue=...)` so listeners are notified once.
  - `add_queued_cut() -> int`: raise `ValueError("no source")` if no source, and `ValueError("empty range")` if `self._end - self._start < MIN_CLIP_SECONDS - _EPSILON`. Otherwise add `(self._start, self._end)` and return the new number.
  - `remove_queued_cut(number: int) -> None`.
  - `rename_queued_cut(number: int, stem: str) -> None`: the suffix is `self._source.suffix`. Raises `ValueError` for an unusable stem, or when no source is loaded.
  - `set_queued_cut_range(number: int, start: float, end: float) -> None`: clamp both with `self._clamp`. Raise `ValueError("empty range")` if the clamped span is below `MIN_CLIP_SECONDS - _EPSILON`.
  - `mark_queued_cut(number: int, state: QueuedCutState, saved: Path | None = None, error: str = "") -> None`.
  - `set_queue_folder(folder: Path | None) -> None`.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_session.py tests/unit/test_jobs.py` → all pass. Nothing existing may change.

### Step A3: plan the queue's Cut jobs

In `src/clipper/core/ffmpeg/jobs.py`:

1. Extract the argv building from `plan_cut` into a private helper. `plan_cut`'s output must stay byte-for-byte identical; the existing `test_jobs.py` guards it.
   ```python
   def _job(session: Session, start: float, end: float, final: Path, ffmpeg: Path,
            options: CutOptions | None) -> CutJob:
   ```
   - It uses `start` and `end` instead of `session.start` and `session.end`, and `session.keyframe_lead_at(start)` instead of `session.keyframe_lead`.
   - `assert session.source is not None` inside.
   - `plan_cut` keeps its problem checks and returns `_job(session, session.start, session.end, final, ffmpeg, options)`.
2. Add:
   ```python
   class QueueProblem(Enum):
       """Why Cut all can't start. ``QueueIssue.number`` names the entry, or None for the queue."""
       NOTHING_TO_CUT = "nothing_to_cut"
       BAD_SUBFOLDER_NAME = "bad_subfolder_name"
       FOLDER_IS_FILE = "folder_is_file"
       DUPLICATE_NAME = "duplicate_name"
       OUTPUT_IS_SOURCE = "output_is_source"

   @dataclass(frozen=True)
   class QueueIssue:
       problem: QueueProblem
       number: int | None = None

   @dataclass(frozen=True)
   class QueuePlan:
       folder: Path
       jobs: tuple[tuple[int, CutJob], ...]  # (queued cut number, job), in start order

   def plan_queue(session: Session, ffmpeg: Path, subfolder: str | None = None,
                  options: CutOptions | None = None) -> QueuePlan | list[QueueIssue]:
   ```
   Rules, in this order:
   - No source, or `session.queue.pending()` is empty: return `[QueueIssue(NOTHING_TO_CUT)]`.
   - `subfolder` is not None and not `is_usable_file_name(subfolder)`: return `[QueueIssue(BAD_SUBFOLDER_NAME)]`.
   - `folder = session.queue_folder / subfolder` if a subfolder is given, else `session.queue_folder`. If `folder.exists() and not folder.is_dir()`: return `[QueueIssue(FOLDER_IS_FILE)]`.
   - Duplicates: over **all** entries, done ones included, group by `os.path.normcase(cut.name).lower()`. Every pending entry in a group larger than 1 gets `QueueIssue(DUPLICATE_NAME, number)`.
   - Every pending entry with `is_same_file(folder / name, source) or is_same_file(temp_path_for(folder / name), source)` gets `QueueIssue(OUTPUT_IS_SOURCE, number)`.
   - If any issue was found, return the list (entry issues ordered by `ordered()`).
   - Otherwise return `QueuePlan(folder, tuple((c.number, _job(session, c.start, c.end, folder / c.name, ffmpeg, options)) for c in session.queue.pending()))`.

   `plan_queue` never touches the disk except through `exists`/`is_dir`/`samefile` reads, which `plan_cut` already does via `problems()`.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_jobs.py` → all pass. Add the new tests from the Test plan in this step.

### Step A4: `clipper/core/queue_run.py`: the run driver

A pure class that the window drives. It never starts processes; the caller starts each job it returns.

```python
"""One Cut all run: hands out a QueuePlan's jobs one at a time and keeps the score (ADR 0012).

Pure: MainWindow starts each job on the runner it already has and reports each result
here, so the single Cut and Cut all share one CutRunner.
"""

@dataclass(frozen=True)
class QueueSummary:
    total: int
    saved: tuple[Path, ...]
    failed: tuple[int, ...]  # queued cut numbers
    cancelled: bool

    @property
    def all_saved(self) -> bool:
        return not self.cancelled and not self.failed and len(self.saved) == self.total


class QueueRun:
    def __init__(self, jobs: Sequence[tuple[int, CutJob]]) -> None: ...  # ValueError if empty
    @property
    def current(self) -> tuple[int, CutJob]: ...
    @property
    def index(self) -> int: ...  # 0-based position of current
    @property
    def total(self) -> int: ...
    def overall(self, fraction: float) -> float: ...  # (index + fraction) / total, clamped 0..1
    def record(self, saved: Path | None, *, cancelled: bool = False) -> tuple[int, CutJob] | None:
        """Report the current job's end; return the next job, or None when the run is over.

        ``saved`` is the written file (success) or None (failure). After a cancel,
        or after the last job, the run is over and later calls raise RuntimeError.
        """
    def summary(self) -> QueueSummary: ...
```

Add `"clipper/core/queue.py"` and `"clipper/core/queue_run.py"` to `PURE` in `tests/unit/test_architecture.py`.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_queue.py tests/unit/test_queue_run.py tests/unit/test_architecture.py` → all pass.

### Step A5: one real two-job run

In `tests/integration/test_runner.py`, add a test (`@pytest.mark.req("F33")`, `@pytest.mark.phase(6)`, using the module's existing FFmpeg fixtures and helpers; read the file first and follow its pattern):
- load the fixture video into a `Session`;
- queue two overlapping Ranges, e.g. 0–1 s and 0.5–1.5 s;
- `plan_queue` with `subfolder="out_clips"`;
- run the jobs one after another through one `CutRunner` with `QueueRun`.

Assert: both files exist in `<folder>/out_clips/` with the names `clip_01_<name>` and `clip_02_<name>`, `summary().all_saved` is True, and no `.clipper-part` file is left.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/integration/test_runner.py` → all pass.

### Step A6: requirement, glossary, ADR

- `TEST_PLAN.md`: after the F32 row, add:
  `| F33 | Cut queue: Add to queue snapshots the Range as a Queued cut named clip_NN_<source name>; Cut all cuts the pending ones one after another into one folder (optionally a new subfolder), checks names and existing files once before it starts, goes on after a failure, and Cancel skips the rest; the source goes to the Recycle Bin only after a run in which every clip was saved; entries not yet cut are confirmed before they are discarded | issue #1, ADR 0012 | 6 | auto |`
- `GLOSSARY.md`, under `### Cutting`, after **Output**:
  ```
  **Cut queue**:
  The Queued cuts planned for one Source, kept in the Session. Cut all cuts the ones not yet done, one after another, each into its own file in one folder. It is lost when another Source is opened.
  _Avoid_: batch, playlist, cut list (a cut list would join ranges into one file)

  **Queued cut**:
  One entry of the Cut queue: a snapshot of a Range, a file name (`clip_NN_<source name>`, NN given when it is added and never changed) and a state: pending, done or failed.
  _Avoid_: clip, item, segment
  ```
- `docs/adr/0012-cut-queue.md`, in the style of `docs/adr/0011-source-to-trash.md` (a title line, a few plain paragraphs, then `## Considered options`). Content:
  - **Title**: `# Several clips from one Source go through a Cut queue of snapshots`.
  - **Body**:
    - Issue #1: cutting several clips meant repeating the whole cycle.
    - The editor stays a draft and **Add to queue** snapshots its Range, so the single Cut is unchanged.
    - The queue lives in the Session, in memory, and is confirmed before it's discarded.
    - Entries are cut one at a time through the same CutRunner, each with its own temp file (ADR 0005).
    - A failure doesn't stop the run; Cancel skips the rest.
    - The source goes to the Recycle Bin only when every entry of the run was saved (ADR 0011).
    - One folder per queue, following the Output field's folder until the user picks one.
    - Overlapping entries are allowed and drawn in one lane.
  - **Considered options**, one line each with why not:
    - *the editor edits the selected entry live*: changes the single Cut for everyone;
    - *stop the run at the first failure*: one bad entry would cost the rest;
    - *keep the queue across restarts*: needs a file format and stale-path handling for a list that is quick to rebuild;
    - *a folder per entry*: clips would scatter as the Output field changes;
    - *several lanes for overlaps*: the timeline grows with every overlap;
    - *join the ranges into one file (cut list)*: a different feature with its own Fast-mode keyframe problems; may come later as its own issue.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/test_traceability.py` → all pass. Then run the full gate (all five commands) → green.

---

# Part B — UI (PR 2)

Start only when PR 1 is merged into `master`. First re-read `src/clipper/ui/timeline.py` and `src/clipper/ui/main_window.py` in full; the excerpts above describe `f62fb81`.

### Step B1: settings and dialogs seams

- `src/clipper/platform/settings.py`, after `trash_source`:
  - `queue_subfolder: bool`: off by default, key `"queue_subfolder"`, copied from `thumbnails`. Docstring: `"""Tick "Save in a new folder" under the clip queue. Off by default."""`
  - `queue_on_timeline: bool`: on by default, key `"queue_on_timeline"`, reader copied from `update_check`. Docstring: `"""Show the queued cuts as bands under the timeline. On by default."""`
- `src/clipper/ui/main_window.py`, the `Dialogs` protocol gains:
  ```python
  def confirm_overwrite_all(self, paths: Sequence[Path]) -> bool: ...
  def confirm_discard_queue(self, count: int) -> bool: ...
  def choose_folder(self, suggested: Path) -> Path | None: ...
  ```
- `src/clipper/ui/dialogs.py`, `QtDialogs` implements them:
  - `confirm_overwrite_all`: a Question box titled `self.tr("Files exist")`. Text: `self.tr("These files already exist:")`, then up to 10 names one per line, then `self.tr("…and {count} more").format(count=...)` if there are more, then `self.tr("Do you want to replace them?")`. Buttons: **Overwrite all** (`QMessageBox.ButtonRole.AcceptRole`, text `self.tr("Overwrite all")`) and Cancel (default). Returns True only for Overwrite all.
  - `confirm_discard_queue`: a Question box titled `self.tr("Discard the clip queue?")`. Text: `self.tr("Queued clips not cut yet: {count}. They will be discarded.")`. Yes/No, default No.
  - `choose_folder`: `QFileDialog.getExistingDirectory(self.parent_widget, self.tr("Folder for the clips"), str(suggested))`. Returns `Path` or `None`.
- `tests/support/fakes.py`, `FakeDialogs` gains:
  - `overwrite_all_prompts: list[list[Path]]` and `overwrite_all_answer = True`;
  - `discard_prompts: list[int]` and `discard_answer = True`;
  - `next_folder: Path | None = None` and `folder_suggestions: list[Path]`.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_settings_store.py tests/ui/test_main_window.py` → all pass. Add the settings tests now.

### Step B2: `clipper/ui/queue_panel.py`: the Clips panel

A `QWidget` subclass `QueuePanel(session: Session, parent=None)`, objectName `queuePanel`. It reads the Session and never changes it: every user action is a signal the window handles. Build, top to bottom:
- A title `QLabel` (`queueTitle`): `self.tr("Clips ({count})")`.
- An empty hint `QLabel` (`queueEmptyHint`, word-wrapped): `self.tr("Set a range and press Add to queue ({key}).")`. The window passes the key text in through `set_add_key(text)`. Visible only when the queue is empty.
- A `QListWidget` (`queueList`), one row per entry in `session.queue.ordered()`:
  - each `QListWidgetItem` stores the number in `Qt.ItemDataRole.UserRole`;
  - the row is drawn by an item widget (`setItemWidget`). Line 1: the number `f"{n:02d}"`, a state mark (`✓` done, `✗` failed, `{percent}%` while running, nothing when pending) and the file name. Line 2: `format_time(start)–format_time(end)`, from `clipper.core.timecode`;
  - at the right is a `QToolButton` (`queueMenuButton`, text `⋯`, `autoRaise`, tooltip `self.tr("More")`) with `InstantPopup` and a `QMenu`: **Rename…**, **Edit range**, **Show in folder** (enabled only when DONE and `saved` is set) and **Remove**. Each menu entry emits the matching signal for this row;
  - a FAILED row's tooltip is `self.tr("Cutting failed:")` followed by the last 5 lines of `error`. A DONE row's tooltip is the saved path.
- A folder row: `QLabel(self.tr("Folder:"))`, an eliding path label (`queueFolderLabel`, full path in its tooltip) showing `session.queue_folder`, and `QPushButton(self.tr("Change…"))` (`queueFolderButton`).
- `QCheckBox(self.tr("Save in a new folder"))` (`queueSubfolderCheck`) plus a `QLineEdit` (`queueSubfolderEdit`), enabled only while the box is ticked. Its text resets to `default_subfolder(source)` whenever the Source changes. While the text fails `is_usable_file_name(text.strip())`, set the dynamic property `invalid` to true. The window stylesheet already styles `QLineEdit[invalid="true"]`; call `style().unpolish/polish` as `range_editor.py` does.
- `QPushButton` (`cutAllButton`): `self.tr("Cut all ({count})")`, where count is `len(queue.pending())`.

Signals:
- `selected(int)` on a single click;
- `edit_requested(int)` on a double-click on a row, or from the menu;
- `rename_requested(int, str)` when an inline rename is confirmed with Enter, carrying the stripped stem;
- `remove_requested(int)`;
- `show_requested(object)` with the saved `Path`;
- `folder_requested()`;
- `subfolder_toggled(bool)`;
- `cut_all_requested()`.

Public methods:
- `selected_number() -> int | None` and `select(number: int | None)`, which also scrolls to the row;
- `start_rename(number)`: swaps that row's name label for a `QLineEdit` (`queueRenameEdit`) holding the stem, all selected and focused. Enter confirms; Esc or losing focus cancels;
- `set_running(running: bool)`: disables the list, the menu buttons, Change… and the subfolder controls;
- `set_progress(number: int | None, fraction: float)`;
- `set_editing(number: int | None)`: that row shows a bold name;
- `set_cut_all_enabled(enabled: bool, tooltip: str)`;
- `mark_problems(numbers: set[int])`: those rows get the error colour until the next rebuild;
- `subfolder() -> str | None`: the stripped text when the box is ticked, else None;
- `set_subfolder_checked(checked: bool)`.

Rebuild the rows only when `session.queue` or `session.source` changed since the last rebuild (compare with stored values in the Session listener). Range drags notify the Session many times a second and must not kill an open rename editor.

**Verify**: `.venv/Scripts/python.exe -c "import clipper.ui.queue_panel"` exits 0, and pyright reports 0 errors.

### Step B3: place the panel and the new actions in `MainWindow`

- **Layout**: replace `root.addWidget(self.preview, 1)` with a horizontal `QSplitter` (objectName `previewSplitter`, `setChildrenCollapsible(False)`) holding `self.preview` and `self.queue_panel = QueuePanel(self.session)`, added with stretch 1. Give the panel a minimum width of 220 and a starting width of about 280 (`setSizes`).
- **Constructor**: new keywords `queue_subfolder: bool = False` and `queue_on_timeline: bool = True`, placed after `trash_source`. New signals `queue_subfolder_changed = Signal(bool)` and `queue_on_timeline_changed = Signal(bool)`.
- **Menus**: in `_build_menus`, create these actions with the existing `action(...)` helper:
  - `add_to_queue_action`: `self.tr("&Add to queue")`, objectName `addToQueueAction`, shortcut `"Q"`;
  - `rename_queued_action`: `self.tr("&Rename queued clip")`, `renameQueuedAction`, `"F2"`;
  - `remove_queued_action`: `self.tr("Re&move queued clip")`, `removeQueuedAction`, `QKeySequence.StandardKey.Delete`. Check that its PortableText is `Del`; if not, use `"Del"`;
  - `toggle_queue_action`: `self.tr("Show clip &queue")`, `toggleQueueAction`, `"Ctrl+L"`, checkable;
  - `queue_on_timeline_action`: `self.tr("Show queued cuts on the &timeline")`, `queueOnTimelineAction`, no shortcut, checkable, checked from `queue_on_timeline`;
  - `cut_all_action`: `self.tr("Cut a&ll")`, `cutAllAction`, `"Ctrl+Shift+Enter"`, `"Ctrl+Shift+Return"`.

  The Clip menu becomes: `set_start, set_end, None, add_to_queue, rename_queued, remove_queued, toggle_queue, queue_on_timeline, None, cut, cut_all, cancel`. Pick mnemonics that don't collide within the menu.
- **Buttons**, in the run row, left of `cutButton`: `QPushButton` `addToQueueButton`, text `self.tr("Add to queue")`, tooltip `self._hint(self.tr("Add the range to the clip queue"), self.add_to_queue_action)`; and a `QPushButton` `cancelEditButton`, text `self.tr("Cancel edit")`, hidden unless editing.
- **Wiring**:
  - `queue_panel.set_add_key(keys(self.add_to_queue_action))`;
  - the panel's `subfolder_toggled` re-emits `queue_subfolder_changed`;
  - `queue_on_timeline_action.toggled` calls `self.timeline.set_show_queue` and re-emits `queue_on_timeline_changed`.
- `src/clipper/main.py`: pass `queue_subfolder=settings.queue_subfolder` and `queue_on_timeline=settings.queue_on_timeline`, and connect both signals to small functions that assign the setting (QSettings writes it on its own).

**Panel visibility**: keep `self._panel_choice: bool | None = None` (None = automatic) and compute `visible = self._panel_choice if self._panel_choice is not None else bool(self.session.queue.cuts)` in `_refresh`.
- `toggle_queue_action` sets `_panel_choice = not currently_visible`.
- A successful Add sets `_panel_choice = None` if it was `False`.
- When the queue goes from non-empty to empty (Remove, a new Source, Close), set `_panel_choice = None`.
- Keep the action's checked state equal to the panel's visibility, using `QSignalBlocker` when you set it.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/ui/test_main_window.py` → all pass. The README shortcut test will fail until Step B8 updates the table; that is the only failure allowed here.

### Step B4: Add, select, rename, remove, folder

In `MainWindow`:
- `add_to_queue()`:
  - return if a cut is running or no source is loaded;
  - if `self._editing is not None`, do the update instead (Step B5);
  - if `not self.range_editor.commit()`, set the status to `self.tr("Fix the highlighted time before adding it.")` and return;
  - call `self._commit_output()`;
  - if `Problem.EMPTY_RANGE in self.session.problems()`, show `_problem_text` and return;
  - `number = self.session.add_queued_cut()`, then select it in the panel;
  - status: `self.tr("Added clip {number} to the queue.").format(number=f"{number:02d}")`.

  The Add button and action are enabled when loaded, not running, the range editor is valid and EMPTY_RANGE is not a problem. FFmpeg is **not** required to queue.
- `selected(number)`: if editing a different entry, end the edit without saving (Step B5). Then select it, call `self.timeline.set_selected_queued_cut(number)` and seek to its start with `_seek_to`.
- `rename_requested(number, stem)`: `session.rename_queued_cut`. On `ValueError`, set the status to `self.tr("That name can't be used for a file.")` and reopen `start_rename(number)`.
- `rename_queued_action`: `queue_panel.start_rename(selected)` when an entry is selected and nothing is running.
- `remove_requested(number)` and `remove_queued_action`: if editing that entry, end the edit without saving; then `session.remove_queued_cut(number)`.
- `show_requested(path)` re-emits `show_in_folder_requested(path)`.
- `folder_requested`: `self.dialogs.choose_folder(self.session.queue_folder)`; a non-None answer goes to `session.set_queue_folder(path)`.
- Enable the rename and remove actions only when an entry is selected and nothing is running.

**Verify**: the Step B4 tests from the Test plan pass: `.venv/Scripts/python.exe -m pytest -q tests/ui/test_queue.py`.

### Step B5: Edit range

State: `self._editing: int | None = None` and `self._draft: tuple[float, float] | None = None`.
- `edit_queued_cut(number)`:
  - return if running;
  - if editing another entry, end that edit without saving;
  - save the draft `(session.start, session.end)` and call `session.set_range(cut.start, cut.end)`;
  - seek to `cut.start`, set `_editing = number` and `queue_panel.set_editing(number)`;
  - the Add button text becomes `self.tr("Update clip {number}")`, and `cancelEditButton` shows.
- Update, i.e. Add while editing:
  - `range_editor.commit()` must pass;
  - call `session.set_queued_cut_range(self._editing, session.start, session.end)`; on `ValueError` show the EMPTY_RANGE text and stay in edit mode;
  - then end the edit, restoring the draft.
- `_end_edit()`: restore `session.set_range(*self._draft)` if there is a draft, clear both fields, put back the Add text, hide `cancelEditButton` and call `queue_panel.set_editing(None)`.
- `_cancel()` (Esc and the Cancel button): if the runner is running, cancel it as today; elif editing, `_end_edit()`.
- On `Loaded` in `_on_open_event` and in `_release_source`, drop the edit **without** restoring (the Session was reloaded or cleared): clear `_editing` and `_draft` and reset the button.
- **Cut all** is disabled while editing, with the tooltip `self.tr("Finish editing the range first.")`.

### Step B6: Cut all

- `start_queue()` (the `cut_all_action` and the panel's `cut_all_requested`):
  1. Return if running, `self.tools is None`, `self.opener.reading`, no source, or editing.
  2. Call `self._commit_output()`, because the queue folder may follow it.
  3. `plan = plan_queue(self.session, self.tools.ffmpeg, self.queue_panel.subfolder())`. If it's a list, show the first issue's text in the status line (texts below), call `queue_panel.mark_problems({i.number for i in plan if i.number is not None})` and return.
  4. `existing = [job.final_output for _, job in plan.jobs if job.final_output.exists()]`. If there are any and `not self.dialogs.confirm_overwrite_all(existing)`, return.
  5. `player.pause()`, progress 0.
  6. Set `self._queue_run = QueueRun(plan.jobs)`, `_running_mode = session.mode`, `_running_source = session.source`, `_trash_after = trash_check.isChecked()`, `_set_saved_output(None)`.
  7. `queue_panel.set_running(True)`, `runner.start(self._queue_run.current[1])`, `_refresh_actions()`.
- `_refresh_actions`: `running = self.runner.is_running() or self._queue_run is not None`. Everything already disabled during a cut stays disabled; add the Add button and action, the rename, remove and cut-all actions, and the panel through `set_running`. The Cut all button's enablement uses the same blocking reasons as Cut, minus the Output field's own problems, plus "nothing pending" and "editing".
- `_on_progress(fraction)`: during a queue run, the progress bar shows `run.overall(fraction)` and the status is `self.tr("Clip {index} of {total} · {percent}%")`, with index 1-based and percent for the current clip. Also call `queue_panel.set_progress(number, fraction)`. Otherwise behave as today.
- `_on_finished(result)`: keep the `_close_when_idle` check first. Then, if `self._queue_run is not None`, call `self._on_queued_cut_finished(result)` and return. The single-cut code below stays unchanged.
- `_on_queued_cut_finished(result)`:
  - `number, _ = run.current`;
  - SUCCEEDED: `session.mark_queued_cut(number, DONE, saved=result.output)`, then `next_ = run.record(result.output)`;
  - FAILED: `session.mark_queued_cut(number, FAILED, error=result.stderr_tail)`, then `next_ = run.record(None)`;
  - CANCELLED: `next_ = run.record(None, cancelled=True)` (the entry stays pending);
  - if `next_`, call `runner.start(next_[1])` and return;
  - otherwise finish the run:
    - `summary = run.summary()`, `self._queue_run = None`, `queue_panel.set_running(False)` and `queue_panel.set_progress(None, 0)`;
    - progress bar: full if anything was saved, else 0;
    - status:
      - all saved: `self.tr("Saved clips: {saved} of {total}, in {folder}.")`;
      - some failed: `self.tr("Saved clips: {saved} of {total}. Failed: {failed}; point at them in the list for details.")`;
      - cancelled: `self.tr("Cancelled. Saved clips: {saved} of {total}.")`;
    - `_set_saved_output(summary.saved[0] if summary.saved else None)` and `QApplication.alert(self)`;
    - if `self._trash_after and summary.all_saved` and every saved path `is_file()` and none `is_same_file` with the source: `_release_source()`, `self._trash_ticket += 1`, then `self._move_to_trash(source, status_text, self._trash_ticket, TRASH_ATTEMPTS)`;
    - `_refresh_actions()`.
- Refactor `_move_to_trash(source, output, …)` to `_move_to_trash(source, saved_text: str, ticket, attempts)`. The single-cut caller passes `self.tr("Saved {path}").format(path=output)`, so its texts stay identical. The retry lambda passes `saved_text` on.
- Issue texts (`_queue_problem_text`):
  - NOTHING_TO_CUT: `self.tr("Every queued clip has been cut.")`;
  - BAD_SUBFOLDER_NAME: `self.tr("The new folder's name can't be used. Change it.")`;
  - FOLDER_IS_FILE: `self.tr("The clip folder is a file. Choose another folder.")`;
  - DUPLICATE_NAME: `self.tr("Two queued clips have the same file name. Rename one of them.")`;
  - OUTPUT_IS_SOURCE: `self.tr("A queued clip would overwrite the source video. Rename it.")`.

### Step B7: leaving a Source with a queue, and the timeline lane

**Discard confirmation**: a helper `_may_discard_queue() -> bool` counts `len(session.queue.pending())`. If it's 0, return True; otherwise return `self.dialogs.confirm_discard_queue(count)`. Call it:
- at the top of `open_file`, after the file-exists check and before the trash ticket and the probe;
- in `close_file`, before `_release_source`;
- in `closeEvent`, when no cut is running: if it returns False, `event.ignore()` and return.

Don't call it from the post-run trash path; every entry is done there.

**Timeline** (`src/clipper/ui/timeline.py`):
- Constants: `QUEUE_LANE_HEIGHT = 16` and `QUEUE_LABEL_MIN_WIDTH = 18` (px a band needs before its number is drawn).
- State: `self._show_queue = True` and `self._selected_queued: int | None = None`. Signal `queued_cut_clicked = Signal(int)`.
- Methods:
  - `set_show_queue(show)`;
  - `show_queue()`;
  - `set_selected_queued_cut(number | None)`;
  - `queue_lane_visible() -> bool`: `self._show_queue and bool(self._session.queue.cuts)`;
  - `queued_cuts_at(x: float) -> tuple[int, ...]`: the numbers of the bands covering `x`, ordered.
- `_base_height()` adds `QUEUE_LANE_HEIGHT` when the lane is visible. In `_on_session_changed` and `set_show_queue`, call `self.updateGeometry()` when lane visibility changed.
- `paintEvent`: when the lane is visible, the track ends `QUEUE_LANE_HEIGHT` higher. Compute `lane_h = QUEUE_LANE_HEIGHT if lane visible else 0`, `track = QRectF(MARGIN, TRACK_TOP, w, height - 2 * TRACK_TOP - lane_h)` and `lane = QRectF(MARGIN, track.bottom() + 3, w, lane_h - 4)`.
  - Handle grips stop at the track: `QRectF(x - 3, 4, 6, height - 8 - lane_h)`.
  - The playhead line keeps the full height.
  - Draw the lane background in `colors["track"]`. For each cut in `ordered()`, fill `QRectF(x0, lane.top(), max(2, x1 - x0), lane.height())`, clipped to `lane`, with `colors["queued_done"]` if DONE, else `colors["queued"]`; overlaps darken by alpha blending.
  - The selected entry gets a 2 px `colors["handle"]` outline.
  - Draw `f"{number:02d}"` in a small font (`font.setPointSizeF(font.pointSizeF() * 0.8)`), left-aligned inside the band, when the band is at least `QUEUE_LABEL_MIN_WIDTH` wide.
- `mousePressEvent`: if the lane is visible and the press is inside the lane, take `queued_cuts_at(x)`. If there is any band, emit `queued_cut_clicked` with the **shortest** band among them (ties: the higher number), then return without seeking or grabbing a handle. A press in the lane with no band does nothing.
- `event()`: on `QEvent.Type.ToolTip` inside the lane, show (`QToolTip.showText`) one line per band under the pointer, `"{nn} · {name} · {start}–{end}"` with `format_time`. Elsewhere call `QToolTip.hideText()` and ignore the event. Return `super().event(event)` for everything else.
- `theme.py`, in `timeline_colors`: add `"queued"` (the highlight colour at alpha 90) and `"queued_done"` (the same at alpha 40). If `tests/ui/test_theme.py` lists the keys, add them there.
- In `MainWindow`: `timeline.queued_cut_clicked` goes to the same handler as the panel's `selected`. Call `timeline.set_selected_queued_cut` whenever the panel selection changes. Apply `timeline.set_show_queue(queue_on_timeline)` at construction.

### Step B8: translations, README

- `.venv/Scripts/python.exe scripts/translations.py update`, then translate every new entry in `src/clipper/i18n/clipper_pl.ts` (no `type="unfinished"` left), then `build`. In `clipper_en.ts`, fill any entry the tool leaves `unfinished` with its source text, as the existing English entries are; `test_english_catalogue_is_complete` fails otherwise. Polish terms to use consistently:

  | English | Polish |
  |---|---|
  | Clips ({count}) | Klipy ({count}) |
  | Add to queue | Dodaj do kolejki |
  | Update clip {number} | Zaktualizuj klip {number} |
  | Cancel edit | Anuluj edycję |
  | Cut all ({count}) / Cut all | Wytnij wszystkie ({count}) / Wytnij wszystkie |
  | Rename… / Edit range / Show in folder / Remove | Zmień nazwę… / Edytuj zakres / Pokaż w folderze / Usuń |
  | Folder: / Change… | Folder: / Zmień… |
  | Save in a new folder | Zapisz w nowym folderze |
  | Show clip queue | Pokaż kolejkę klipów |
  | Show queued cuts on the timeline | Pokaż klipy z kolejki na osi czasu |
  | Clip {index} of {total} · {percent}% | Klip {index} z {total} · {percent}% |
  | Saved clips: {saved} of {total}, in {folder}. | Zapisane klipy: {saved} z {total}, w {folder}. |
  | Discard the clip queue? | Odrzucić kolejkę klipów? |
  | Queued clips not cut yet: {count}. They will be discarded. | Niewycięte klipy w kolejce: {count}. Zostaną odrzucone. |
  | Overwrite all | Zastąp wszystkie |

  Translate the rest in the same plain style as the existing Polish entries.
- `README.md`:
  - In `## Features`, after the "Set the range…" bullet, add: `- **Several clips from one video:** set a range and press **Add to queue** (\`Q\`), repeat, then **Cut all**. The **Clips** panel on the right lists them (rename, edit the range, remove), the timeline shows them as numbered bands, and they are saved as \`clip_01_<name>\`, \`clip_02_<name>\`… next to the source or in a folder you choose, optionally in a new subfolder.`
  - In the shortcuts table, add the rows `| Q | Add the range to the clip queue |`, `| F2 / Del | Rename / remove the selected queued clip |`, `| Ctrl+L | Show or hide the clip queue |` and `| Ctrl+Shift+Enter | Cut all queued clips |`, and change the Esc row's action to `Cancel the running cut, or the range edit`.

**Verify**: `grep -c 'type="unfinished"' src/clipper/i18n/clipper_pl.ts` → `0`; `.venv/Scripts/python.exe -m pytest -q tests/ui/test_main_window.py -k readme` → passes.

### Step B9: full gate

Run `translations.py build`, then all five commands from "Commands you will need" → all green.

## Test plan

Every new test: `@pytest.mark.req("F33")` and `@pytest.mark.phase(6)`. Add `"F18"` where the timeline is involved, `"F31"` for trash cases, `"F23"` for settings and `"F17"` for shortcuts.

**Part A**
- `tests/unit/test_queue.py` (new; pattern: `tests/unit/test_session.py`):
  - numbers grow and are never reused after a remove;
  - `queued_cut_name` gives `clip_01_…`, and `clip_100_…` past 99;
  - `ordered()` sorts by start, then number;
  - `pending()` keeps FAILED and drops DONE;
  - `renamed` keeps the suffix, resets DONE and FAILED to PENDING and clears `saved` and `error`;
  - `renamed` with each unusable stem raises `ValueError`, parametrized over `""`, `" a"`, `"a."`, `"a/b"`, `"a:b"`, `"CON"`, `"lpt1"`, `"x\x01"`;
  - `reranged` resets the state;
  - `removed` and `get` raise `KeyError` for an unknown number;
  - `default_subfolder(Path("x/stream.mkv")) == "stream_clips"`.
- `tests/unit/test_session.py`:
  - `load` and `clear` empty the queue;
  - `add_queued_cut` snapshots the current Range (changing the Range afterwards leaves the entry alone) and notifies once;
  - Add with an empty Range raises;
  - `queue_folder` follows `set_output` until `set_queue_folder`, then stays;
  - `set_queued_cut_range` clamps, and raises for an empty span;
  - `keyframe_lead_at(start)` matches `keyframe_lead` for the current start and differs for another start;
  - `rename_queued_cut` uses the Source's suffix.
- `tests/unit/test_jobs.py`:
  - `plan_queue` returns jobs in start order, skipping DONE;
  - each argv carries its own `-ss` and `-t` (use the existing `contains_run`);
  - the final paths sit in the queue folder, or in `folder / subfolder`;
  - Fast mode uses each entry's own keyframe lead in `clip_duration`;
  - the issue cases: nothing pending, a bad subfolder, a folder that is a file, duplicate names differing only in case (both numbers reported), an entry named like the Source in the Source's folder;
  - `plan_cut` output is unchanged (the existing tests cover it).
- `tests/unit/test_queue_run.py`:
  - three jobs, all saved: `all_saved`;
  - a failure in the middle: the run goes on, and `failed == (n,)`;
  - a cancel on job 2: returns None, `cancelled` is True, and job 3 is never returned;
  - `record` after the end raises `RuntimeError`;
  - an empty job list raises `ValueError`;
  - `overall(0.5)` on index 1 of 4 is `0.375`.
- `tests/integration/test_runner.py`: the two-job real run from Step A5.

**Part B**: `tests/ui/test_queue.py` (new; patterns: `tests/ui/test_main_window.py` for `click`, `commit`, `result` and the F31 tests; drive with `h.runner.finish(result(...))` and write the output file first, as `finish_cut` does):
- The panel is hidden on start and after loading. `Q` (or a click on `addToQueueButton`) adds `clip_01_<name>` with the current Range and shows the panel. A second Add gives `clip_02_…`, and the title says `(2)`.
- Add is disabled for an empty Range and enabled without FFmpeg (`harness(tools_found=False)`).
- `Ctrl+L` shows an empty panel with `queueEmptyHint` visible, and hides it again.
- Removing the last entry hides the panel.
- Clicking a row seeks the player to its start (`h.player.seeks`).
- F2 opens `queueRenameEdit`. Typing `gol` + Enter renames to `gol.mp4`. An unusable name keeps the editor open and sets the status text.
- Edit range:
  - the Range fields show the entry's times and the button reads "Update clip 01";
  - changing the end and pressing Add updates the entry and restores the previous draft Range;
  - Esc instead leaves the entry unchanged and restores the draft.
- Cut all:
  - two entries → `h.runner.jobs` gets job 1; finishing it starts job 2; finishing that ends the run;
  - both rows are done, the status names `2 of 2`, `showInFolderButton` is visible and `cutAllButton` reads `(0)` and is disabled.
- Failure: job 1 FAILED, job 2 SUCCEEDED → entry 1 is FAILED with the stderr in its row tooltip, entry 2 is DONE, no error dialog (`h.dialogs.errors == []`), and the status mentions the failure.
- Cancel: job 1 CANCELLED → no job 2, both entries still pending, and the status says Cancelled.
- Overwrite:
  - existing files are prompted once with all their paths (`h.dialogs.overwrite_all_prompts`);
  - answering False starts nothing.
- Duplicate names (rename entry 2 to entry 1's stem) → Cut all starts nothing and the status shows the duplicate text.
- Subfolder: ticking `queueSubfolderCheck` → job paths are under `<folder>/<stem>_clips/`, and `queue_subfolder_changed` was emitted with True.
- Folder: `h.dialogs.next_folder = tmp / "elsewhere"`, then click `queueFolderButton` → job paths are under it. Changing the Output field afterwards no longer moves them.
- Trash (F31):
  - box ticked and both entries saved → `h.trash.calls == [source]`;
  - one failed → `h.trash.calls == []`;
  - the decision is taken at the start (untick during the run → still trashed).
- Discard:
  - with a pending entry, `open_file` of another file prompts (`h.dialogs.discard_prompts == [1]`); answering False keeps the Source and the queue;
  - `close_file` prompts too;
  - with every entry done, nothing prompts.
- Locked during a run: the Add button, the panel list, the timeline and the play button are disabled.
- Single Cut still works with a non-empty queue and leaves the queue untouched.
- `tests/ui/test_timeline.py`:
  - no lane without cuts (height = the old base height);
  - adding a cut grows the height by `QUEUE_LANE_HEIGHT`, and `set_show_queue(False)` shrinks it back;
  - `queued_cuts_at` for overlapping cuts returns both;
  - a press in the lane over two overlapping bands emits the shorter one's number and does not seek (`player.seeks` unchanged);
  - a press on the track still seeks.
- `tests/unit/test_settings_store.py`: `queue_subfolder` is False by default and persists; `queue_on_timeline` is True by default, `"false"` reads as False, and it persists.

**Manual check (owner, before merging PR 2)**, to put in the PR body as `- [ ]` items:
- [ ] A real 1–2 h file: queue 5 clips (two of them overlapping), Fast mode, Cut all. Five playable files, named `clip_01…05`, next to the source.
- [ ] The same in Accurate mode with **Save in a new folder** → the files are in `<stem>_clips`, and the progress bar walks across the whole run.
- [ ] Cancel in the middle of clip 3 → clips 1–2 exist, no `.clipper-part` file is left, and Cut all (3) resumes the rest.
- [ ] Rename in place (F2), Edit range (double-click, then Esc), Remove (Del): all behave as described.
- [ ] Timeline bands in light and dark themes, at 150% scaling; overlaps readable; the tooltip lists both clips.
- [ ] **Source to Recycle Bin** ticked: the source goes to the bin only after a fully successful run.
- [ ] Open another video with unfinished clips → the discard question appears.

## Done criteria

- [ ] Part A: the full gate passes; `grep -n "PySide6" src/clipper/core/queue.py src/clipper/core/queue_run.py` prints nothing; `docs/adr/0012-cut-queue.md` exists; `grep -n "Cut queue" GLOSSARY.md` finds the entry; `grep -n "| F33 |" TEST_PLAN.md` finds the row.
- [ ] Part B: the full gate passes; `grep -c 'type="unfinished"' src/clipper/i18n/clipper_pl.ts` prints `0`; `grep -n "runner.py" <(git diff --name-only master)` prints nothing (the runner is untouched).
- [ ] `git status` shows only files listed in the part's Scope.
- [ ] `plans/README.md` row updated.

## STOP conditions

Stop and report back (do not improvise) if:
- The drift check shows changes and the excerpts no longer match the live code.
- Starting the next job from inside the `finished` slot fails, or `CutRunner` reports "a cut is already running". The design depends on `CutRunner` clearing `_run` before it emits `finished`.
- The import graph forces `clipper.core.queue` to import `clipper.core.session` (a cycle), or a pure module needs Qt.
- Item widgets in the `QListWidget` don't deliver clicks or double-clicks to the list. Report rather than switching to a model/delegate design.
- Any existing test changes meaning (not just a new keyword or helper) to pass, especially the single-Cut and F31 tests.
- The README shortcut test can't be satisfied because Qt's PortableText for Delete or `Ctrl+Shift+Enter` differs from the table. Report the exact text; don't change the test.
- A step's verification fails twice after a reasonable fix attempt, or a change seems to need a file outside the part's Scope.

## Maintenance notes

- **Quick repeat** (deferred) can be built on `queued_cut_name`-style numbering applied to the Output field after a single Cut. Nothing here blocks it.
- **Cut list** (deferred) would need a concat step and its own Fast-mode keyframe handling. Don't reuse `QueueRun` for it; it produces one file, not N.
- If bands ever become draggable, the lane's press handling in `TimelineWidget.mousePressEvent` is the place to extend. The Range handles must keep priority on the track.
- If Cut mode or encoder options become per entry, `plan_queue` is the one place that reads `session.mode`.
- Reviewers should check:
  - that `_on_finished` keeps the single-cut path byte-identical;
  - that the trash decision for a queue is taken in `start_queue` and needs `summary.all_saved`;
  - that the panel never writes to the Session itself (signals only).
- The website (`site/`) feature list doesn't mention the queue yet. The owner updates it separately.
