# Plan 015: Finished probe jobs are released without racing their parent's destruction

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat b35424a..HEAD -- src/clipper/core/ffmpeg/probe.py tests/integration/test_probe.py tests/integration/test_prober.py`

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: bug (test stability)
- **Planned at**: commit `b35424a`, 2026-10-24

## Why this matters

About 2 in 30 runs of the probe tests abort the interpreter ("Fatal Python error: Aborted", exit 3). That makes CI flaky right when releases need it green. The investigation in `plans/README.md` ("Follow-ups after Phase 3") narrowed it down: a `Prober` without a Qt parent is garbage-collected as soon as `ask()` returns. That destroys its child `ProbeJob` synchronously while the job's own `deleteLater()`, called from inside the job's signal, is still pending. The crash disappears when the job's `deleteLater` is stubbed out or when the `Prober` is released with `deleteLater()`. In the app, probers are parented to the application, so this affects tests only today. The same pattern would bite any future short-lived owner.

## Current state

`src/clipper/core/ffmpeg/probe.py`:
```python
class Prober(QObject):
    ...
        job = start_probe(self._ffprobe, source, self)   # job is a child of the Prober
        self._jobs.add(job)

        def release() -> None:
            self._jobs.discard(job)
            job.deleteLater()
```
`KeyframeProber._release(job)` also calls `job.deleteLater()` on a child job.

## Scope

**In scope:** `src/clipper/core/ffmpeg/probe.py`, `tests/integration/test_prober.py` (teardown only).
**Out of scope:** `thumbnails.py` (its processes are children of the long-lived service, and the crash wasn't seen there), and the `Prober` call interface.

## Steps

### Step 1
Add a module helper:
```python
def _dispose(obj: QObject) -> None:
    """Delete ``obj`` later, detached from its owner first: if the owner is destroyed
    before the event loop runs, it must not delete ``obj`` while a deleteLater is pending."""
    obj.setParent(None)  # Python's reference keeps it alive until deleteLater runs
    obj.deleteLater()
```
Use it in `Prober.release` and `KeyframeProber._release`. **Careful:** after `setParent(None)`, the only Python reference may be the closure. Keep the job in a module-level `_retired: set[QObject]` and remove it on `destroyed`, or reparent to `QCoreApplication.instance()` instead of `None`. Reparenting to the application is the simpler option: `obj.setParent(QCoreApplication.instance())`.

### Step 2: Stress check
Write a throwaway script in the scratchpad, not the repo. Under an offscreen `QApplication`, loop 1500 times: create a parentless `Prober` for the 2 s lavfi fixture, wait for its answer, `del` it, then `processEvents`. Run it 6 times.

**Verify**: 0 aborts in 6 runs (before the fix: about 4 of 6).

### Step 3: Repeat the tests
Run `uv run pytest -q -p no:randomly tests/integration/test_probe.py tests/integration/test_prober.py` 30 times in a loop.

**Verify**: 30/30 exit 0.

## Done criteria
- [ ] The gate passes, and the stress and repeat checks above are clean.
- [ ] `plans/README.md` follow-up item updated to "fixed by plan 015".

## STOP conditions
- Aborts persist after the fix. Report with `-p faulthandler` output; don't keep guessing.
