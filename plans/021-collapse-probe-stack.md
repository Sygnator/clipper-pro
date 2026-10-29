# Plan 021: The probers own their ffprobe runs, thumbnails keep one map of live runs, and cache keys are built in one place

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 1a89677..HEAD -- src/clipper/core/cache.py src/clipper/core/ffmpeg/process.py src/clipper/core/ffmpeg/probe.py src/clipper/core/ffmpeg/thumbnails.py tests/unit/test_cache.py tests/unit/test_thumbnails_pure.py tests/unit/test_probe_parsing.py tests/integration/test_probe.py tests/integration/test_prober.py TEST_PLAN.md`
> If an in-scope file changed since this plan was written, compare the
> "Current state" excerpts with the live code. A mismatch is a STOP condition.

## Status

- **Priority**: P2
- **Effort**: M
- **Risk**: MED (Qt object lifetimes in the probers and the thumbnail service; earlier bugs #13 and #15 came from this area)
- **Depends on**: plan 020 (DONE, merged in `1a89677`)
- **Category**: tech-debt (architecture)
- **Planned at**: commit `1a89677`, 2026-10-28
- **Issue**: #26

## Why this matters

Since plan 020, `FfmpegProcess` (`src/clipper/core/ffmpeg/process.py`) owns a whole run. The caller creates it, connects `finished`, calls `start()`, and gets exactly one `Outcome`, later, from the event loop. Then the process deletes itself. Three pieces of code still carry structure that existed only because the old process didn't do that:

1. **The ffprobe job layer** in `probe.py`. `FfprobeJob`, `ProbeJob`, `KeyframeJob`, `start_probe` and `start_keyframes` only turn an `Outcome` into a result or a `ProbeError`, and re-emit it as a signal. `FfprobeJob` is a `QObject`, so both probers must dispose of each job by hand (`dispose_later(job)`), the same dance that caused bug #13. And `KeyframeProber.cancel()` disposes of the job at once: the just-killed `FfmpegProcess` is its child, so it is destroyed before it can report, and `QProcess`'s destructor then waits for the process to exit on the UI thread.
2. **Two structures for live processes** in `ThumbnailService` (`_running` and `_stopping`), plus an identity check, where one map is enough.
3. **Cache keys built by each caller.** `cache.py` knows how to identify a file, but `KeyframeProber` and `ThumbnailService` each build keys their own way. The thumbnail key throws away the resolved path and normalises the unresolved one again, so two paths to one file give two thumbnail keys but one keyframe key.

After this plan: one pure function maps an ffprobe `Outcome` to a result; the probers own `FfmpegProcess` directly; the thumbnail service has one map; `cache.py` builds every derived-data key. Nothing changes for the user, except that the on-disk caches miss once (see Maintenance notes).

## The design (decided; implement exactly this)

### `cache.py`

```python
class FileIdentity(NamedTuple):
    """One version of a file: its resolved, case-normalised path, size and mtime."""

    path: str
    size: int
    mtime_ns: int


def file_identity(path: Path) -> FileIdentity | None:
    """The file's identity, or None if the file can't be read."""
    # same body as today, returning FileIdentity(...)


def derived_key(kind: str, identity: FileIdentity, *parts: object) -> str:
    """The cache key for ``kind`` data derived from one version of a file."""
    return digest(kind, *identity, *parts)
```

`digest` stays public and unchanged. After this plan no module under `src/clipper/core/ffmpeg` calls `digest` directly.

### `probe.py`

```python
def probe_result[T](outcome: Outcome, parse: Callable[[str], T]) -> T | ProbeError:
    """Turn a finished ffprobe run into ``parse``'s result, or the ProbeError to report.

    Every error carries ffprobe's stderr tail as details (A9). A cancelled run gives
    "ffprobe failed" too; callers that cancel drop that outcome themselves.
    """
    if outcome.ending is Ending.TIMED_OUT:
        return ProbeError("ffprobe timed out", stderr=outcome.stderr)
    if not outcome.succeeded:
        return ProbeError("ffprobe failed", stderr=outcome.stderr)
    try:
        return parse(_decode(outcome.stdout))
    except ProbeError as exc:
        return ProbeError(str(exc), stderr=outcome.stderr)
```

- `Prober(ffprobe, parent=None, *, timeout_s=PROBE_TIMEOUT_S)` and `KeyframeProber(ffprobe, cache_dir=None, parent=None, *, timeout_s=KEYFRAMES_TIMEOUT_S)` gain a keyword-only `timeout_s`. Positional arguments don't change, so `main.py` keeps working untouched.
- Each call creates `FfmpegProcess(argv, self, timeout_s=self._timeout_s)`, connects `finished` to a nested `def`, and calls `start()`. **There is no set of jobs and no `dispose_later`.** The process is a Qt child of the prober until it reports, and then it hands itself to the application and deletes itself. This was checked while planning: 20 processes created with only a Qt parent and no Python reference, followed by `gc.collect()`, all delivered their outcome.
- `KeyframeProber` keeps `_generation` and its `later()` helper. It holds `_process: FfmpegProcess | None` for `cancel()`. `cancel()` bumps the generation, calls `self._process.cancel()` and clears `_process`. The cancelled process still delivers its `CANCELLED` outcome later; the handler sees a stale generation and returns. Nothing is destroyed early, so nothing waits in a destructor.
- Deleted: `FfprobeJob`, `ProbeJob`, `KeyframeJob`, `start_probe`, `start_keyframes`.

### `process.py`

`dispose_later` is then used only by `FfmpegProcess._finish`. Rename it to `_dispose_later` and say "process" instead of "process or job" in its docstring. Nothing else changes in `process.py`.

### `thumbnails.py`

- `cache_key(identity: FileIdentity, t: float, height: int) -> str` returns `derived_key("thumbnail", identity, round(t * 1000), height)`.
- `_running` and `_stopping` become one map:

  ```python
  self._live: dict[FfmpegProcess, tuple[_Request, int]] = {}  # each launched run and its generation, until its outcome
  ```

  - The busy count is `len(self._live)`. `_busy()` goes.
  - `cancel_all()` calls `cancel()` on every key of `_live`. Iterating is safe, because `cancel()` never emits synchronously.
  - A tile counts as "in flight" only when an entry has the same key **and the current generation**. A run cancelled by `cancel_all` must not block a new request for the same tile (`test_a_tile_can_be_requested_again_right_after_cancel_all`).
  - `_on_finished(process, outcome)` takes two parameters and starts with `request, generation = self._live.pop(process)`.
- The public interface doesn't change: `request`, `cancel_pending`, `cancel_all`, `thumbnail_ready`, `idle`, `processes_started`, `max_concurrent_seen`.

## Current state

### `src/clipper/core/cache.py` (83 lines), lines 16–27

```python
def digest(*parts: object) -> str:
    """A stable hex key for ``parts``; safe to use as a file name."""
    return hashlib.sha256(repr(parts).encode("utf-8")).hexdigest()[:32]


def file_identity(path: Path) -> tuple[str, int, int] | None:
    """(normalised path, size, mtime in ns), or None if the file can't be read."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return os.path.normcase(str(path.resolve())), stat.st_size, stat.st_mtime_ns
```

The imports are `contextlib`, `hashlib`, `os` and `from pathlib import Path`. You will add `from typing import NamedTuple`.

### `src/clipper/core/ffmpeg/process.py` (184 lines)

- Lines 46–55: `def dispose_later(obj: QObject) -> None:` with the docstring "Delete a finished process or job later, owned by the application, not its parent. …"
- Line 159, inside `_finish`: `dispose_later(self)` followed by `self.finished.emit(outcome)`. This order is the #13 guard. Keep it.

### `src/clipper/core/ffmpeg/probe.py` (377 lines)

- Line 11: `from PySide6.QtCore import QObject, QTimer, Signal`
- Line 13: `from clipper.core.cache import DiskCache, digest, file_identity`
- Line 14: `from clipper.core.ffmpeg.process import Ending, FfmpegProcess, Outcome, dispose_later, run_sync`
- Line 137: the docstring of `probe_sync` says ``"""Blocking probe for the CLI. The UI uses ``start_probe``."""``
- Lines 157–253: `FfprobeJob` (with `succeeded`/`failed` signals and `_on_finished(outcome)`), `ProbeJob`, `KeyframeJob`, `start_probe`, `start_keyframes`.
- Lines 256–293, `Prober`:

```python
class Prober(QObject):
    """The ``prober(path, on_success, on_failure)`` callable MainWindow expects.

    Keeps each ProbeJob alive until it reports, then releases it.
    """

    def __init__(self, ffprobe: Path | None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._ffprobe = ffprobe
        self._jobs: set[ProbeJob] = set()

    def __call__(
        self,
        source: Path,
        on_success: Callable[[MediaInfo], None],
        on_failure: Callable[[ProbeError], None],
    ) -> None:
        if self._ffprobe is None:
            error = ProbeError("ffprobe was not found")
            QTimer.singleShot(0, lambda: on_failure(error))  # pyright: ignore[reportUnknownMemberType]
            return
        job = start_probe(self._ffprobe, source, self)
        self._jobs.add(job)

        def release() -> None:
            self._jobs.discard(job)
            dispose_later(job)

        def succeeded(media: MediaInfo) -> None:
            release()
            on_success(media)

        def failed(error: ProbeError) -> None:
            release()
            on_failure(error)

        job.succeeded.connect(succeeded)
        job.failed.connect(failed)
```

- Lines 296–370, `KeyframeProber`. The parts that change:

```python
    def __init__(
        self, ffprobe: Path | None, cache_dir: Path | None = None, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._ffprobe = ffprobe
        self._cache = DiskCache(cache_dir) if cache_dir is not None else None
        self._job: KeyframeJob | None = None
        self._generation = 0
        self.scans_started = 0
    # … __call__: self.cancel(); generation = self._generation; def later(...); the
    #   "ffprobe was not found" branch; the cache lookup — all unchanged …
        identity = file_identity(source)
        key = digest("keyframes", identity) if identity is not None else None
    # …
        job = start_keyframes(self._ffprobe, source, self)
        self._job = job
        self.scans_started += 1

        def succeeded(keyframes: tuple[float, ...]) -> None:
            self._release(job)
            if self._cache is not None and key is not None:
                self._cache.write(key, ".txt", "\n".join(map(repr, keyframes)).encode())
            on_success(keyframes)

        def failed(error: ProbeError) -> None:
            self._release(job)
            on_failure(error)

        job.succeeded.connect(succeeded)
        job.failed.connect(failed)

    def cancel(self) -> None:
        """Forget the current request; its callbacks will not run."""
        self._generation += 1
        if self._job is not None:
            self._job.cancel()
            self._release(self._job)

    def _release(self, job: KeyframeJob) -> None:
        if self._job is job:
            self._job = None
        dispose_later(job)
```

### `src/clipper/core/ffmpeg/thumbnails.py` (191 lines)

- Line 10: `import os`. It is used only by `cache_key`, so it goes.
- Line 18: `from clipper.core.cache import DiskCache, digest, file_identity`
- Lines 35–39:

```python
def cache_key(source: Path, size: int, mtime_ns: int, t: float, height: int) -> str:
    """Identifies one tile of one version of a file. Times are compared to the millisecond."""
    return digest(
        "thumbnail", os.path.normcase(str(source)), size, mtime_ns, round(t * 1000), height
    )
```

- Lines 72–73 and 76 in `__init__`:

```python
        self._running: dict[str, FfmpegProcess] = {}
        self._stopping: set[FfmpegProcess] = set()  # killed by cancel_all, not yet exited
        …
        self._identities: dict[Path, tuple[str, int, int] | None] = {}
```

- `idle` (around line 81) returns `not self._pending and self._busy() == 0`.
- Lines 87–96 in `request`:

```python
        if source not in self._identities:
            self._identities[source] = file_identity(source)
        identity = self._identities[source]
        if identity is None:
            return
        _, size, mtime_ns = identity
        key = cache_key(source, size, mtime_ns, t, height)
        if key in self._failed or key in self._running or key in self._pending:
            return
```

- Lines 108–116, `cancel_all`:

```python
    def cancel_all(self) -> None:
        """Forget queued requests and stop the running ones; nothing more is delivered."""
        self._generation += 1
        self._pending.clear()
        self._identities.clear()
        for process in self._running.values():
            self._stopping.add(process)
            process.cancel()
        self._running.clear()
```

- Lines 147–191: `_pump`, `_busy`, `_launch`, `_on_finished`:

```python
    def _pump(self) -> None:
        while self._pending and self._busy() < self._max_processes:
            _, request = self._pending.popitem(last=False)
            self._launch(request)

    def _busy(self) -> int:
        return len(self._running) + len(self._stopping)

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

    def _on_finished(
        self,
        request: _Request,
        process: FfmpegProcess,
        outcome: Outcome,
        generation: int,
    ) -> None:
        if self._running.get(request.key) is process:
            del self._running[request.key]
        self._stopping.discard(process)
        if generation == self._generation:
            image = QImage.fromData(outcome.stdout) if outcome.succeeded else QImage()
            if image.isNull():
                self._failed.add(request.key)
            else:
                self._remember(request.key, image)
                if self._disk is not None:
                    self._disk.write(request.key, ".png", outcome.stdout)
                self.thumbnail_ready.emit(request.t, image)
        self._pump()
```

`_deliver_later` (around line 137) uses `QTimer.singleShot` on purpose, for cache hits. Leave it alone.

### Who uses what (checked with `git grep` at `1a89677`)

- `dispose_later`: only `process.py` and `probe.py`. No test imports it.
- `start_probe`, `start_keyframes`, `ProbeJob`, `KeyframeJob`, `FfprobeJob`: only `probe.py`, `tests/integration/test_probe.py` (lines 56–151) and `TEST_PLAN.md` §5.3.
- `thumbnails.cache_key`: `thumbnails.py`, `tests/unit/test_thumbnails_pure.py:27-39` and `TEST_PLAN.md` §5.3.
- `src/clipper/main.py:235` calls `Prober(tools.ffprobe if tools else None, app)`, and `main.py:238` calls `KeyframeProber(tools.ffprobe, dirs.cache_dir / "keyframes", app)`. Both keep working because `timeout_s` is keyword-only.
- `MainWindow` and `tests/support/fakes.py` use only the `prober(path, on_success, on_failure)` and `keyframer(...)` callables. They don't change.

### Tests that exist today

- `tests/integration/test_probe.py`: sync probe tests (lines 17–53 and 122–131) **stay**. Lines 56–119 and 134–151 test the job layer and **move** (Step 4):
  - `test_start_probe_is_asynchronous` → already covered by `test_prober.py::ask`, which asserts nothing arrives synchronously. Delete.
  - `test_start_probe_reports_failure_by_signal` → covered by `test_prober_reports_a_broken_file`. Delete.
  - `test_start_probe_with_missing_binary_fails_by_signal` → new prober test.
  - `test_start_probe_times_out` (POSIX only, fake ffprobe) → new prober test.
  - `test_start_probe_kills_a_probe_that_outlives_its_timeout` → new prober test.
  - `test_keyframe_job_is_asynchronous_and_cancellable` → its first half is covered by `test_keyframe_prober_scans_in_the_background_then_uses_the_cache`; its cancel half becomes a new keyframe prober test.
- `tests/integration/test_prober.py`: its `ask(qtbot, prober, path)` helper asserts that nothing arrives synchronously, then waits for one answer. Use it in the new tests. **The existing tests in this file must pass unchanged.**
- `tests/integration/test_thumbnails.py` and `tests/integration/test_process.py`: **must pass unchanged.** In particular `test_a_tile_can_be_requested_again_right_after_cancel_all`, `test_concurrency_is_bounded`, `test_a_long_queue_fails_cleanly_when_ffmpeg_stops_starting` and `test_a_service_dropped_right_after_delivery_is_freed_cleanly`.
- `tests/unit/test_cache.py:53-60` (`test_file_identity_follows_size_and_mtime`) uses `first[1] == 4`. That still works with a NamedTuple; leave the test as it is.
- `tests/unit/test_thumbnails_pure.py:27-39` (`test_cache_key_is_stable_and_sensitive_to_every_input`) is rewritten for the new signature (Step 2).

### Conventions

- `src/clipper/core` is pyright **strict** (`[tool.pyright] strict = ["src/clipper/core"]`).
  - Annotate nested callbacks with a `def`, as `thumbnails.py` does, not with a lambda.
  - Generic functions use PEP 695 syntax; see `def named[W: QWidget](widget: W, name: str) -> W:` in `src/clipper/ui/main_window.py:116`. Python is 3.12.
  - Keep the existing `# pyright: ignore[reportUnknownMemberType]` comments on `QTimer.singleShot`.
- `core` may import only `PySide6.QtCore` (`tests/unit/test_architecture.py`).
- Docstrings and comments are short and plain, in English, and explain *why*. Match the tone of `process.py`.
- Tests: each test carries `@pytest.mark.req(...)` with requirement IDs from `TEST_PLAN.md` §6 (copy the IDs the moved test had). Modules are loaded with `require("clipper.core.ffmpeg.probe", phase=N)`. Keyframe tests also carry `@pytest.mark.phase(3)`.
- Line endings: the working copy uses CRLF (`core.autocrlf`). Use an editor that keeps them. `git diff` must not show whole-file changes.
- Lines are at most 100 characters (ruff `E501`). The code in this plan is the target shape, not formatted output. After each step, run `.venv/Scripts/python.exe -m ruff format <the files you changed>`, and move a trailing comment onto its own line if it's still too long.

## Commands you will need

There is no `uv` on the owner's machine. Run everything through the venv, from the repository root:

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `.venv/Scripts/python.exe -m ruff check .` | `All checks passed!` |
| Format | `.venv/Scripts/python.exe -m ruff format --check .` | `… files already formatted` |
| Types | `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | `0 errors` |
| Some files | `.venv/Scripts/python.exe -m pytest -q tests/unit/test_cache.py tests/unit/test_thumbnails_pure.py` | all pass |
| Suite | `.venv/Scripts/python.exe -m pytest -q` | 0 failed, 0 errors |
| Self-test | `.venv/Scripts/python.exe -m clipper --self-test` | ends with `self-test OK` |

Baseline at `1a89677`: `pytest -q` → 472 passed, 5 skipped. Run it once before Step 1 and write down your own numbers. If they differ, use yours as the baseline.

## Scope

**In scope** (the only files you should modify):
- `src/clipper/core/cache.py`
- `src/clipper/core/ffmpeg/process.py` (only the `dispose_later` rename)
- `src/clipper/core/ffmpeg/probe.py`
- `src/clipper/core/ffmpeg/thumbnails.py`
- `tests/unit/test_cache.py`
- `tests/unit/test_thumbnails_pure.py`
- `tests/unit/test_probe_parsing.py`
- `tests/integration/test_probe.py`
- `tests/integration/test_prober.py`
- `TEST_PLAN.md` (§5.3 only)
- `plans/README.md` (your status row)

**Out of scope** (do NOT touch, even though they look related):
- `src/clipper/main.py`. The constructors stay compatible. Pruning the keyframe cache is a separate decision for the owner.
- `src/clipper/ui/*` and `tests/support/fakes.py`. The `prober`/`keyframer` callables don't change. Moving the stale-result guard out of `MainWindow` is issue #27.
- `src/clipper/core/ffmpeg/runner.py`, `tests/integration/test_runner.py`, `tests/integration/test_process.py`, `tests/integration/test_thumbnails.py`.
- `ThumbnailService._deliver_later` and its `QTimer.singleShot`.
- Any change to `FfmpegProcess`'s behaviour.

## Git workflow

- Branch: `chore/26-collapse-probe-stack`. The owner creates it and commits this plan on it before execution.
- **Do not commit, push or open a PR.** The repository owner makes GPG-signed commits. Leave the changes in the working tree, or in your worktree if you were dispatched into one.
- For reference, commit subjects are imperative, plain English, with no prefix: "Let FfmpegProcess own a run from start to one Outcome".

## Steps

### Step 1: `cache.py` builds derived-data keys

In `src/clipper/core/cache.py`:
- add `from typing import NamedTuple`;
- add the `FileIdentity` NamedTuple from "The design", just above `file_identity`;
- change `file_identity` to return `FileIdentity(os.path.normcase(str(path.resolve())), stat.st_size, stat.st_mtime_ns)`, annotated `-> FileIdentity | None`, with the docstring "The file's identity, or None if the file can't be read.";
- add `derived_key` from "The design" just below `file_identity`.

In `tests/unit/test_cache.py`, add two tests after `test_file_identity_follows_size_and_mtime`, both with `@pytest.mark.req("F18")`:

```python
@pytest.mark.req("F18")
def test_file_identity_is_the_same_for_two_paths_to_one_file(tmp_path: Path) -> None:
    video = tmp_path / "film.mp4"
    video.write_bytes(b"1234")
    (tmp_path / "sub").mkdir()
    assert cache.file_identity(tmp_path / "sub" / ".." / "film.mp4") == cache.file_identity(video)


@pytest.mark.req("F18")
def test_derived_key_is_stable_and_sensitive_to_every_input() -> None:
    identity = cache.FileIdentity("a.mp4", 1, 2)
    key = cache.derived_key("thumbnail", identity, 5000, 72)
    assert key == cache.derived_key("thumbnail", identity, 5000, 72)
    assert key.isalnum() and len(key) == 32
    others = [
        cache.derived_key("keyframes", identity, 5000, 72),
        cache.derived_key("thumbnail", identity._replace(path="b.mp4"), 5000, 72),
        cache.derived_key("thumbnail", identity._replace(size=3), 5000, 72),
        cache.derived_key("thumbnail", identity._replace(mtime_ns=3), 5000, 72),
        cache.derived_key("thumbnail", identity, 5001, 72),
        cache.derived_key("thumbnail", identity, 5000, 96),
    ]
    assert key not in others
```

**Verify**:
- `.venv/Scripts/python.exe -m pytest -q tests/unit/test_cache.py` → all pass, including the 2 new tests;
- `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → `0 errors`. `thumbnails.py` still unpacks the identity as a tuple, which a NamedTuple allows.

### Step 2: Thumbnails and keyframes use `derived_key`

In `src/clipper/core/ffmpeg/thumbnails.py`:
- remove `import os`;
- change the import to `from clipper.core.cache import DiskCache, FileIdentity, derived_key, file_identity`;
- replace `cache_key` with:

  ```python
  def cache_key(identity: FileIdentity, t: float, height: int) -> str:
      """Identifies one tile of one version of a file. Times are compared to the millisecond."""
      return derived_key("thumbnail", identity, round(t * 1000), height)
  ```

- annotate `self._identities: dict[Path, FileIdentity | None] = {}`;
- in `request`, delete the line `_, size, mtime_ns = identity` and compute `key = cache_key(identity, t, height)`.

In `src/clipper/core/ffmpeg/probe.py`:
- change the cache import to `from clipper.core.cache import DiskCache, derived_key, file_identity`;
- in `KeyframeProber.__call__`: `key = derived_key("keyframes", identity) if identity is not None else None`.

In `tests/unit/test_thumbnails_pure.py`, replace `test_cache_key_is_stable_and_sensitive_to_every_input` with:

```python
@pytest.mark.req("F18")
def test_cache_key_is_stable_and_sensitive_to_every_input(tmp_path: Path) -> None:
    identity = FileIdentity(str(tmp_path / "a.mp4"), 1000, 123)
    key = thumbnails.cache_key(identity, 5.0, 72)
    assert key == thumbnails.cache_key(identity, 5.0, 72)
    assert key == thumbnails.cache_key(identity, 5.0001, 72)  # compared to the millisecond
    assert key.isalnum() and len(key) >= 16  # safe as a file name
    others = [
        thumbnails.cache_key(identity._replace(path=str(tmp_path / "b.mp4")), 5.0, 72),
        thumbnails.cache_key(identity._replace(size=1001), 5.0, 72),
        thumbnails.cache_key(identity._replace(mtime_ns=124), 5.0, 72),
        thumbnails.cache_key(identity, 5.04, 72),
        thumbnails.cache_key(identity, 5.0, 96),
    ]
    assert key not in others
```

and import `FileIdentity` at the top of that file, following the file's existing `require` style:

```python
cache = require("clipper.core.cache", phase=3)
FileIdentity = cache.FileIdentity
```

**Verify**:
- `git grep -n "digest(" -- src/clipper/core/ffmpeg` → empty;
- `.venv/Scripts/python.exe -m pytest -q tests/unit/test_cache.py tests/unit/test_thumbnails_pure.py tests/integration/test_thumbnails.py tests/integration/test_prober.py` → all pass;
- pyright → `0 errors`.

### Step 3: Add `probe_result`, with unit tests

In `src/clipper/core/ffmpeg/probe.py`, add `probe_result` from "The design" in the "running" section, right after `_decode`. Keep everything else for now; the code still compiles with both paths present.

In `tests/unit/test_probe_parsing.py`, add at the end (keep the file's existing imports; add `process = require("clipper.core.ffmpeg.process", phase=1)` next to the existing `probe = require(...)` line):

```python
def outcome(ending: str, exit_code: int | None, stdout: bytes, stderr: str = "") -> object:
    return process.Outcome(process.Ending[ending], exit_code, stdout, stderr)


@pytest.mark.req("F4", "A9")
def test_probe_result_parses_a_successful_run() -> None:
    done = outcome("EXITED", 0, b"0.000000,K_\n2.000000,K_\n1.000000,__\n")
    assert probe.probe_result(done, probe.parse_keyframes_csv) == (0.0, 2.0)


@pytest.mark.req("F4", "A9")
@pytest.mark.parametrize(
    ("ending", "exit_code", "message"),
    [
        ("EXITED", 1, "ffprobe failed"),
        ("FAILED_TO_START", None, "ffprobe failed"),
        ("TIMED_OUT", None, "ffprobe timed out"),
        ("CANCELLED", None, "ffprobe failed"),
    ],
)
def test_probe_result_reports_a_failed_run_with_its_stderr(
    ending: str, exit_code: int | None, message: str
) -> None:
    result = probe.probe_result(outcome(ending, exit_code, b"", "zażółć: No such file"), str)
    assert isinstance(result, ProbeError)
    assert str(result) == message
    assert result.stderr == "zażółć: No such file"


@pytest.mark.req("F4", "A9")
def test_probe_result_keeps_the_parser_message_and_adds_stderr() -> None:
    result = probe.probe_result(outcome("EXITED", 0, b"not json", "a warning"), probe.parse_probe_json)
    assert isinstance(result, ProbeError)
    assert "not JSON" in str(result)
    assert result.stderr == "a warning"
```

If pyright complains about `object` as the return type of the `outcome` helper, annotate it with `Any` from `typing` instead. Tests are not in the strict set.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_probe_parsing.py` → all pass, including 6 new test cases (1 + 4 parametrised + 1).

### Step 4: The probers own `FfmpegProcess`; delete the job layer

**4a. Move the job-layer tests to `tests/integration/test_prober.py` first.** Add `import sys` to its imports, then append these tests:

```python
@pytest.mark.req("A9", "F13")
def test_prober_with_a_missing_binary_fails_asynchronously(qtbot, video, tmp_path: Path) -> None:
    ok, failed = ask(qtbot, probe.Prober(tmp_path / "nope" / "ffprobe.exe"), video("mp4"))
    qtbot.wait(100)  # catch a second answer
    assert ok == []
    assert len(failed) == 1 and isinstance(failed[0], probe.ProbeError)


@pytest.mark.req("A9")
@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell script as a fake ffprobe")
def test_prober_times_out(qtbot, tmp_path: Path) -> None:
    fake = tmp_path / "ffprobe"
    fake.write_text("#!/bin/sh\nexec sleep 30\n")  # exec: the kill reaches sleep itself
    fake.chmod(0o755)
    ok, failed = ask(qtbot, probe.Prober(fake, timeout_s=0.5), tmp_path / "x.mp4")
    qtbot.wait(100)  # catch a second answer
    assert ok == []
    assert len(failed) == 1
    assert "timed out" in str(failed[0])


@pytest.mark.req("A9")
def test_prober_kills_a_probe_that_outlives_its_timeout(qtbot, tools: media.Tools, video) -> None:
    """Runs everywhere: a real ffprobe can't answer within 1 ms of being started."""
    ok, failed = ask(qtbot, probe.Prober(tools.ffprobe, timeout_s=0.001), video("mp4"))
    qtbot.wait(100)  # catch a second answer
    assert ok == []
    assert len(failed) == 1
    assert "timed out" in str(failed[0])
```

and, after the keyframe tests:

```python
@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_a_cancelled_keyframe_scan_stays_silent_and_the_next_one_works(
    qtbot, tools: media.Tools, video
) -> None:
    prober = probe.KeyframeProber(tools.ffprobe)
    answers: list[Any] = []
    prober(video("webm"), answers.append, answers.append)
    prober.cancel()
    qtbot.wait(1_000)
    assert answers == []
    ok, failed = ask(qtbot, prober, video("webm"))
    assert failed == []
    assert list(ok[0]) == pytest.approx([0.0, 2.0, 4.0, 6.0, 8.0], abs=0.002)


@pytest.mark.phase(3)
@pytest.mark.req("F18", "A9")
def test_keyframe_prober_times_out(qtbot, tools: media.Tools, video) -> None:
    ok, failed = ask(qtbot, probe.KeyframeProber(tools.ffprobe, timeout_s=0.001), video("mp4"))
    assert ok == []
    assert "timed out" in str(failed[0])
```

The three timeout tests fail now, because the probers don't accept `timeout_s` yet. The other two already pass, and must keep passing after 4b.

**4b. Rewrite `Prober` and `KeyframeProber`** in `probe.py` as described in "The design". Target shapes:

```python
class Prober(QObject):
    """The ``prober(path, on_success, on_failure)`` callable MainWindow expects.

    Each probe is an FfmpegProcess owned by this object until it reports; after that
    the process deletes itself.
    """

    def __init__(
        self,
        ffprobe: Path | None,
        parent: QObject | None = None,
        *,
        timeout_s: float = PROBE_TIMEOUT_S,
    ) -> None:
        super().__init__(parent)
        self._ffprobe = ffprobe
        self._timeout_s = timeout_s

    def __call__(
        self,
        source: Path,
        on_success: Callable[[MediaInfo], None],
        on_failure: Callable[[ProbeError], None],
    ) -> None:
        if self._ffprobe is None:
            error = ProbeError("ffprobe was not found")
            QTimer.singleShot(0, lambda: on_failure(error))  # pyright: ignore[reportUnknownMemberType]
            return
        process = FfmpegProcess(probe_argv(self._ffprobe, source), self, timeout_s=self._timeout_s)

        def finished(outcome: Outcome) -> None:
            result = probe_result(outcome, parse_probe_json)
            if isinstance(result, ProbeError):
                on_failure(result)
            else:
                on_success(result)

        process.finished.connect(finished)
        process.start()
```

`KeyframeProber`:
- `__init__` gains `*, timeout_s: float = KEYFRAMES_TIMEOUT_S` after `parent`, stores `self._timeout_s`, and replaces `self._job: KeyframeJob | None = None` with `self._process: FfmpegProcess | None = None`. Update its docstring if it mentions jobs (it doesn't today; leave it).
- In `__call__`, everything up to and including the cache lookup stays. Replace the part from `job = start_keyframes(...)` to the end of the method with:

  ```python
          process = FfmpegProcess(
              keyframes_argv(self._ffprobe, source), self, timeout_s=self._timeout_s
          )
          self._process = process
          self.scans_started += 1

          def finished(outcome: Outcome) -> None:
              if generation != self._generation:
                  return  # cancelled, or replaced by a newer request
              self._process = None
              result = probe_result(outcome, parse_keyframes_csv)
              if isinstance(result, ProbeError):
                  on_failure(result)
                  return
              if self._cache is not None and key is not None:
                  self._cache.write(key, ".txt", "\n".join(map(repr, result)).encode())
              on_success(result)

          process.finished.connect(finished)
          process.start()
  ```

- Replace `cancel` and delete `_release`:

  ```python
      def cancel(self) -> None:
          """Forget the current request; its callbacks will not run. A running scan is killed."""
          self._generation += 1
          if self._process is not None:
              self._process.cancel()
              self._process = None
  ```

**4c. Delete the job layer.** Delete `FfprobeJob`, `ProbeJob`, `KeyframeJob`, `start_probe` and `start_keyframes` from `probe.py`. Fix the imports:
- `from PySide6.QtCore import QObject, QTimer` (no `Signal`);
- `from clipper.core.ffmpeg.process import Ending, FfmpegProcess, Outcome, run_sync` (no `dispose_later`).

Change the `probe_sync` docstring to ``"""Blocking probe for the CLI. The UI uses ``Prober``."""``.

**4d. Delete the moved tests** from `tests/integration/test_probe.py`: the six tests listed under "Tests that exist today" (`test_start_probe_is_asynchronous`, `test_start_probe_reports_failure_by_signal`, `test_start_probe_with_missing_binary_fails_by_signal`, `test_start_probe_times_out`, `test_start_probe_kills_a_probe_that_outlives_its_timeout`, `test_keyframe_job_is_asynchronous_and_cancellable`). Remove `import sys` if nothing else in the file uses it.

**4e. Make `dispose_later` private** in `process.py`: rename the function to `_dispose_later`, rename its one call in `_finish`, and change "a finished process or job" to "a finished process" in its docstring. Keep the order in `_finish`: `_dispose_later(self)`, then `self.finished.emit(outcome)`.

**Verify**:
- `git grep -n "dispose_later\|FfprobeJob\|ProbeJob\|KeyframeJob\|start_probe\|start_keyframes" -- src tests` → only `_dispose_later` in `src/clipper/core/ffmpeg/process.py` (2 lines: the definition and the call);
- `.venv/Scripts/python.exe -m pytest -q tests/integration/test_probe.py tests/integration/test_prober.py tests/integration/test_process.py tests/unit/test_probe_parsing.py` → all pass (`test_prober_times_out` is skipped on Windows);
- pyright → `0 errors`; ruff → clean.

### Step 5: `ThumbnailService` keeps one map of live runs

In `src/clipper/core/ffmpeg/thumbnails.py`:

1. In `__init__`, replace the `_running` and `_stopping` lines with:

   ```python
           self._live: dict[FfmpegProcess, tuple[_Request, int]] = {}  # each run and its generation, until its outcome
   ```

   If the line is too long for ruff, put the comment on the line above.

2. `idle` returns `not self._pending and not self._live`.

3. In `request`, replace `key in self._running` with `self._in_flight(key)`, and add this method in the "processes" section:

   ```python
       def _in_flight(self, key: str) -> bool:
           """A current run is making this tile. Runs stopped by cancel_all don't count."""
           return any(
               request.key == key and generation == self._generation
               for request, generation in self._live.values()
           )
   ```

4. `cancel_all` becomes:

   ```python
       def cancel_all(self) -> None:
           """Forget queued requests and stop the running ones; nothing more is delivered."""
           self._generation += 1
           self._pending.clear()
           self._identities.clear()
           for process in self._live:
               process.cancel()  # its outcome arrives later and is dropped as stale
   ```

5. `_pump` compares `len(self._live) < self._max_processes`. Delete `_busy`.

6. `_launch` and `_on_finished`:

   ```python
       def _launch(self, request: _Request) -> None:
           process = FfmpegProcess(
               thumbnail_argv(self._ffmpeg, request.source, request.t, request.height),
               self,
               timeout_s=THUMBNAIL_TIMEOUT_S,
           )

           def on_finished(outcome: Outcome) -> None:
               self._on_finished(process, outcome)

           process.finished.connect(on_finished)
           self._live[process] = (request, self._generation)
           self.processes_started += 1
           self.max_concurrent_seen = max(self.max_concurrent_seen, len(self._live))
           process.start()

       def _on_finished(self, process: FfmpegProcess, outcome: Outcome) -> None:
           request, generation = self._live.pop(process)
           if generation == self._generation:
               image = QImage.fromData(outcome.stdout) if outcome.succeeded else QImage()
               if image.isNull():
                   self._failed.add(request.key)
               else:
                   self._remember(request.key, image)
                   if self._disk is not None:
                       self._disk.write(request.key, ".png", outcome.stdout)
                   self.thumbnail_ready.emit(request.t, image)
           self._pump()
   ```

**Verify**:
- `git grep -n "_running\|_stopping\|_busy" -- src/clipper/core/ffmpeg/thumbnails.py` → empty;
- `git diff --stat -- tests/integration/test_thumbnails.py` → empty;
- `.venv/Scripts/python.exe -m pytest -q tests/integration/test_thumbnails.py tests/unit/test_thumbnails_pure.py` → all pass;
- pyright → `0 errors`.

### Step 6: Document the contract in `TEST_PLAN.md` §5.3

Edit only §5.3 ("`clipper.core.cache` and `clipper.core.ffmpeg.*`"):

- **`cache`**: replace the `file_identity` bullet with these two bullets:
  - `**`file_identity(path) -> FileIdentity | None`:** `FileIdentity(path, size, mtime_ns)` is a NamedTuple. `path` is resolved and case-normalised, so two paths to one file give one identity.`
  - `**`derived_key(kind, identity, *parts) -> str`:** the cache key for data derived from one version of a file (keyframes, thumbnails). Callers build keys only through it.`
- **`probe`**:
  - replace the `start_probe(ffprobe, src) -> ProbeJob` bullet with: `**`probe_result(outcome, parse) -> T | ProbeError`:** turns a finished ffprobe `Outcome` into `parse(stdout)`, or a `ProbeError`: "ffprobe timed out" on `TIMED_OUT`, "ffprobe failed" for any other run that didn't succeed, or the parser's own message. Every error carries `outcome.stderr`.`
  - in the `Prober` bullet, write the signature as `Prober(ffprobe | None, *, timeout_s=30)` and add: "It answers exactly once. A probe that runs longer than `timeout_s` is killed and reported as `ProbeError("ffprobe timed out")`."
  - delete the `start_keyframes(...) -> KeyframeJob` bullet;
  - in the `KeyframeProber` bullet, write the signature as `KeyframeProber(ffprobe | None, cache_dir=None, *, timeout_s=120)` and add: "`cancel()` kills a running scan; its callbacks never run."
- **`thumbnails`**: replace the `cache_key(source, size, mtime_ns, t, height)` bullet with `**`cache_key(identity, t, height)`:** `derived_key("thumbnail", …)` with `t` compared to the millisecond.`

**Verify**: `git grep -n "start_probe\|start_keyframes\|ProbeJob\|KeyframeJob" -- TEST_PLAN.md` → empty; `git grep -n "probe_result\|derived_key\|FileIdentity" -- TEST_PLAN.md` → at least 3 lines.

### Step 7: Full gate and a stability loop

Run the five commands from "Commands you will need". Then run the lifecycle-sensitive files ten times. Interpreter aborts in this area have been intermittent before: plan 015 saw 2 in 30 runs.

```bash
for i in $(seq 10); do
  .venv/Scripts/python.exe -m pytest -q -x tests/integration/test_process.py \
    tests/integration/test_prober.py tests/integration/test_thumbnails.py \
    tests/integration/test_probe.py || { echo "FAILED on run $i"; break; }
done
```

**Verify**:
- the gate: ruff clean, format clean, pyright `0 errors`;
- `pytest -q`: 0 failed and 0 errors. Against the 472/5 baseline: −6 removed from `test_probe.py` (one of them was skipped on Windows), +5 in `test_prober.py` (one skipped on Windows), +2 in `test_cache.py`, +6 in `test_probe_parsing.py`. On Windows that's **479 passed, 5 skipped**, unless your baseline differed;
- the self-test: `self-test OK`;
- the loop: ten passing runs, and no `FAILED on run`, `Fatal Python error` or exit code 3.

## Test plan

- **New unit tests:**
  - `test_cache.py`: two paths to one file give one identity; `derived_key` is stable and sensitive to every input.
  - `test_probe_parsing.py`: `probe_result` on a successful run, on each kind of failed run (4 cases), and on unusable output.
- **Moved integration tests** (from the job layer to the probers), in `test_prober.py`: a missing binary; a timeout with a fake ffprobe (POSIX); a timeout with the real ffprobe; a cancelled keyframe scan stays silent, and the next one works; a keyframe timeout.
- **Rewritten:** `test_cache_key_is_stable_and_sensitive_to_every_input` in `test_thumbnails_pure.py`, for the new signature.
- **Unchanged and must pass:** `test_thumbnails.py`, `test_process.py`, `test_runner.py`, the existing tests in `test_prober.py`, the sync tests in `test_probe.py`, and `tests/ui/*`, which use fakes.

## Done criteria

ALL must hold:

- [ ] `.venv/Scripts/python.exe -m ruff check .` → `All checks passed!`
- [ ] `.venv/Scripts/python.exe -m ruff format --check .` → no file would be reformatted
- [ ] `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → `0 errors`
- [ ] `.venv/Scripts/python.exe -m pytest -q` → 0 failed, 0 errors
- [ ] `.venv/Scripts/python.exe -m clipper --self-test` → `self-test OK`
- [ ] The Step 7 loop: 10 of 10 runs pass
- [ ] `git grep -n "dispose_later" -- src/clipper/core/ffmpeg/probe.py` → empty
- [ ] `git grep -n "_stopping" -- src/clipper/core/ffmpeg/thumbnails.py` → empty
- [ ] `git grep -n "digest(" -- src/clipper/core/ffmpeg` → empty
- [ ] `git grep -n "FfprobeJob\|ProbeJob\|KeyframeJob\|start_probe\|start_keyframes" -- src tests TEST_PLAN.md` → empty
- [ ] `git diff --stat -- tests/integration/test_thumbnails.py tests/integration/test_process.py tests/integration/test_runner.py src/clipper/main.py src/clipper/ui tests/support` → empty
- [ ] `git status --short` lists only files from the in-scope list
- [ ] `plans/README.md`: row 021 updated

## STOP conditions

Stop and report back (do not improvise) if:

- **Drift.** The drift check shows changes, and the "Current state" excerpts no longer match.
- **An unchanged test fails** (`test_thumbnails.py`, `test_process.py`, `test_runner.py`, or an existing `test_prober.py` test), and the fix would mean editing that test. Report the test and the failure.
- **`test_prober_handles_overlapping_requests` or another prober test loses an answer** (a `waitUntil` timeout). That would mean a process owned only by its Qt parent is garbage-collected after all. Report it; don't add a Python-side set of processes on your own.
- **`test_a_tile_can_be_requested_again_right_after_cancel_all` fails.** The "in flight" check must ignore runs from an older generation; recheck Step 5.3 once, then report.
- **The interpreter aborts** (`Fatal Python error`, exit code 3, a segfault) in any run, even once. Keep the full log and report it. Don't retry until it passes.
- **Any change appears to need an out-of-scope file**, especially `main.py`, anything under `src/clipper/ui/`, or `tests/support/fakes.py`.
- **Any step's verification fails twice** after a reasonable fix attempt.

## Maintenance notes

- **The caches miss once.** Keyframe keys change because `derived_key` flattens the identity into the digest. Thumbnail keys change because they now use the resolved path. After the update every file is scanned and its tiles are rendered again, once. Nothing breaks. Old thumbnails are removed by the existing size-bound `prune` (`main.py:310-312`).
- **The keyframe cache is never pruned.** Only `cache_dir / "thumbnails"` is (`main.py:310-312`). Its entries are small text files, but they grow without bound. That needs a size budget, which is the owner's call, so it isn't in this plan.
- **Every new ffprobe caller now follows one pattern:** `FfmpegProcess(argv, owner, timeout_s=…)`, a nested `finished` handler that calls `probe_result(outcome, parser)`, then `start()`. Never dispose of the process; never touch it after its outcome except through `cancel()`.
- **What a reviewer should check:**
  - `KeyframeProber.finished` checks the generation **before** using the outcome, so a cancelled scan (which reports `CANCELLED` → "ffprobe failed") never reaches `on_failure`;
  - `ThumbnailService._in_flight` filters by the current generation;
  - `_dispose_later(self)` still runs before `finished.emit` in `FfmpegProcess._finish` (the #13 guard).
- **Next:** issue #27 (one module owns opening a Source) builds on these probers. It keeps their `prober(path, on_success, on_failure)` interface, and may make `KeyframeProber._generation` redundant.
