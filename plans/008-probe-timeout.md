# Plan 008: An asynchronous probe gives up after a timeout instead of hanging forever

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ede318b..HEAD -- src/clipper/core/ffmpeg/probe.py tests/integration/test_probe.py tests/integration/test_prober.py TEST_PLAN.md`
> If an in-scope file changed, compare the excerpts below with the live code.
> A mismatch is a STOP condition.

## Status

- **Priority**: P3
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: bug (robustness)
- **Planned at**: commit `ede318b`, 2026-10-23

## Why this matters

Opening a video runs ffprobe asynchronously (`ProbeJob`). Until it answers, the window shows "Reading the video…" and the Cut button stays disabled.

If ffprobe hangs, for example on a file on a stalled network share, the probe never answers:
- the window stays in the probing state;
- nothing reports a failure;
- the ffprobe process lives until the app exits.

The blocking `probe_sync` already has a 30 s timeout; the asynchronous path has none. After this plan, `ProbeJob` kills ffprobe after a timeout and emits `failed` with a clear `ProbeError`. The window already turns that into "Cannot open the video" with details.

## Current state

- **`src/clipper/core/ffmpeg/probe.py`:**
  - `probe_sync(ffprobe, source, timeout_s: float = 30)` (line 132) is the blocking reference.
  - `ProbeJob` (lines 151–180):
    ```python
    class ProbeJob(QObject):
        """One asynchronous probe. Emits exactly one of ``succeeded`` or ``failed``."""

        succeeded = Signal(object)  # MediaInfo
        failed = Signal(object)  # ProbeError

        def __init__(self, ffprobe: Path, source: Path, parent: QObject | None = None) -> None:
            super().__init__(parent)
            self._stdout = bytearray()
            self._stderr = bytearray()
            self._process = FfmpegProcess(probe_argv(ffprobe, source), self)
            self._process.stdout.connect(self._stdout.extend)
            self._process.stderr.connect(self._stderr.extend)
            self._process.finished.connect(self._on_finished)
            # Start from the event loop so callers can connect before any signal fires.
            QTimer.singleShot(0, self._process.start)  # pyright: ignore[reportUnknownMemberType]

        def _on_finished(self, exit_code: int | None) -> None:
            stderr = _decode(bytes(self._stderr))
            if exit_code is None and not stderr:
                stderr = self._process.error_string()
            if exit_code != 0:
                self.failed.emit(ProbeError("ffprobe failed", stderr=stderr))
                return
            ...
    ```
  - `start_probe(ffprobe, source, parent=None) -> ProbeJob` (line 183).
  - `Prober` (line 187) wraps `start_probe` and releases each job when it answers.
- **`FfmpegProcess`** (`src/clipper/core/ffmpeg/process.py`):
  - `kill()` sets an internal `_killed` flag and kills the process.
  - Its `finished` signal then carries `None` (killed), **exactly once**.
  - `kill()` does nothing if the process isn't running.
- **TEST_PLAN.md §5.3:** "`start_probe(ffprobe, src) -> ProbeJob`: a `ProbeJob` has `succeeded(MediaInfo)` and `failed(ProbeError)` signals. Neither fires synchronously."
- pyright strict applies to `core/`, so keep everything typed.
- **Test exemplars:**
  - `tests/integration/test_probe.py::test_start_probe_reports_failure_by_signal` (around line 69);
  - `tests/integration/test_prober.py`, which uses `qtbot.waitUntil`.
- **How to make ffprobe "hang" in a test:** use a fake "ffprobe", a shell script that sleeps. It runs on Linux. CI runs the suite on both `ubuntu-latest` and `windows-latest` (`.github/workflows/ci.yml`), so a Linux-only test still runs on every push.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Lint | `uv run ruff check . && uv run ruff format --check .` | exit 0 |
| Types | `uv run pyright` | `0 errors` |
| Probe tests | `uv run pytest tests/integration/test_probe.py tests/integration/test_prober.py -q` | all pass |
| Full | `uv run pytest -q` | all pass |

## Scope

**In scope:**
- `src/clipper/core/ffmpeg/probe.py`
- `tests/integration/test_probe.py`
- `TEST_PLAN.md` (§5.3 `start_probe` bullet)

**Out of scope:**
- `MainWindow`: it already handles `ProbeError` from the prober.
- `Prober`'s signature: it uses the default timeout.
- `probe_sync`: it already has a timeout.

## Git workflow

- Current branch. **Do NOT commit or push.** The owner commits (GPG-signed).

## Steps

### Step 1: Timeout in `ProbeJob`

1. Add a module constant `PROBE_TIMEOUT_S = 30.0`, matching `probe_sync`'s default.
2. Give `ProbeJob.__init__` and `start_probe` a keyword-only parameter `timeout_s: float = PROBE_TIMEOUT_S`. Pass it through `start_probe`.
3. In `__init__`, after connecting signals:
   ```python
   self._timed_out = False
   self._timer = QTimer(self)
   self._timer.setSingleShot(True)
   self._timer.timeout.connect(self._on_timeout)
   self._timer.start(round(timeout_s * 1000))
   ```
4. Add:
   ```python
   def _on_timeout(self) -> None:
       self._timed_out = True
       self._process.kill()  # finished(None) follows and reports the failure
   ```
5. At the top of `_on_finished`, add `self._timer.stop()`. Then report the timeout before the generic failure:
   ```python
   if self._timed_out:
       self.failed.emit(ProbeError("ffprobe timed out", stderr=stderr))
       return
   ```
6. **Edge case:** if the process never started, `kill()` does nothing and `finished` has already fired (FailedToStart). That is fine, because `_timer.stop()` ran in `_on_finished`.

**Verify**: `uv run pyright` → `0 errors`; `uv run pytest tests/integration/test_probe.py tests/integration/test_prober.py -q` → all pass.

### Step 2: Test with a fake ffprobe that sleeps

Add `test_start_probe_times_out` (`@pytest.mark.req("A9")`) to `tests/integration/test_probe.py`.

1. Mark the test `@pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell script as a fake ffprobe")`.
2. Create the fake tool: write `fake = tmp_path / "ffprobe"` containing `#!/bin/sh\nsleep 30\n`, then `fake.chmod(0o755)`.
3. `job = probe.start_probe(fake, tmp_path / "x.mp4", timeout_s=0.5)`.
4. Collect signals into lists.
5. `qtbot.waitUntil(lambda: bool(failed or ok), timeout=10_000)`.
6. Assert:
   - `ok == []`;
   - `isinstance(failed[0], probe.ProbeError)`;
   - `"timed out" in str(failed[0])`.

**Verify**: `uv run pytest tests/integration/test_probe.py -q -k times_out` → 1 skipped on Windows (1 passed on Linux/CI).

### Step 3: TEST_PLAN §5.3

Append this to the `start_probe` bullet: "It takes `timeout_s` (default 30). On timeout it kills ffprobe and emits `failed(ProbeError("ffprobe timed out"))`."

**Verify**: `uv run pytest -q` → all pass.

## Done criteria

- [ ] ruff (check and format) exits 0; `uv run pyright` reports `0 errors`
- [ ] `uv run pytest -q` exits 0. The new test passes, or is skipped on Windows only, and CI's Linux job runs it.
- [ ] `grep -n "_on_timeout" src/clipper/core/ffmpeg/probe.py` returns the definition and one connection
- [ ] Only in-scope files changed, plus `plans/README.md`

## STOP conditions

- `ProbeJob` emits both `failed` and `succeeded`, or `failed` twice, in any test. The "exactly one" contract must hold; report it.
- The existing `test_start_probe_is_asynchronous` fails.
- The test needs a fixed `sleep` longer than about 1 s to pass reliably. TEST_PLAN §8 forbids long fixed sleeps; report it instead.

## Maintenance notes

- Phase 3's `KeyframeJob` (a packet scan, which can take a long time on big files) should copy this timer pattern, with a longer default. `probe_keyframes_sync` uses 120 s.
- If users on slow network shares hit the 30 s limit, make the timeout a Phase 5 setting rather than raising the default.
