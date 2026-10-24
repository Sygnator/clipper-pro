# Plan 010: `AppSettings` stores language, theme, default cut mode and thumbnails in an INI file

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat b35424a..HEAD -- src/clipper/platform tests/unit/test_settings_store.py tests/unit/test_paths.py`

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: direction (Phase 5)
- **Planned at**: commit `b35424a`, 2026-10-24

## Why this matters

Phase 5 (`REBUILD_PLAN.md` §6) adds user settings. The store comes first: the settings dialog (plan 012) and `main.py` read it. ADR 0008 fixes the format, a QSettings INI file, which is portable when `settings.ini` sits next to the exe. The acceptance tests already exist and are gated to phase 5.

## Current state

- `src/clipper/platform/paths.py` already has `PORTABLE_MARKER`, `is_portable()` and `data_dirs()` returning `DataDirs(settings_file, cache_dir, log_dir)`. The phase-5 tests in `tests/unit/test_paths.py` already describe it. Run them before changing anything (Step 1).
- `src/clipper/platform/settings.py` does not exist. `tests/unit/test_settings_store.py` expects:
  - `AppSettings(path)`, where `path` is the INI file;
  - `.language` ∈ {"system", "pl", "en"}, default "system";
  - `.theme` ∈ {"system", "light", "dark"}, default "system";
  - `.default_mode` is a `clipper.core.session.CutMode`, default `FAST_COPY`;
  - `.sync()` writes the file;
  - corrupt or unknown stored values (`language=klingon`, `theme=neon`, `default_mode=42`) read back as the defaults;
  - invalid assignment (`language = "de"`, `theme = "blue"`) raises `ValueError`.
- Plan scope adds one more setting: `.thumbnails: bool`, default `False`. Thumbnails stay off by default because they load slowly on 4K video (`plans/README.md`, "Follow-ups after Phase 3").
- `CutMode` (`src/clipper/core/session.py`) is an `Enum` with `FAST_COPY` and `ACCURATE`. Check its `.value`s and store the value string.
- Import rules (`tests/unit/test_architecture.py`): `clipper.platform` may import `clipper.core` and PySide6.QtCore, but never `clipper.ui`.
- Style exemplar: `src/clipper/platform/paths.py`. It has a short module docstring, typed functions and no comments that restate code.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Phase-5 tests | `CLIPPER_PHASE=5 uv run pytest -q tests/unit/test_settings_store.py tests/unit/test_paths.py` | all pass |
| Gate | `uv run ruff check . ; uv run ruff format --check . ; uv run pyright ; uv run pytest -q` | exit 0 |

## Scope

**In scope:** `src/clipper/platform/settings.py` (create), `tests/unit/test_settings_store.py` (add thumbnails tests only).
**Out of scope:** wiring into `main.py` (plan 012) and any UI.

## Steps

### Step 1: Confirm paths.py is done
**Verify**: `CLIPPER_PHASE=5 uv run pytest -q tests/unit/test_paths.py -m "phase(5) or not phase"` (or simply the file) → the phase-5 tests pass. Phase-6 tests are skipped.

### Step 2: Write `settings.py`
Shape:
```python
LANGUAGES = ("system", "pl", "en")
THEMES = ("system", "light", "dark")

class AppSettings:
    """User settings in an INI file (ADR 0008). Unknown or corrupt values read as defaults."""
    def __init__(self, path: Path) -> None:
        self.path = path
        self._qs = QSettings(str(path), QSettings.Format.IniFormat)
```
- Add a private `_choice(key, allowed, default)` for reading and `_set_choice(key, value, allowed)` for writing, which raises `ValueError(f"{key} must be one of …")`.
- `default_mode` reads the stored string and maps it through `CutMode(value)`, falling back on `ValueError`. The setter requires a `CutMode` and raises `ValueError` otherwise.
- `thumbnails`: QSettings returns strings from INI files. Accept "true"/"false" (case-insensitive) and bools; anything else means `False`.
- `sync()` calls `self._qs.sync()`. QSettings creates the parent folders on sync. Verify that with a nested `tmp_path / "a" / "settings.ini"` in a test.

**Verify**: `CLIPPER_PHASE=5 uv run pytest -q tests/unit/test_settings_store.py` → 4 pass.

### Step 3: Thumbnails tests
In `tests/unit/test_settings_store.py`, add `@pytest.mark.req("F23")` tests:
- the default is `False`;
- `True` survives a new `AppSettings` on the same path after `sync()`;
- `thumbnails=maybe` in the file reads as `False`;
- a nested path that doesn't exist yet gets created on `sync()`.

**Verify**: the same command → 8 pass. `uv run pyright` → 0 errors.

## Done criteria
- [ ] The phase-5 settings and paths tests pass.
- [ ] The gate passes (the default phase is still 4, so nothing regresses).

## STOP conditions
- `CutMode` values aren't strings, or `CutMode` is not an `Enum`. Report it; don't redesign the enum.
- QSettings doesn't create parent folders on this Qt version. Then create them in `sync()` with `path.parent.mkdir(parents=True, exist_ok=True)` and note it.

## Maintenance notes
Every new setting needs a default that keeps the old behaviour, plus a "corrupt value" test. Keys are flat (no INI groups) so hand-editing `settings.ini` stays easy.
