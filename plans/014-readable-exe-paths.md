# Plan 014: The built app logs and uses its real (long) folder path, not the 8.3 short form

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat b35424a..HEAD -- src/clipper/main.py src/clipper/platform/paths.py src/clipper/platform/shell_integration_win.py`

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW
- **Depends on**: plan 012 (both change `main.py`; apply in sequence)
- **Category**: tech-debt
- **Planned at**: commit `b35424a`, 2026-10-24

## Why this matters

In the Nuitka build, `sys.executable` is `…\CLIPPE~1\…\python.exe`, a file that doesn't exist, in 8.3 form. `app_dir()` derives the FFmpeg folder, the portable marker and the licences from it. It works, but logs and error messages show `CLIPPE~1` paths, which confuse testers reading their logs (`plans/README.md`, "Follow-ups after Phase 4"). Registration already uses the right path through `running_executable()`.

## Current state

- `src/clipper/main.py`:
  ```python
  def app_dir() -> Path:
      return resolve_app_dir(
          frozen=is_frozen(),
          executable=Path(sys.executable),
          package_dir=Path(__file__).resolve().parent,
      )
  ```
- `src/clipper/platform/shell_integration_win.py::running_executable()` uses `GetModuleFileNameW(None)` and asserts `sys.platform == "win32"`.
- `resolve_app_dir` (in `paths.py`) is pure and tested in `tests/unit/test_paths.py`.

## Scope

**In scope:** `src/clipper/main.py`, `src/clipper/platform/paths.py` (only if a helper fits better there), `tests/unit/test_cli.py` or `tests/unit/test_paths.py` (add a test).
**Out of scope:** `resolve_app_dir`'s signature.

## Steps

### Step 1
Add `def executable_path() -> Path` to `main.py`: on win32 when frozen, `shell_integration_win.running_executable()`; otherwise `Path(sys.argv[0] if is_frozen() else sys.executable)`. Then `app_dir()` passes `executable=executable_path()`. Use the same helper for the relaunch in plan 012 if it computes the exe separately.

### Step 2: Test
A unit test that monkeypatches `is_frozen` to `True` and `running_executable` to a fake long path, then checks that `app_dir()` returns its parent (`req("F14")`). Model after the existing tests in `tests/unit/test_cli.py`. If that file doesn't monkeypatch `main`, use `monkeypatch.setattr(main_mod, "is_frozen", lambda: True)`.

## Done criteria
- [ ] The gate passes.
- [ ] Manual: in a built app, the log line `ffmpeg … at …` shows the long path.

## STOP conditions
- `running_executable()` also returns an 8.3 path in the built app. Report it; the fix would be `GetLongPathNameW`.
