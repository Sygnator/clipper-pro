# Plan 001: A failed cut can never delete the source video

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ede318b..HEAD -- src/clipper/core/session.py src/clipper/core/ffmpeg/jobs.py src/clipper/core/ffmpeg/runner.py tests/unit/test_session.py tests/unit/test_jobs.py tests/integration/test_runner.py TEST_PLAN.md`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts with the live code before you continue. Treat a
> mismatch as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: bug (data loss)
- **Planned at**: commit `ede318b`, 2026-10-23

## Why this matters

FFmpeg writes every cut to a temp file named `<stem>.clipper-part<ext>` next to the output. On failure or cancel, the runner deletes that temp file. Today nothing stops the temp path from being **the source file itself**.

Example: the source is `D:\v\movie.clipper-part.mp4` (for instance, a leftover from an interrupted run) and the user sets the output to `D:\v\movie.mp4`. The temp path is then the source. FFmpeg refuses to write over its own input ("Output … same as Input #0 - exiting") and exits with an error. `CutRunner._finish` then calls `temp_output.unlink()` and **deletes the user's video**.

The trigger is rare, but the outcome is unrecoverable data loss. This plan closes the hole in two places: `Session.problems()`, so the Cut button is disabled with an explanation, and `CutRunner`, as defence in depth so it never unlinks a file that is the job's source.

## Current state

- **`src/clipper/core/session.py`:** the Session (pure, no Qt). Lines 124–134:
  ```python
  def problems(self) -> list[Problem]:
      if self._source is None:
          return [Problem.NO_SOURCE]
      found: list[Problem] = []
      if self._end - self._start < MIN_CLIP_SECONDS - _EPSILON:
          found.append(Problem.EMPTY_RANGE)
      if self._output is None or not str(self._output).strip():
          found.append(Problem.NO_OUTPUT)
      elif is_same_file(self._output, self._source):
          found.append(Problem.OUTPUT_IS_SOURCE)
      return found
  ```
  `is_same_file(a, b)` is at lines 60–71. It uses `os.path.samefile` when both exist, and otherwise compares `normcase(resolve())`.
- **`src/clipper/core/ffmpeg/jobs.py`:** pure job planning. It imports `from clipper.core.session import CutMode, Problem, Session`, so **`session.py` must not import `jobs.py`** (that would be a cycle). Lines 30–35:
  ```python
  def temp_path_for(final: Path) -> Path:
      """Where FFmpeg writes before the result is committed (ADR 0005).

      The real extension stays last so FFmpeg still picks the right muxer.
      """
      return final.with_name(f"{final.stem}.clipper-part{final.suffix}")
  ```
- **`src/clipper/core/ffmpeg/runner.py`:** lines 115–117 in `_finish`:
  ```python
  if status is not CutStatus.SUCCEEDED:
      with contextlib.suppress(OSError):
          job.temp_output.unlink(missing_ok=True)
  ```
- **`TEST_PLAN.md` §5.3** documents `jobs.temp_path_for(p)` as a public name. It must stay importable from `clipper.core.ffmpeg.jobs`.
- **ADR 0005** (`docs/adr/0005-temp-file-atomic-replace.md`): "An existing file at the Output path is replaced only by a finished clip … Cancelled and failed cuts leave nothing behind."
- **Conventions:**
  - Core modules are fully typed, and pyright runs in strict mode on `src/clipper/core`.
  - Docstrings are short and say why.
  - Tests carry `@pytest.mark.req("<ID>")` with IDs from TEST_PLAN §6. This plan uses `A5` ("Output can't be the source file, under any spelling") and `A2`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `uv run ruff check . && uv run ruff format --check .` | exit 0 |
| Types | `uv run pyright` | `0 errors` |
| Focused tests | `uv run pytest tests/unit/test_session.py tests/unit/test_jobs.py tests/integration/test_runner.py -q` | all pass |
| Full suite | `uv run pytest -q` | all pass (some phase 3+ skips are expected) |
| Self-test | `uv run python -m clipper --self-test` | last line `self-test OK` |

## Scope

**In scope:**
- `src/clipper/core/session.py`
- `src/clipper/core/ffmpeg/jobs.py`
- `src/clipper/core/ffmpeg/runner.py`
- `tests/unit/test_session.py`
- `tests/integration/test_runner.py`
- `TEST_PLAN.md` (§5.2 and §5.3 wording only)

**Out of scope:**
- `src/clipper/ui/*`: the existing `Problem.OUTPUT_IS_SOURCE` message ("The clip can't overwrite the source video.") already fits, so no UI or translation change is needed.
- Changing the temp naming scheme itself: ADR 0005 and existing tests fix it.

## Git workflow

- Work on the current branch. **Do NOT commit and do NOT push.** The repository owner makes GPG-signed commits personally; leave the changes uncommitted and report the list of changed files.

## Steps

### Step 1: Move the temp-name rule into `session.py` and re-export it from `jobs.py`

1. In `session.py`, add the function below directly after `default_output_path`, with the same body and docstring as in jobs.py:
   ```python
   def temp_path_for(final: Path) -> Path:
       """Where FFmpeg writes before the result is committed (ADR 0005).

       The real extension stays last so FFmpeg still picks the right muxer.
       """
       return final.with_name(f"{final.stem}.clipper-part{final.suffix}")
   ```
2. In `jobs.py`, delete its own `temp_path_for` definition and import the function instead: `from clipper.core.session import CutMode, Problem, Session, temp_path_for`.
   - `plan_cut` keeps calling `temp_path_for(final)` unchanged, so `jobs.temp_path_for` stays a public name.
   - If ruff flags the import as unused, it means `plan_cut` no longer calls it; restore that call.

**Verify**: `uv run pytest tests/unit/test_jobs.py -q` → all pass (includes `test_temp_output_sits_next_to_final_and_keeps_extension`).

### Step 2: Report a temp-path collision as `OUTPUT_IS_SOURCE`

Change the `elif` in `Session.problems()` to:
```python
elif is_same_file(self._output, self._source) or is_same_file(
    temp_path_for(self._output), self._source
):
    found.append(Problem.OUTPUT_IS_SOURCE)
```

**Verify**: `uv run pyright` → `0 errors`.

### Step 3: Defence in depth in `CutRunner._finish`

1. In `runner.py`, import `is_same_file` from `clipper.core.session`.
2. Guard the unlink so the runner never deletes a file that is the job's source:
   ```python
   if status is not CutStatus.SUCCEEDED and not is_same_file(job.temp_output, job.source):
       with contextlib.suppress(OSError):
           job.temp_output.unlink(missing_ok=True)
   ```
3. Add a one-line comment above the guard: `# Never delete the source, even if a job was planned without problems() (ADR 0005).`

**Verify**: `uv run pytest tests/integration/test_runner.py -q` → all pass.

### Step 4: Tests

See the Test plan below. Write the tests, then run the focused tests.

**Verify**: the focused tests command → all pass, including 3 new tests.

### Step 5: Update TEST_PLAN.md

1. In §5.2 under `problems()`, append: "`OUTPUT_IS_SOURCE` also covers an output whose temp file (`temp_path_for(output)`) would be the source."
2. In §5.2, add the bullet "**`temp_path_for(p)`** (moved here from `jobs`, still re-exported there)."
3. In §5.3 under `CutRunner`, append: "It never deletes a temp path that is the job's source."

**Verify**: `uv run pytest tests/test_traceability.py -q` → pass.

## Test plan

**In `tests/unit/test_session.py`** (model on `test_output_equal_to_source_is_a_problem`, which uses the `loaded` and `source` fixtures):
- `test_output_whose_temp_file_is_the_source_is_a_problem`:
  - Write the source at `tmp_path / "movie.clipper-part.mp4"`.
  - Load it with `media()` and set the output to `tmp_path / "movie.mp4"`.
  - Assert `problems() == [Problem.OUTPUT_IS_SOURCE]`.
  - Mark it `@pytest.mark.req("A5")`.
- `test_unrelated_output_has_no_temp_collision`: the `loaded` fixture with its default output → `problems() == []`. Mark it `A5`.

**In `tests/integration/test_runner.py`:**
- `test_failed_run_never_deletes_the_source`, marked `@pytest.mark.req("A2", "A5")`:
  - Build a `CutJob` by hand with `jobs.CutJob(...)`, not via `make_job`, because `plan_cut` would now refuse it. Fields:
    - `source = video("mp4", filename="movie.clipper-part.mp4")`
    - `final_output = source.with_name("movie.mp4")`
    - `temp_output = jobs.temp_path_for(final_output)`, which equals the source
    - `argv` from a normal `make_job(...)`, with the last element replaced by `str(temp_output)`
  - Run it with the existing `Run(qtbot, job)` helper.
  - Assert the status is `FAILED` and `source.exists()`.

## Done criteria

- [ ] `uv run ruff check . && uv run ruff format --check .` exits 0
- [ ] `uv run pyright` reports `0 errors`
- [ ] `uv run pytest -q` exits 0; the 3 new tests exist and pass
- [ ] `grep -n "def temp_path_for" src/clipper/core/ffmpeg/jobs.py` returns nothing, and `grep -n "def temp_path_for" src/clipper/core/session.py` returns one line
- [ ] `uv run python -m clipper --self-test` ends with `self-test OK`
- [ ] `git status` shows changes only to in-scope files (plus `plans/README.md`)

## STOP conditions

- `session.py` imports anything from `clipper.core.ffmpeg`, or `tests/unit/test_architecture.py` fails after Step 1 (layering rule).
- The hand-built job in the runner test does not fail: FFmpeg wrote over the source instead of refusing. Report the FFmpeg version (`vendor/ffmpeg/bin/ffmpeg -version`) and the stderr tail. The test then needs a different oracle; do not weaken it.
- Any existing test in `test_jobs.py` or `test_session.py` fails after your change.

## Maintenance notes

- If the temp naming scheme ever changes, it changes in one place (`session.temp_path_for`). Both the problem check and the runner guard follow automatically.
- Phase 3+ batch cutting (several ranges into one folder) must run the same check for every job's temp path.
- Reviewer: check that the runner guard compares against `job.source`, not `job.final_output`.
