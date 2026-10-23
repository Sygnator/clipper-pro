# Plan 002: `CutRunner` never emits `finished` from inside `start()`

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ede318b..HEAD -- src/clipper/core/ffmpeg/runner.py src/clipper/ui/main_window.py src/clipper/selftest.py tests/integration/test_runner.py TEST_PLAN.md`
> If an in-scope file changed, compare the excerpts below with the live code.
> A mismatch is a STOP condition. Plan 001 legitimately changes
> `runner.py:_finish` (an `is_same_file` guard), so that change is expected.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none (plan 003 depends on this one)
- **Category**: bug
- **Planned at**: commit `ede318b`, 2026-10-23

## Why this matters

`CutRunner.start()` can finish a job **synchronously**, before `start()` returns, in two cases:
- creating the output folder fails (for example, a parent is a file, or the drive doesn't exist);
- on Windows, QProcess reports `FailedToStart` (for example, ffmpeg.exe was deleted after the app started) while still inside `QProcess.start()`.

`MainWindow.start_cut` runs `self.runner.start(job)` and then sets the status to "Cutting…". The user therefore sees the failure dialog, and afterwards the status bar says "Cutting…" forever while nothing is running.

`selftest.py` already works around this (`if not results:` before `loop.exec()`). `ProbeJob` avoids the problem by launching from the event loop (`QTimer.singleShot(0, ...)`). This plan gives `CutRunner` the same contract: **`finished` is always emitted later, from the event loop**.

## Current state

- **`src/clipper/core/ffmpeg/runner.py`**, lines 62–82:
  ```python
  def start(self, job: CutJob) -> None:
      if self._run is not None:
          raise RuntimeError("a cut is already running")
      process = FfmpegProcess(job.argv, self)
      run = self._run = _Run(job, process)
      process.stdout.connect(self._on_stdout)
      process.stderr.connect(run.stderr.feed)
      process.finished.connect(self._on_finished)
      try:
          job.final_output.parent.mkdir(parents=True, exist_ok=True)
      except OSError as exc:
          run.stderr.feed(f"Cannot create the output folder: {exc}\n".encode())
          self._finish(CutStatus.FAILED, None)
          return
      process.start()

  def cancel(self) -> None:
      """Stop the running cut; ``finished`` then reports CANCELLED. No-op when idle."""
      if self._run is not None:
          self._run.cancelled = True
          self._run.process.kill()
  ```
  `FfmpegProcess.kill()` (in `process.py`) does nothing if the process isn't running yet.
- **The pattern to copy**, from `src/clipper/core/ffmpeg/probe.py:165-166`:
  ```python
  # Start from the event loop so callers can connect before any signal fires.
  QTimer.singleShot(0, self._process.start)  # pyright: ignore[reportUnknownMemberType]
  ```
  The `pyright: ignore` is needed because the PySide stubs type `singleShot` overloads loosely.
- **`src/clipper/ui/main_window.py`**, lines 524–528 in `start_cut`:
  ```python
  self.player.pause()
  self.progress.setValue(0)
  self.runner.start(job)
  self.status.setText(self.tr("Cutting…"))
  self._refresh_actions()
  ```
- **`src/clipper/selftest.py`**, lines 99–103:
  ```python
  runner.finished.connect(done)
  runner.start(job)
  if not results:
      loop.exec()
  return results[0]
  ```
- **TEST_PLAN.md §5.3, `CutRunner`:** "`finished` fires **exactly once**. A failed start gives `FAILED` with `exit_code=None`."
- **Conventions:**
  - pyright strict applies to `core/`.
  - The only process launcher is `FfmpegProcess` (ADR 0004: QProcess, no threads).
  - Integration tests use the `Run` helper in `tests/integration/test_runner.py:42-62`.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Lint | `uv run ruff check . && uv run ruff format --check .` | exit 0 |
| Types | `uv run pyright` | `0 errors` |
| Runner tests | `uv run pytest tests/integration/test_runner.py -q` | all pass |
| Full suite | `uv run pytest -q` | all pass |
| Self-test | `uv run python -m clipper --self-test` | ends with `self-test OK` |

## Scope

**In scope:**
- `src/clipper/core/ffmpeg/runner.py`
- `src/clipper/ui/main_window.py` (only the 3 lines in `start_cut` shown above)
- `tests/integration/test_runner.py`
- `TEST_PLAN.md` (§5.3 `CutRunner` bullet)

**Out of scope:**
- `process.py`: leave `FfmpegProcess` as it is. The fix belongs in the runner, which owns the contract.
- `selftest.py`: its `if not results` guard stays harmless; don't touch it.
- `probe.py`: already asynchronous.

## Git workflow

- Current branch. **Do NOT commit or push.** The owner commits (GPG-signed). Leave the changes uncommitted.

## Steps

### Step 1: Launch from the event loop

Restructure `CutRunner` like this, keeping the existing names and docstrings:
```python
def start(self, job: CutJob) -> None:
    """Queue ``job``. ``finished`` is always emitted later, never from inside start()."""
    if self._run is not None:
        raise RuntimeError("a cut is already running")
    process = FfmpegProcess(job.argv, self)
    run = self._run = _Run(job, process)
    process.stdout.connect(self._on_stdout)
    process.stderr.connect(run.stderr.feed)
    process.finished.connect(self._on_finished)
    QTimer.singleShot(0, self._launch)  # pyright: ignore[reportUnknownMemberType]

def _launch(self) -> None:
    run = self._run
    if run is None:
        return
    if run.cancelled:
        self._finish(CutStatus.CANCELLED, None)
        return
    try:
        run.job.final_output.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        run.stderr.feed(f"Cannot create the output folder: {exc}\n".encode())
        self._finish(CutStatus.FAILED, None)
        return
    run.process.start()
```
- Import `QTimer` from `PySide6.QtCore`.
- `is_running()` stays `self._run is not None`, so it is already `True` right after `start()`.

**Verify**: `uv run pyright` → `0 errors`; `uv run pytest tests/integration/test_runner.py -q` → all pass.

### Step 2: Belt and braces in the window

In `MainWindow.start_cut`, set the status *before* starting the runner:
```python
self.player.pause()
self.progress.setValue(0)
self.status.setText(self.tr("Cutting…"))
self.runner.start(job)
self._refresh_actions()
```

**Verify**: `uv run pytest tests/ui/test_main_window.py -q` → all pass.

### Step 3: Tests (see the Test plan), then update TEST_PLAN §5.3

Append this to the `CutRunner` bullet in TEST_PLAN.md: "`finished` is never emitted from inside `start()`; even a failed start or an immediate cancel is reported from the event loop."

**Verify**: full suite and self-test pass.

## Test plan

Add these to `tests/integration/test_runner.py`, near `test_missing_ffmpeg_fails_cleanly` (line ~158). Do **not** use the `Run` helper here, because it wraps `start()` in `waitSignal`. Connect the signal to a list, call `start`, assert the list is empty, then `qtbot.waitUntil(lambda: len(results) == 1, timeout=10_000)`.

1. **`test_failed_start_is_reported_asynchronously`** (`@pytest.mark.req("F13", "F12")`): `make_job(tmp_path / "no" / "ffmpeg.exe", video("mp4"), 1.0, 3.0)`.
   - The list is empty right after `start`.
   - Then exactly one `FAILED` result with `exit_code is None`.
2. **`test_uncreatable_output_folder_fails_asynchronously`** (`@pytest.mark.req("F8", "A2")`):
   - Create a regular file `blocker = tmp_path / "blocker"`.
   - Use `output=blocker / "sub" / "out.mp4"` in `make_job(tools.ffmpeg, video("mp4"), 1.0, 3.0, output=...)`.
   - The list is empty right after `start`.
   - Then `FAILED`, and `"Cannot create the output folder"` is in `stderr_tail`.
3. **`test_cancel_before_launch_reports_cancelled`** (`@pytest.mark.req("A1", "A2")`):
   - Call `start(job)` and then immediately `cancel()`.
   - Exactly one `CANCELLED`, with `exit_code is None`.
   - `not job.temp_output.exists()` and `not job.final_output.exists()`.

## Done criteria

- [ ] ruff (check and format) exits 0
- [ ] `uv run pyright` reports `0 errors`
- [ ] `uv run pytest -q` exits 0, with 3 new tests passing
- [ ] `uv run python -m clipper --self-test` ends with `self-test OK`
- [ ] In `runner.py`, `grep -n "process.start()" src/clipper/core/ffmpeg/runner.py` shows the call only inside `_launch`
- [ ] Only in-scope files changed (`git status`), plus `plans/README.md`

## STOP conditions

- Any existing test in `test_runner.py` or `test_main_window.py` starts failing, and the cause is not obvious from this plan.
- `test_cancel_reports_cancelled_and_leaves_nothing` (the slow test) becomes flaky. Report it rather than adding sleeps.
- Making `start()` asynchronous appears to require changing the `Runner` Protocol in `main_window.py` or `FakeRunner` in `tests/support/fakes.py`. It should not.

## Maintenance notes

- Anything new that drives `CutRunner` (a Phase 3+ job queue) can rely on this: "`start()` returns before any signal". Don't reintroduce synchronous early exits in `start()`.
- Plan 003 (closing the window during a cut) relies on `cancel()` → exactly one `CANCELLED` arriving later, including before launch.
