# Plan 020: `FfmpegProcess` owns a run's whole lifecycle, from start to one Outcome

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 75f1000..HEAD -- src/clipper/core/ffmpeg/process.py src/clipper/core/ffmpeg/runner.py src/clipper/core/ffmpeg/probe.py src/clipper/core/ffmpeg/thumbnails.py tests/integration/test_thumbnails.py TEST_PLAN.md`
> If an in-scope file changed since this plan was written, compare the
> "Current state" excerpts with the live code. A mismatch is a STOP condition.

## Status

- **Priority**: P2
- **Effort**: M
- **Risk**: MED (Qt object lifetimes; two shipped bugs came from exactly this area)
- **Depends on**: none
- **Category**: tech-debt (architecture)
- **Planned at**: commit `75f1000`, 2026-10-28
- **Issue**: #23

## Why this matters

`FfmpegProcess` (`src/clipper/core/ffmpeg/process.py`) wraps `QProcess`, but its interface is shallow. Its callers must know these rules:
- `finished` can fire **inside** `start()`, when the program fails to start;
- the caller must dispose of the object itself, in a way that survives its parent going away;
- with no exit code and empty stderr, the caller must ask `error_string()` why it failed;
- the caller must tell its own kill apart from a crash.

Each of the three owners (`CutRunner`, `FfprobeJob`, `ThumbnailService`) re-implements those rules differently, and two shipped bugs came from that spread:
- **#13:** a double delete that aborted the interpreter;
- **#15:** unbounded recursion on a failed start.

After this plan:
- `FfmpegProcess` owns the whole lifecycle: an always-asynchronous start, an optional timeout, cancel, exactly one `Outcome` value, and self-disposal.
- The three owners keep only their own behaviour.
- One test suite checks the lifecycle at the process's interface, instead of three owners checking it indirectly.

It is a refactor: nothing the user sees changes.

## The new interface (decided; implement exactly this)

In `src/clipper/core/ffmpeg/process.py`:

```python
class Ending(Enum):
    """How a run ended."""

    EXITED = "exited"  # the program ran to its end; Outcome.exit_code says how it went
    FAILED_TO_START = "failed_to_start"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


@dataclass(frozen=True)
class Outcome:
    ending: Ending
    exit_code: int | None  # set only when ending is EXITED
    stdout: bytes  # everything the program wrote to stdout
    stderr: str  # the last 20 lines, decoded as UTF-8; why it failed to start, if it did

    @property
    def succeeded(self) -> bool:
        return self.ending is Ending.EXITED and self.exit_code == 0


class FfmpegProcess(QObject):
    stdout = Signal(bytes)  # chunks as they arrive, for live progress
    finished = Signal(object)  # Outcome

    def __init__(self, argv: Sequence[str], parent: QObject | None = None, *, timeout_s: float | None = None) -> None: ...
    def start(self) -> None: ...
    def cancel(self) -> None: ...
```

The contract. Each line becomes a test in Step 1:
1. `finished` fires **exactly once**, always **from the event loop**: never inside `start()` and never inside `cancel()`.
2. `start()` schedules the launch for the next event-loop pass. Calling it a second time raises `RuntimeError`.
3. `cancel()` works at any time:
   - running: the program is killed, and the outcome is `CANCELLED`;
   - after `start()` but before the launch, or with no `start()` at all: nothing is launched, and the outcome is `CANCELLED`;
   - after the outcome: it does nothing, and it does not raise, even once the object has been deleted.
4. `timeout_s`, if given, counts from the launch. A program still running then is killed, and the outcome is `TIMED_OUT`. If the program has already exited, it's reported as `EXITED`.
5. A program that can't be started gives `FAILED_TO_START`, with `exit_code=None` and `stderr` set to `QProcess.errorString()`.
6. `exit_code` is set only for `EXITED`. It may be negative on Windows (FFmpeg's AVERROR codes), and that is still `EXITED`, not a crash.
7. Self-disposal happens **before** `finished` is emitted: the object moves to the application with `dispose_later(self)`, and is deleted on a later event-loop pass. After that the parent can go away at any moment, even inside a `finished` handler. Callers never call `dispose_later` on an `FfmpegProcess` again.
8. If the parent is deleted before the outcome, the program is killed with it and nothing is delivered. That is Qt's ordinary child deletion.

Removed from the interface: the `stderr` signal, `argv`, `error_string()`, `is_running()` and `kill()`. Only the four owners in this plan use them (verified with grep at `75f1000`). `dispose_later`, `run_sync` and `Completed` stay exactly as they are.

**Why these choices:**
- **`Outcome.stderr` is a decoded 20-line tail.** It reuses the pure `StderrTail` (F12's 20 lines). ADR 0004 says "Output decoding … and line buffering live in the pure parsers, not in the process wrapper". That still holds, because the decoding code stays in `progress.StderrTail`, and the wrapper only feeds it.
- **The async ffprobe error now carries the last 20 lines, not the whole stderr.** `ffprobe -v error` writes a line or two, so nothing visible changes.
- **`Outcome.stdout` holds everything.** The probe and the thumbnails need all of it. For a cut, the `-progress` output is about 0.5 KB per second of wall time, which is negligible.
- **The launch and the timeout use child `QTimer` objects, not `QTimer.singleShot`.** A child timer dies with the process, so a process deleted with its parent before the launch never fires a callback on a dead object.
- **The class keeps its name and module.** `REBUILD_PLAN.md` §3.1 names `FfmpegProcess` in `process.py` as "the single QProcess wrapper".

## Current state

All excerpts are from `75f1000`.

### `src/clipper/core/ffmpeg/process.py` (117 lines): the wrapper to deepen

Lines 32–93, the whole class:

```python
class FfmpegProcess(QObject):
    stdout = Signal(bytes)
    stderr = Signal(bytes)
    # The exit code, or None when the process was killed or never started.
    finished = Signal(object)

    def __init__(self, argv: Sequence[str], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._argv = list(argv)
        self._done = False
        self._killed = False
        self._process = QProcess(self)
        self._process.readyReadStandardOutput.connect(self._read_stdout)
        self._process.readyReadStandardError.connect(self._read_stderr)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
    ...
    def start(self) -> None:
        log.info("start: %s", self._argv)
        self._process.start(self._argv[0], self._argv[1:])  # pyright: ignore[reportUnknownMemberType]
    ...
    def _on_error(self, error: QProcess.ProcessError) -> None:
        # Only a failed start skips `finished`; every other error is followed by it.
        if error == QProcess.ProcessError.FailedToStart:
            self._finish(None)

    def _finish(self, exit_code: int | None) -> None:
        if self._done:
            return
        self._done = True
        log.info("exit %s: %s", exit_code, self._argv[0])
        self.finished.emit(exit_code)
```

`_on_error` runs synchronously inside `QProcess.start()`, so `finished` fires inside `FfmpegProcess.start()`. That is the leaked ordering rule.

Lines 20–29, kept unchanged:

```python
def dispose_later(obj: QObject) -> None:
    """Delete a finished process or job later, owned by the application, not its parent.
    ...
    """
    obj.setParent(QCoreApplication.instance())
    obj.deleteLater()
```

### What each owner re-implements today

| Concern | `CutRunner` (`runner.py`) | `FfprobeJob` (`probe.py`) | `ThumbnailService` (`thumbnails.py`) |
|---|---|---|---|
| Deferring the start | `QTimer.singleShot(0, self._launch)` (line 72) | `QTimer.singleShot(0, self._start)` (line 185) | `_pump_later` (lines 203–212, the #15 fix) |
| Timeout | none | `_timer` + `_timed_out` (lines 186–206) | watchdog `QTimer(process)` (lines 171–174) |
| Disposal | `dispose_later(run.process)` (line 130) | — (the probers dispose of the *job*, which stays) | `dispose_later(process)` (line 191, the #13 fix) |
| "exit None, empty stderr → `error_string()`" | lines 109–110 | lines 216–217 | missing |
| Own kill vs crash | `run.cancelled` | `_cancelled`, `_timed_out` | `_stopping` + `weakref` (lines 164–168, 206) |

### `src/clipper/core/ffmpeg/runner.py` (132 lines)

Lines 41–50 and 63–112:

```python
class _Run:
    """State for the job in flight."""

    def __init__(self, job: CutJob, process: FfmpegProcess) -> None:
        self.job = job
        self.process = process
        self.progress = ProgressParser(max(job.clip_duration, 1e-3))
        self.stderr = StderrTail()
        self.cancelled = False
...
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

    def cancel(self) -> None:
        """Stop the running cut; ``finished`` then reports CANCELLED. No-op when idle."""
        if self._run is not None:
            self._run.cancelled = True
            self._run.process.kill()
...
    def _on_finished(self, exit_code: int | None) -> None:
        run = self._run
        if run is None:
            return
        if run.cancelled:
            self._finish(CutStatus.CANCELLED, exit_code)
        elif exit_code == 0:
            self._finish(CutStatus.SUCCEEDED, exit_code)
        else:
            if exit_code is None and not run.stderr.text():
                run.stderr.feed(run.process.error_string().encode())
            self._finish(CutStatus.FAILED, exit_code)
```

`_finish` (lines 113–132) promotes or deletes the temp file, calls `dispose_later(run.process)` at line 130, and emits `CutResult`. Only the `dispose_later` line changes there.

### `src/clipper/core/ffmpeg/probe.py` (402 lines): `FfprobeJob`, lines 157–226

```python
class FfprobeJob(QObject):
    """One asynchronous ffprobe run whose stdout is turned into a result by ``parse``.

    Emits exactly one of ``succeeded`` or ``failed``, unless it is cancelled first, in
    which case it emits neither. A run that takes longer than ``timeout_s`` (a stalled
    network share) is killed and reported as failed, so the window never waits forever.
    """

    succeeded = Signal(object)  # whatever ``parse`` returns
    failed = Signal(object)  # ProbeError

    def __init__(self, argv, parse, parent=None, *, timeout_s: float) -> None:
        super().__init__(parent)
        self._parse = parse
        self._stdout = bytearray()
        self._stderr = bytearray()
        self._process = FfmpegProcess(argv, self)
        self._process.stdout.connect(self._stdout.extend)
        self._process.stderr.connect(self._stderr.extend)
        self._process.finished.connect(self._on_finished)
        # Start from the event loop so callers can connect before any signal fires.
        QTimer.singleShot(0, self._start)  # pyright: ignore[reportUnknownMemberType]
        self._cancelled = False
        self._timed_out = False
        self._timer = QTimer(self)
        ...
```

(The real `__init__` signature is annotated: `argv: list[str], parse: Callable[[str], object], parent: QObject | None = None, *, timeout_s: float`. Keep it.)

`Prober` (lines 282–319) and `KeyframeProber` (lines 322–396) call `dispose_later(job)` on the **job**. That stays: the jobs are their own objects, and simplifying them is a follow-up (see Maintenance notes).

### `src/clipper/core/ffmpeg/thumbnails.py` (212 lines): `ThumbnailService`

Lines 109–117 (`cancel_all`), 156–178 (`_launch`) and 180–212 (`_on_finished`, `_pump_later`):

```python
    def cancel_all(self) -> None:
        """Forget queued requests and stop the running ones; nothing more is delivered."""
        self._generation += 1
        self._pending.clear()
        self._identities.clear()
        for process in self._running.values():
            self._stopping.add(process)
            process.kill()
        self._running.clear()
...
    def _launch(self, request: _Request) -> None:
        process = FfmpegProcess(
            thumbnail_argv(self._ffmpeg, request.source, request.t, request.height), self
        )
        output = bytearray()
        generation = self._generation
        process.stdout.connect(output.extend)
        # Weak, or the connection would keep the service alive for as long as the process.
        owner = weakref.ref(self)

        def on_finished(exit_code: int | None) -> None:
            if (service := owner()) is not None:
                service._on_finished(request, process, output, exit_code, generation)

        process.finished.connect(on_finished)
        watchdog = QTimer(process)  # dies with the process
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(process.kill)
        watchdog.start(round(THUMBNAIL_TIMEOUT_S * 1000))
        self._running[request.key] = process
        self.processes_started += 1
        self.max_concurrent_seen = max(self.max_concurrent_seen, self._busy())
        process.start()

    def _on_finished(
        self,
        request: _Request,
        process: FfmpegProcess,
        output: bytearray,
        exit_code: int | None,
        generation: int,
    ) -> None:
        if self._running.get(request.key) is process:
            del self._running[request.key]
        self._stopping.discard(process)
        dispose_later(process)
        if generation == self._generation:
            image = QImage.fromData(bytes(output)) if exit_code == 0 else QImage()
            if image.isNull():
                self._failed.add(request.key)
            else:
                self._remember(request.key, image)
                if self._disk is not None:
                    self._disk.write(request.key, ".png", bytes(output))
                self.thumbnail_ready.emit(request.t, image)
        self._pump_later()

    def _pump_later(self) -> None:
        """Launch the next tiles from the event loop. A start that fails reports back
        inside ``start()``, so pumping from here would recurse once per queued tile."""
        ...
```

`_stopping` is **not** kill bookkeeping. It counts killed processes against `max_processes` until they really exit, so keep it.

### Tests that exist today

- **There is no direct test of `FfmpegProcess`.** Its rules are checked only through the owners:
  - `tests/integration/test_runner.py`: `test_failed_start_is_reported_asynchronously` (line 200), `test_cancel_before_launch_reports_cancelled` (line 227);
  - `tests/integration/test_probe.py`: the async, failure, missing-binary and timeout tests (lines 57–121);
  - `tests/integration/test_prober.py`;
  - `tests/integration/test_thumbnails.py`.
- **These owner tests check each owner's own documented contract** (`TEST_PLAN.md` §5.3), so they all stay. One exception: `test_a_long_queue_fails_cleanly_when_ffmpeg_stops_starting` (`test_thumbnails.py`, lines 130–145). It pokes the private `service._ffmpeg`, and Step 5 rewrites it.
- **The structural pattern for the new test file** is `tests/integration/test_runner.py`:
  - module header: `from tests.support.phase import require`, then `x = require("clipper.core.ffmpeg.<module>", phase=1)`, then `pytestmark = [pytest.mark.ffmpeg]`;
  - every test has `@pytest.mark.req(...)` with IDs from `TEST_PLAN.md` §6. `tests/test_traceability.py` rejects unknown IDs.
  - helpers like `start_and_collect`/`wait_for_one` (lines 183–196) catch duplicate signals with `qtbot.wait(100)`.
  - the `tools` fixture (`tests/integration/conftest.py`) gives `tools.ffmpeg`/`tools.ffprobe` and skips the test when FFmpeg is absent.

### Conventions

- `src/clipper/core` is pyright **strict** (`pyproject.toml` `[tool.pyright] strict = ["src/clipper/core"]`).
  - Annotate nested callbacks with a `def`, as `thumbnails.py` does, not with a lambda.
  - Keep the existing `# pyright: ignore[reportUnknownMemberType]` on `QProcess.start(...)`.
- Docstrings and comments are short and plain, in English, and explain *why*. Match `process.py`'s existing tone.
- `core` may import only `PySide6.QtCore` (`tests/unit/test_architecture.py`). `process.py` may import from the pure `clipper.core.ffmpeg.progress`.
- Line endings: the working copy uses CRLF (`core.autocrlf`). Use an editor that keeps them. `git diff` must not show whole-file changes.

## Commands you will need

There is no `uv` on the owner's machine. Run everything through the venv, from the repository root:

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `.venv/Scripts/python.exe -m ruff check .` | `All checks passed!` |
| Format | `.venv/Scripts/python.exe -m ruff format --check .` | `… files already formatted` |
| Types | `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | `0 errors` |
| One file | `.venv/Scripts/python.exe -m pytest -q tests/integration/test_process.py` | all pass |
| Suite | `.venv/Scripts/python.exe -m pytest -q` | 0 failed, 0 errors |
| Self-test | `.venv/Scripts/python.exe -m clipper --self-test` | ends with `self-test OK` |

Baseline at `75f1000`: `pytest -q` → 461 passed, 5 skipped.

## Scope

**In scope** (the only files you modify):
- `src/clipper/core/ffmpeg/process.py`
- `src/clipper/core/ffmpeg/runner.py`
- `src/clipper/core/ffmpeg/probe.py` (only `FfprobeJob` and the imports)
- `src/clipper/core/ffmpeg/thumbnails.py`
- `tests/integration/test_process.py` (create)
- `tests/integration/test_thumbnails.py` (only the one test named in Step 5)
- `TEST_PLAN.md` (§5.3, one new bullet)
- `plans/README.md` (status row)

**Out of scope** (do NOT touch, even though they look related):
- **`run_sync`, `Completed` and `dispose_later` in `process.py`.** The CLI, the self-test and the probers use them as they are.
- **`Prober`, `KeyframeProber`, `ProbeJob`, `KeyframeJob`, `start_probe` and `start_keyframes`.** Collapsing that stack is a separate follow-up, and the `TEST_PLAN.md` §5.3 contract names them.
- **The public interfaces of `CutRunner`, `FfprobeJob`/`ProbeJob`/`KeyframeJob` and `ThumbnailService`:** their signals, their methods and when their results arrive. `MainWindow`, `selftest.py` and the fakes in `tests/support/fakes.py` depend on them.
- **The other owner tests** (`test_runner.py`, `test_probe.py`, `test_prober.py`, and the rest of `test_thumbnails.py`). They must pass **unchanged**. That is the proof the refactor kept each owner's behaviour.
- **`src/clipper/ui/*`, `src/clipper/main.py` and `selftest.py`.**
- **Any change to how the `QProcess` is created on Windows** (`setCreateProcessArgumentsModifier`, `CREATE_NO_WINDOW`). The A8 console-flash behaviour is verified by hand and must not move.

## Git workflow

- Branch: `chore/23-ffmpeg-run-module`. It already exists and holds this plan.
- **Do not commit, push or open a PR.** The repository owner makes GPG-signed commits. Leave the changes in the working tree, or in your worktree if you were dispatched into one.
- For reference, the commit subjects are imperative, plain English, with no prefix: "Let the Session say when the effective start is unknown".

## Steps

### Step 1: Write the interface test suite (it fails for now)

Create `tests/integration/test_process.py`. Model the header on `tests/integration/test_runner.py`:

```python
"""The FfmpegProcess lifecycle: one Outcome, always from the event loop, then self-disposal."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QObject

from tests.support import media
from tests.support.phase import require

process_mod = require("clipper.core.ffmpeg.process", phase=1)
Ending = process_mod.Ending

pytestmark = [pytest.mark.ffmpeg]
```

Helpers:
- **`collect(process) -> list[Any]`** connects `finished` to `list.append` and returns the list.
- **`wait_for_one(qtbot, outcomes)`** is the same as `test_runner.py`'s: `waitUntil(len == 1, timeout=10_000)`, then `qtbot.wait(100)`, then assert that the length is still 1.
- **`long_run(ffmpeg: Path) -> list[str]`** is a program that runs for about 60 s, writes `-progress` blocks to stdout every half second, and needs no input file:
  ```python
  [str(ffmpeg), "-hide_banner", "-nostdin", "-re", "-f", "lavfi",
   "-i", "sine=frequency=440:sample_rate=8000", "-t", "60",
   "-progress", "pipe:1", "-f", "null", "-"]
  ```
- **The missing binary** is `str(tmp_path / "no" / "ffmpeg.exe")`.

Tests (one per contract line; name, `req` IDs, then what it asserts):

| Test | `req` | Asserts |
|---|---|---|
| `test_a_run_delivers_its_exit_code_and_stdout` | `"A7"` | argv `[ffmpeg, "-hide_banner", "-version"]`; `ending is EXITED`, `exit_code == 0`, `outcome.succeeded`, `outcome.stdout.startswith(b"ffmpeg version")`, and `b"".join(chunks from the stdout signal) == outcome.stdout` |
| `test_a_failing_run_keeps_the_stderr_tail_as_utf8` | `"F12", "A7"` | argv `[ffmpeg, "-hide_banner", "-nostdin", "-i", str(tmp_path / "zażółć.mp4")]` (the file doesn't exist); `ending is EXITED`, `exit_code not in (None, 0)`, `not outcome.succeeded`, `"zażółć.mp4" in outcome.stderr`, `len(outcome.stderr.splitlines()) <= 20` |
| `test_a_missing_binary_fails_to_start_from_the_event_loop` | `"F13"` | after `start()`, the list is still `[]`; then exactly one outcome: `FAILED_TO_START`, `exit_code is None`, `outcome.stderr.strip()` not empty |
| `test_cancel_while_running` | `"F11", "A1"` | `long_run`; cancel on the first `stdout` chunk (connect a handler that calls `process.cancel()` once). One outcome, `CANCELLED`, `exit_code is None`, within `timeout=10_000` |
| `test_cancel_before_the_launch` | `"F11", "A1"` | `start()`, then `cancel()` at once; the list is still `[]` after `cancel()`. One outcome, `CANCELLED` |
| `test_cancel_without_start` | `"F11"` | missing binary, `cancel()` only, never `start()`. The list is `[]` right after; then one outcome, `CANCELLED` (**not** `FAILED_TO_START`, which proves nothing was launched) |
| `test_cancel_after_the_outcome_does_nothing` | `"F11"` | `-version` run; wait for the outcome, then `qtbot.wait(200)` (the object is deleted by then); `process.cancel()` twice raises nothing, and no second outcome arrives |
| `test_start_twice_raises` | `"F11"` | `start()`; a second `start()` raises `RuntimeError`; then `cancel()` and wait for the one outcome (cleanup) |
| `test_a_run_that_outlives_its_timeout_is_killed` | `"A9"` | `long_run`, `timeout_s=0.5`. One outcome, `TIMED_OUT`, `exit_code is None`, within `timeout=10_000` |
| `test_it_disposes_of_itself_after_the_outcome` | `"A7"` | parent `QObject()`; connect `process.destroyed` to a list; after the outcome, `qtbot.waitUntil(lambda: bool(destroyed), timeout=5_000)` |
| `test_the_parent_can_go_away_inside_a_finished_handler` | `"A7"` | the #13 scenario. See the code below. |

The #13 scenario. A parent whose last reference is a callback on the child's own signal must not cause a double delete:

```python
def test_the_parent_can_go_away_inside_a_finished_handler(qtbot, tools: media.Tools) -> None:
    holder = [QObject()]
    outcomes: list[Any] = []
    process = process_mod.FfmpegProcess([str(tools.ffmpeg), "-hide_banner", "-version"], holder[0])

    def on_finished(outcome: Any) -> None:
        outcomes.append(outcome)
        holder.clear()  # drops the parent's last reference while the child is reporting

    process.finished.connect(on_finished)
    process.start()
    qtbot.waitUntil(lambda: bool(outcomes), timeout=10_000)
    qtbot.wait(300)  # deferred deletes run here; a double delete aborts the interpreter
    assert outcomes[0].succeeded
```

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/integration/test_process.py` → errors or failures. `Ending` doesn't exist yet, so an `AttributeError` at import is expected.

### Step 2: Rewrite `FfmpegProcess` in `process.py`

- **Imports:** add `from enum import Enum`, add `QTimer` to the `PySide6.QtCore` import, and add `from clipper.core.ffmpeg.progress import StderrTail`.
- **Docstring:** replace the module docstring's first paragraph so it states the contract from "The new interface" in three or four lines. Keep the CREATE_NO_WINDOW/A8 sentence.
- **New types:** add `Ending` and `Outcome` exactly as in "The new interface", above the class.
- **The class:** replace `FfmpegProcess` with this shape. Keep the comments; they record why.

```python
class FfmpegProcess(QObject):
    """One run of an external program, from start to a single Outcome (see the module doc)."""

    stdout = Signal(bytes)  # chunks as they arrive, for live progress
    finished = Signal(object)  # Outcome, exactly once, always from the event loop

    def __init__(
        self, argv: Sequence[str], parent: QObject | None = None, *, timeout_s: float | None = None
    ) -> None:
        super().__init__(parent)
        self._argv = list(argv)
        self._timeout_ms = None if timeout_s is None else max(1, round(timeout_s * 1000))
        self._scheduled = False
        self._ending: Ending | None = None  # set by cancel() or the timeout, before the kill
        self._done = False
        self._stdout = bytearray()
        self._stderr = StderrTail()
        self._process = QProcess(self)
        self._process.readyReadStandardOutput.connect(self._read_stdout)
        self._process.readyReadStandardError.connect(self._read_stderr)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        # Child timers, not QTimer.singleShot: they die with this object, so a run
        # deleted with its parent never calls back into a dead object.
        self._launcher = QTimer(self)
        self._launcher.setSingleShot(True)
        self._launcher.timeout.connect(self._launch)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

    def start(self) -> None:
        """Launch from the event loop, so the outcome never arrives inside this call."""
        if self._scheduled:
            raise RuntimeError("this process was already started")
        self._scheduled = True
        self._launcher.start(0)

    def cancel(self) -> None:
        """Kill the program, or make sure it never launches. The outcome is CANCELLED."""
        if self._done or self._ending is not None:
            return
        self._ending = Ending.CANCELLED
        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
        elif not self._scheduled:
            self._scheduled = True
            self._launcher.start(0)  # report CANCELLED from the event loop

    def _launch(self) -> None:
        if self._ending is not None:  # cancelled before it ran
            self._finish(self._ending, None)
            return
        log.info("start: %s", self._argv)
        self._process.start(self._argv[0], self._argv[1:])  # pyright: ignore[reportUnknownMemberType]
        if self._timeout_ms is not None and not self._done:
            self._timer.start(self._timeout_ms)

    def _on_timeout(self) -> None:
        # Only a program that is still running timed out; one that has just exited is
        # reported normally.
        if self._ending is None and self._process.state() != QProcess.ProcessState.NotRunning:
            self._ending = Ending.TIMED_OUT
            self._process.kill()

    def _read_stdout(self) -> None:
        if data := self._process.readAllStandardOutput().data():
            chunk = bytes(data)
            self._stdout.extend(chunk)
            self.stdout.emit(chunk)

    def _read_stderr(self) -> None:
        if data := self._process.readAllStandardError().data():
            self._stderr.feed(bytes(data))

    def _on_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        self._read_stdout()
        self._read_stderr()
        # Not keyed on ExitStatus: on Windows Qt reports any negative exit code as a
        # crash, and FFmpeg's error codes (AVERROR) are negative.
        self._finish(self._ending or Ending.EXITED, exit_code)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        # Only a failed start skips `finished`; every other error is followed by it.
        if error == QProcess.ProcessError.FailedToStart:
            self._stderr.feed(self._process.errorString().encode())
            self._finish(self._ending or Ending.FAILED_TO_START, None)

    def _finish(self, ending: Ending, exit_code: int | None) -> None:
        if self._done:
            return
        self._done = True
        self._timer.stop()
        outcome = Outcome(
            ending, exit_code if ending is Ending.EXITED else None, bytes(self._stdout),
            self._stderr.text(),
        )
        log.info("%s %s: %s", ending.value, outcome.exit_code, self._argv[0])
        # Hand ourselves to the application first: a handler below may drop our parent.
        dispose_later(self)
        self.finished.emit(outcome)
```

- **Move `dispose_later`?** No. It's defined above the class, so the name is in scope. Leave it where it is.
- **Formatting:** run `ruff format` on the file if the `Outcome(...)` call is laid out differently. `ruff format --check .` must pass at the end.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/integration/test_process.py` → all 11 pass. (`pyright` fails until Step 5, because the owners still use the old interface. That is expected.)

### Step 3: `CutRunner` uses the new interface

In `runner.py`:
- **Imports:** remove `QTimer` from the `PySide6.QtCore` import, and replace the process import with `from clipper.core.ffmpeg.process import FfmpegProcess, Outcome`.
- **`_Run`:** add `self.setup_error = ""` with the comment `# why the run stopped before FFmpeg started`.
- **`start`:** keep the docstring's promise. The output folder is now made **synchronously** in `start()`. A failure doesn't report itself; it cancels the process, whose `CANCELLED` outcome arrives from the event loop and is reported as `FAILED`:

```python
    def start(self, job: CutJob) -> None:
        """Run ``job``. ``finished`` is always emitted later, never from inside start()."""
        if self._run is not None:
            raise RuntimeError("a cut is already running")
        process = FfmpegProcess(job.argv, self)
        run = self._run = _Run(job, process)
        process.stdout.connect(self._on_stdout)
        process.finished.connect(self._on_finished)
        try:
            job.final_output.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            run.setup_error = f"Cannot create the output folder: {exc}\n"
            process.cancel()  # its outcome arrives from the event loop and is reported as FAILED
            return
        process.start()
```

- **Delete `_launch`.**
- **`cancel`:** call `self._run.process.cancel()` instead of `.kill()`.
- **`_on_finished`:**

```python
    def _on_finished(self, outcome: Outcome) -> None:
        run = self._run
        if run is None:
            return
        run.stderr.feed((run.setup_error or outcome.stderr).encode())
        if run.cancelled:
            status = CutStatus.CANCELLED
        elif run.setup_error or not outcome.succeeded:
            status = CutStatus.FAILED
        else:
            status = CutStatus.SUCCEEDED
        self._finish(status, outcome.exit_code)
```

- **`_finish`:** delete the line `dispose_later(run.process)`. Nothing else changes in it.

`cancelled` beats `setup_error`, as it did before: the old `_launch` checked `cancelled` first.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/integration/test_runner.py` → all pass, file unchanged. Run `git diff --stat tests/integration/test_runner.py` → no output.

### Step 4: `FfprobeJob` uses the new interface

In `probe.py`:
- **Imports:**
  - change the process import to `from clipper.core.ffmpeg.process import Ending, FfmpegProcess, Outcome, dispose_later, run_sync`;
  - keep `QTimer`, because `Prober` and `KeyframeProber` still use `QTimer.singleShot`.
- **`FfprobeJob`:** replace the body. Keep the class docstring and both signals.

```python
    def __init__(
        self,
        argv: list[str],
        parse: Callable[[str], object],
        parent: QObject | None = None,
        *,
        timeout_s: float,
    ) -> None:
        super().__init__(parent)
        self._parse = parse
        self._process = FfmpegProcess(argv, self, timeout_s=timeout_s)
        self._process.finished.connect(self._on_finished)
        self._process.start()

    def cancel(self) -> None:
        """Stop the run; neither signal fires afterwards."""
        self._process.cancel()

    def _on_finished(self, outcome: Outcome) -> None:
        if outcome.ending is Ending.CANCELLED:
            return
        if outcome.ending is Ending.TIMED_OUT:
            self.failed.emit(ProbeError("ffprobe timed out", stderr=outcome.stderr))
            return
        if not outcome.succeeded:
            self.failed.emit(ProbeError("ffprobe failed", stderr=outcome.stderr))
            return
        try:
            result = self._parse(_decode(outcome.stdout))
        except ProbeError as exc:
            self.failed.emit(ProbeError(str(exc), stderr=outcome.stderr))
            return
        self.succeeded.emit(result)
```

- **Delete** `_start` and `_on_timeout`, and the `_stdout`, `_stderr`, `_cancelled`, `_timed_out` and `_timer` fields.
- **Leave everything from `class ProbeJob` down** as it is.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/integration/test_probe.py tests/integration/test_prober.py` → all pass (the POSIX-only fake-ffprobe test is skipped on Windows). Then `git diff --stat tests/integration/test_probe.py tests/integration/test_prober.py` → no output.

### Step 5: `ThumbnailService` uses the new interface, and the #15 test stops poking privates

In `thumbnails.py`:
- **Imports:**
  - remove `import weakref`;
  - change the process import to `from clipper.core.ffmpeg.process import FfmpegProcess, Outcome`;
  - keep `QTimer`, because `_deliver_later` uses it.
- **`cancel_all`:** call `process.cancel()` instead of `process.kill()`. Keep the `_stopping` bookkeeping: a cancelled process still counts against `max_processes` until its outcome arrives.
- **`_launch`:**

```python
    def _launch(self, request: _Request) -> None:
        process = FfmpegProcess(
            thumbnail_argv(self._ffmpeg, request.source, request.t, request.height),
            self,
            timeout_s=THUMBNAIL_TIMEOUT_S,
        )
        generation = self._generation

        def on_finished(outcome: Outcome) -> None:
            self._on_finished(request, process, outcome, generation)

        process.finished.connect(on_finished)
        self._running[request.key] = process
        self.processes_started += 1
        self.max_concurrent_seen = max(self.max_concurrent_seen, self._busy())
        process.start()
```

  The `weakref` isn't needed any more. The callback keeps the service alive only until the process deletes itself, and that always happens soon after its outcome, because the timeout bounds every run.
- **`_on_finished(self, request, process, outcome: Outcome, generation)`:**
  - delete `dispose_later(process)`;
  - use `outcome.stdout` in place of `bytes(output)`, and `outcome.succeeded` in place of `exit_code == 0`;
  - replace the final `self._pump_later()` with `self._pump()`. That's safe now: `start()` never reports back synchronously, so pumping can't recurse.
- **Delete `_pump_later`.**
- **Docstring:** in the class docstring, nothing changes.

In `tests/integration/test_thumbnails.py`, rewrite only `test_a_long_queue_fails_cleanly_when_ffmpeg_stops_starting` (lines 130–145). Keep its name, its `req("F18", "F13")` and the first sentence of its docstring. The missing binary is given up front, instead of poking `service._ffmpeg`:

```python
@pytest.mark.req("F18", "F13")
def test_a_long_queue_fails_cleanly_when_ffmpeg_stops_starting(
    qtbot, video, tmp_path: Path
) -> None:
    """Regression for #15: a failed start used to report back inside start(), and each
    queued tile launched the next one from there, until RecursionError."""
    service = thumbnails.ThumbnailService(tmp_path / "no" / "ffmpeg.exe", None, max_processes=1)
    got = collect(service)
    src = video("mp4")
    for i in range(2000):  # one launches, the rest queue behind it
        service.request(src, i / 1000, 32)
    qtbot.waitUntil(lambda: service.idle, timeout=30_000)
    assert service.processes_started == 2000
    assert got == []
```

(`tools` is no longer a parameter. `video` still needs FFmpeg to generate the source, and that's fine.)

**Verify**:
- `.venv/Scripts/python.exe -m pytest -q tests/integration/test_thumbnails.py` → all pass;
- `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → `0 errors`;
- `git grep -n "dispose_later\|weakref\|_pump_later\|error_string\|_timed_out" -- src/clipper/core/ffmpeg` → only `process.py` (the definition and its own call in `_finish`) and `probe.py` (`dispose_later(job)` in `Prober` and `KeyframeProber`, plus the import).

### Step 6: Document the contract in `TEST_PLAN.md`

`TEST_PLAN.md` §5.3 ("`clipper.core.cache` and `clipper.core.ffmpeg.*`") lists one bullet per module. Add a **`process`** bullet right before **`runner`**, in the same style (bold names, short sub-bullets). It states:
- `FfmpegProcess(argv, parent=None, *, timeout_s=None)` has the signals `stdout(bytes)` and `finished(Outcome)`, and the methods `start()` and `cancel()`.
- `Outcome(ending, exit_code, stdout, stderr)`: `Ending` is `EXITED`, `FAILED_TO_START`, `CANCELLED` or `TIMED_OUT`; `exit_code` is set only for `EXITED`; `stderr` is the last 20 lines, decoded as UTF-8.
- `finished` fires exactly once, always from the event loop, never inside `start()` or `cancel()`. `cancel()` works before, during and after a run. `start()` twice raises `RuntimeError`.
- After its outcome the object deletes itself; its parent can go away at any moment.
- `run_sync(argv, timeout_s=30) -> Completed` blocks, and is for the CLI and start-up checks only.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/test_traceability.py` → all pass.

### Step 7: Full gate and a stability loop

Run the five commands from "Commands you will need". Then run the lifecycle-sensitive files ten times. Earlier interpreter aborts in this area were intermittent: plan 015 saw 2 in 30 runs.

```bash
for i in $(seq 10); do
  .venv/Scripts/python.exe -m pytest -q -x tests/integration/test_process.py \
    tests/integration/test_prober.py tests/integration/test_thumbnails.py \
    tests/integration/test_runner.py || { echo "FAILED on run $i"; break; }
done
```

**Verify**:
- the gate: ruff clean, format clean, pyright `0 errors`;
- `pytest -q`: 0 failed and 0 errors. The passed count is the 461 baseline plus the 11 new tests: **472 passed, 5 skipped**, unless the baseline moved;
- the self-test: `self-test OK`;
- the loop: ten passing runs, and no `FAILED on run`, `Fatal Python error` or exit code 3.

## Test plan

- **New:** `tests/integration/test_process.py`, 11 tests, one per contract line (Step 1).
- **Rewritten:** `test_a_long_queue_fails_cleanly_when_ffmpeg_stops_starting` in `test_thumbnails.py`. It's the same regression, without the private attribute.
- **Unchanged and must pass:**
  - `test_runner.py`, `test_probe.py`, `test_prober.py`, and the rest of `test_thumbnails.py`;
  - `tests/ui/*`, which use fakes and never touch `FfmpegProcess`.

## Done criteria

ALL must hold:

- [ ] `.venv/Scripts/python.exe -m ruff check .` → `All checks passed!`
- [ ] `.venv/Scripts/python.exe -m ruff format --check .` → no file would be reformatted
- [ ] `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → `0 errors`
- [ ] `.venv/Scripts/python.exe -m pytest -q` → 0 failed, 0 errors; `tests/integration/test_process.py` has 11 passing tests
- [ ] `.venv/Scripts/python.exe -m clipper --self-test` → `self-test OK`
- [ ] The Step 7 loop: 10 of 10 runs pass
- [ ] `git diff --stat -- tests/integration/test_runner.py tests/integration/test_probe.py tests/integration/test_prober.py` → empty
- [ ] `git grep -n "QTimer.singleShot\|weakref\|_pump_later" -- src/clipper/core/ffmpeg/runner.py src/clipper/core/ffmpeg/thumbnails.py` → empty
- [ ] `git grep -n "service._ffmpeg" -- tests` → empty
- [ ] `git status --short` lists only files from the in-scope list
- [ ] `plans/README.md`: row 020 updated

## STOP conditions

Stop and report back (do not improvise) if:

- **Drift.** The drift check shows changes and the "Current state" excerpts no longer match.
- **An unchanged owner test fails, and the fix would mean editing that test.** The owners' contracts must not move. Report the test and the failure.
- **`cancel()` after the outcome raises `RuntimeError: Internal C++ object … already deleted`** (`test_cancel_after_the_outcome_does_nothing`). The plan assumes Python attributes such as `_done` stay readable on a deleted wrapper. If that's false, report it; don't add `shiboken6.isValid` checks on your own.
- **The `long_run` command finishes in under a few seconds**, so `-re` isn't honoured by this FFmpeg build and the cancel and timeout tests can't be trusted. Report the FFmpeg version.
- **The interpreter aborts** (`Fatal Python error`, exit code 3, a segfault) in any run, even once. Keep the full log and report it. Don't retry until it passes.
- **Any change appears to need an out-of-scope file**, especially `main_window.py`, `tests/support/fakes.py` or `selftest.py`.
- **Any step's verification fails twice** after a reasonable fix attempt.

## Maintenance notes

- **The new invariant for every future caller:** create `FfmpegProcess`, connect `finished`, call `start()`, and forget it. Never `dispose_later` it, never `deleteLater` it, never touch it after its outcome except to call `cancel()`. A new process owner (the cut queue, #1; the thumbnail rework, #5) gets timeout, cancel and disposal for free.
- **What a reviewer should check:**
  - the order in `_finish`: `dispose_later(self)` **before** `finished.emit`, which is the #13 guard;
  - every outcome is emitted from a `QTimer` or `QProcess` callback, never from `start()` or `cancel()`;
  - `CutRunner` maps `CANCELLED` + `setup_error` to `FAILED`, but a user's cancel to `CANCELLED`.
- **The ffprobe stack becomes the obvious next step:** `start_probe` and `start_keyframes` are pass-throughs, and `ProbeJob`/`KeyframeJob` only bind argv and parser. It's deliberately not part of this plan; see the follow-ups in #23.
- **One owner of the stale-result guard while a Source opens** is the other follow-up from #23. The guard is spread over `MainWindow._probe_token`, `KeyframeProber._generation`, `Session.set_keyframes` and `TimelineWidget`. This plan makes that easier, but doesn't start it.
- **A8 (console flash):** this plan doesn't change how the `QProcess` is created, so the scripted check (`scripts/check_console_flash.py`) needn't be re-run for this change alone.
