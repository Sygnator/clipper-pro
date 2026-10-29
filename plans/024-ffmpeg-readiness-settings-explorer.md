# Plan 024: FFmpeg readiness, applying settings and the Explorer menu each live in one module outside `main.py`

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat a127338..HEAD -- src/clipper/main.py src/clipper/selftest.py src/clipper/core/ffmpeg/readiness.py src/clipper/core/ffmpeg/locate.py src/clipper/core/ffmpeg/process.py src/clipper/ui/main_window.py src/clipper/ui/settings_dialog.py src/clipper/ui/apply_settings.py src/clipper/ui/explorer_menu.py src/clipper/platform/shell_integration_win.py src/clipper/i18n/clipper_pl.ts src/clipper/i18n/clipper_en.ts scripts/translations.py REBUILD_PLAN.md tests/ui/test_main_window.py`
> If an in-scope file changed since this plan was written, compare the
> "Current state" excerpts with the live code. A mismatch is a STOP condition.

## Status

- **Priority**: P3
- **Effort**: M
- **Risk**: LOW–MED (start-up wiring changes; every existing test must pass unchanged, and three new UI strings need Polish translations, given below)
- **Depends on**: none (plan 023 is DONE, merged in `a127338`)
- **Category**: tech-debt (architecture), plus two small bug fixes
- **Planned at**: commit `a127338`, 2026-10-29
- **Issue**: #29

## Why this matters

`src/clipper/main.py` is the composition root: it should only build objects and connect them. Today it also holds three pieces of policy that no test reaches:

1. **FFmpeg readiness.** `_usable_tools` runs `ffmpeg -version`, applies the "6.0 or newer" gate and builds the banner notes and the About label. `--self-test` (`src/clipper/selftest.py`) does not use it, so **the self-test passes on an FFmpeg 5.x that the app itself refuses** (bug 1). An FFmpeg that is too old or doesn't run reaches `MainWindow.set_ffmpeg_search_report`, which **always says "FFmpeg was not found"** (bug 2).
2. **Applying accepted settings.** The `open_settings` closure applies the theme, applies the default cut mode only when no Source is open, and asks about a restart. None of it is tested.
3. **Explorer integration.** "Register or unregister, then always `notify_shell()`" is written twice, in the CLI (`explorer_integration`) and in `SettingsDialog._apply_explorer_integration`.

After this plan each has one module with one entry point and its own tests. `main.py` and the dialog only call them. The self-test refuses the same FFmpeg the app refuses, and the banner tells "not found", "too old" and "does not run" apart.

## Decisions (made by the planner; implement exactly this)

1. **FFmpeg readiness lives in `src/clipper/core/ffmpeg/readiness.py`.** It is a `core` module, so it returns typed data and **no user-facing text**. REBUILD_PLAN §3.2 says: "User-facing strings live only in `ui`, and `core` reports problems as enums or typed errors that the UI translates." The banner text is built in `MainWindow`. The one exception is `about_label`, which keeps today's untranslated `" (unsupported)"` suffix unchanged (see Maintenance notes).
2. **`check(located, run=...)` is the one entry point.** `run` defaults to a 15-second `run_sync`. Tests pass a fake `run` that returns a `Completed`, so no FFmpeg is needed. `parse_ffmpeg_version`, `is_supported_version` and `MIN_MAJOR_VERSION` stay in `locate.py` (their tests in `tests/unit/test_locate.py` stay unchanged).
3. **The self-test calls `check` itself, after it has created its `QCoreApplication`.** `run_sync` uses `QProcess`, so it must not run before an application object exists. `main()` keeps calling `selftest.run(find_ffmpeg())`. `selftest.run` gets a keyword-only `check` parameter (default `readiness.check`) so a unit test can inject a fake.
4. **`MainWindow.set_ffmpeg_search_report(searched)` becomes `set_ffmpeg_readiness(readiness)`.** The constructor still takes `tools` and still shows the banner only when `tools is None`. `set_ffmpeg_readiness` only chooses the banner's text. The "can't cut" reason in `_blocking_reason` becomes "Cutting needs a working FFmpeg.", because "FFmpeg was not found." is wrong in two of the three cases.
5. **Explorer integration lives in `src/clipper/ui/explorer_menu.py`**, with `set_registered(registry, wanted, exe)`. It is in `ui`, not `platform`, because it translates the menu label ("Open in Clipper Pro", translation context `Explorer`), and `platform` must not hold user-facing strings. It raises the registry's `OSError` to the caller. Each caller reports the error its own way: the CLI prints to stderr and returns 1, and the dialog logs and shows a warning. `notify_shell()` runs in a `finally`, so it runs whether the change worked or not.
6. **Applying settings lives in `src/clipper/ui/apply_settings.py`**, with `apply_changes(changes, settings, *, app, session, ask_restart) -> bool`. It returns True when the user chose to restart now. The caller (`run_gui`) remembers the restart and closes the window, because only it owns the relaunch after `app.exec()`. `ask_restart` is a `Callable[[], bool]`, so tests never open a message box. The module also holds the real prompt, `confirm_restart(parent) -> bool`. The dialog's outcome is a new frozen dataclass, `SettingsChanges`, in `settings_dialog.py`, returned by a new `SettingsDialog.changes()`. The existing `theme_changed` / `mode_changed` / `restart_required` attributes stay, because the dialog tests read them.
7. **Translation contexts don't change.** The menu label keeps context `Explorer` and the restart question keeps context `Settings`; only their source locations move. `scripts/translations.py` stops scanning `main.py`, which no longer holds a translatable string.

## Current state

### `src/clipper/main.py` (341 lines)

Top-level imports (lines 18–27):

```python
from clipper import APP_NAME, __version__
from clipper.core.ffmpeg.locate import (
    FfmpegTools,
    Located,
    candidate_dirs,
    is_supported_version,
    locate,
    parse_ffmpeg_version,
)
from clipper.platform.paths import data_dirs, resolve_app_dir
```

`main()` and the CLI's Explorer integration (lines 91–131):

```python
def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.self_test:
        from clipper import selftest

        return selftest.run(find_ffmpeg())
    if args.register_explorer or args.unregister_explorer:
        return explorer_integration(register=args.register_explorer)
    return run_gui([Path(f) for f in args.files])


def explorer_integration(*, register: bool) -> int:
    """Headless ``--register-explorer`` / ``--unregister-explorer``, used by the installer."""
    if sys.platform != "win32":
        print("Explorer integration is only available on Windows.", file=sys.stderr)
        return 2
    if register and not is_frozen():
        print("Register the built ClipperPro.exe, not the Python interpreter.", file=sys.stderr)
        return 2
    from PySide6.QtCore import QCoreApplication

    from clipper.platform import shell_integration_win as shell
    from clipper.ui import i18n

    app = QCoreApplication(sys.argv[:1])
    translator = i18n.load_translator(i18n.system_language())
    if translator is not None:
        app.installTranslator(translator)
    registry = shell.WinRegistry()
    try:
        if register:
            label = QCoreApplication.translate("Explorer", "Open in Clipper Pro")
            shell.register(registry, shell.running_executable(), label)
        else:
            shell.unregister(registry)
    except OSError as exc:
        print(f"Could not change the registry: {exc}", file=sys.stderr)
        return 1
    finally:
        shell.notify_shell()
    return 0
```

`_usable_tools` (lines 141–161):

```python
def _usable_tools(located: Located) -> tuple[FfmpegTools | None, list[str], str | None]:
    """The located tools if their version is supported, notes for the banner, and the
    version as ``ffmpeg -version`` names it (for About)."""
    from clipper.core.ffmpeg.process import run_sync

    if located.tools is None:
        return None, list(located.searched), None
    result = run_sync([str(located.tools.ffmpeg), "-version"], timeout_s=15)
    if result.exit_code != 0:
        log.warning("ffmpeg -version failed: %s", result.stderr[-500:])
        return None, [f"{located.tools.ffmpeg} (does not run)"], None
    output = result.stdout.decode("utf-8", "replace")
    version = parse_ffmpeg_version(output)
    words = output.split(maxsplit=3)  # "ffmpeg version n8.1.3-23-g5c4f5744cd Copyright …"
    label = words[2] if len(words) > 2 else None
    if not is_supported_version(version):
        log.warning("unsupported FFmpeg version %s at %s", version, located.tools.ffmpeg)
        notes = [f"{located.tools.ffmpeg} (version {version}, 6.0 or newer needed)"]
        return None, notes, f"{label} (unsupported)" if label else None
    log.info("ffmpeg %s at %s", version, located.tools.ffmpeg)
    return located.tools, [], label
```

Inside `run_gui` (imports at lines 166–192; the parts this plan touches):

```python
    from PySide6.QtCore import QCoreApplication, QProcess, QTimer, QUrl
    ...
    from PySide6.QtWidgets import QApplication, QMessageBox
    ...
    from clipper.ui.settings_dialog import SettingsDialog
    from clipper.ui.theme import ThemeMode, apply_theme
```

```python
    tools, notes, ffmpeg_version = _usable_tools(find_ffmpeg())          # line 227
    ...
    dialogs.parent_widget = window
    window.set_ffmpeg_search_report(notes)                               # line 246
```

```python
    # Registering the interpreter in dev would point Explorer at python.exe.
    registry = shell.WinRegistry() if sys.platform == "win32" and is_frozen() else None
    exe = executable_path()
    restart = False

    def open_settings() -> None:
        nonlocal restart
        dialog = SettingsDialog(settings, registry=registry, exe=exe, parent=window)
        accepted = dialog.exec()
        dialog.deleteLater()
        if not accepted:
            return
        if dialog.theme_changed:
            apply_theme(app, ThemeMode(settings.theme))
        # The default is for the next start; a clip that is already open keeps its mode.
        if dialog.mode_changed and session.source is None:
            session.set_mode(settings.default_mode)
        if dialog.restart_required:
            answer = QMessageBox.question(
                window,
                APP_NAME,
                QCoreApplication.translate(
                    "Settings", "Restart Clipper Pro now to apply the changes?"
                ),
            )
            if answer == QMessageBox.StandardButton.Yes:
                restart = True
                window.close()  # Settings is disabled during a cut, so this closes now

    window.settings_requested.connect(open_settings)
    licenses_dir = app_dir() / "licenses" if is_frozen() else app_dir() / "packaging" / "licenses"

    def open_about() -> None:
        dialog = AboutDialog(__version__, ffmpeg_version, licenses_dir, window)
```

`apply_theme(app, ThemeMode(settings.theme))` at line 215 (start-up) stays; it is not part of this plan.

### `src/clipper/selftest.py` (163 lines), `run` (lines 18–53)

```python
from PySide6.QtCore import QCoreApplication, QEventLoop

from clipper.core.ffmpeg import jobs, probe
from clipper.core.ffmpeg.locate import FfmpegTools, Located
from clipper.core.ffmpeg.process import run_sync
...
def run(located: Located, report: Report = print) -> int:
    """Return 0 when every step passed, 1 otherwise."""
    _app = QCoreApplication.instance() or QCoreApplication([])
    if located.tools is None:
        report("FAIL: ffmpeg/ffprobe not found. Searched:")
        for place in located.searched:
            report(f"  {place}")
        return 1
    report(f"ffmpeg:  {located.tools.ffmpeg}")
    report(f"ffprobe: {located.tools.ffprobe}")
    work = Path(tempfile.mkdtemp(prefix="clipper-selftest-"))
    try:
        _check(located.tools, work, report)
        _check_library_isolation(located.tools, report)
    ...
```

Note: `selftest.py` already has a private function named `_check(tools, work, report)`. The new parameter is called `check` (no underscore). Don't rename `_check`.

### `src/clipper/ui/main_window.py` (845 lines)

Import (line 45): `from clipper.core.ffmpeg.locate import FfmpegTools`. `Sequence` is already imported from `collections.abc` (line 10).

In `_build` (lines 179–184):

```python
        self.banner = named(QLabel(), "ffmpegMissingBanner")
        self.banner.setWordWrap(True)
        self.banner.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.set_ffmpeg_search_report(())
        self.banner.setVisible(self.tools is None)
        root.addWidget(self.banner)
```

Lines 584–591:

```python
    def set_ffmpeg_search_report(self, searched: Sequence[str]) -> None:
        text = self.tr(
            "FFmpeg was not found, so cutting is disabled. Put ffmpeg and ffprobe in the "
            "“ffmpeg” folder next to the app, or set CLIPPER_FFMPEG_DIR."
        )
        if searched:
            text += "\n" + self.tr("Looked in: {places}").format(places=", ".join(searched))
        self.banner.setText(text)
```

Lines 797–799:

```python
    def _blocking_reason(self) -> str | None:
        if self.tools is None:
            return self.tr("FFmpeg was not found.")
```

### `src/clipper/ui/settings_dialog.py` (168 lines)

The module docstring says: "Applying a change is the caller's job; the ``*_changed`` and ``restart_required`` flags say what to do." `accept()` sets `self.restart_required`, `self.theme_changed` and `self.mode_changed`, saves, calls `self._apply_explorer_integration()`, then `super().accept()`. Lines 148–168:

```python
    def _apply_explorer_integration(self) -> None:
        if self.registry is None or self.explorer_check is None:
            return
        wanted = self.explorer_check.isChecked()
        if wanted == self._was_registered:
            return
        try:
            if wanted:
                label = QCoreApplication.translate("Explorer", "Open in Clipper Pro")
                shell.register(self.registry, self.exe, label)
            else:
                shell.unregister(self.registry)
        except OSError as exc:
            log.warning("could not change the Explorer integration: %s", exc)
            QMessageBox.warning(
                self,
                self.tr("Explorer menu"),
                self.tr("Could not change the Explorer menu:\n{error}").format(error=exc),
            )
        finally:
            shell.notify_shell()
```

`QCoreApplication` is imported (line 12) only for that `translate` call.

### Building blocks that stay unchanged

- `src/clipper/core/ffmpeg/locate.py`: `FfmpegTools(ffmpeg: Path, ffprobe: Path)` and `Located(tools: FfmpegTools | None, searched: tuple[str, ...])` are frozen dataclasses; `parse_ffmpeg_version(text) -> tuple[int, int] | None`; `is_supported_version(version) -> bool` (None, a git build, counts as supported).
- `src/clipper/core/ffmpeg/process.py:164-184`: `Completed(exit_code: int | None, stdout: bytes, stderr: bytes)` (a dataclass) and `run_sync(argv, timeout_s=30) -> Completed`. A process that fails to start or times out gives `exit_code=None`.
- `src/clipper/platform/shell_integration_win.py`: `Registry` (Protocol), `register(registry, exe, label)`, `unregister(registry)`, `status(registry, exe) -> IntegrationStatus`, `context_menu_key(ext)`, `notify_shell()` (a no-op off Windows), `WinRegistry`, `running_executable()`.
- `src/clipper/ui/theme.py`: `ThemeMode(Enum)` with `SYSTEM/LIGHT/DARK` whose values match `AppSettings.theme`; `apply_theme(app: QApplication, mode: ThemeMode)`.
- `src/clipper/platform/settings.py`: `AppSettings(path)` with `.theme: str`, `.default_mode: CutMode`.
- `src/clipper/core/session.py`: `Session.mode` (property), `Session.set_mode(mode)`, `Session.source`.
- `tests/support/fakes.py:197`: `MemoryRegistry`, an in-memory `Registry`.
- Core modules log with `log = logging.getLogger(__name__)` (see `src/clipper/core/opening.py:18`).

### Rules that apply

- REBUILD_PLAN §3.2 dependency rules, enforced by `tests/unit/test_architecture.py`: `core` never imports `ui`, `player` or `platform`, and uses only `PySide6.QtCore`; `platform` never imports `ui`. `readiness.py` imports only `locate` and `process`, so it complies. `ui/*` may import `core` and `platform`.
- Tests claim requirements with `@pytest.mark.req("ID", ...)`. `tests/test_traceability.py` rejects unknown IDs. The IDs used here are:
  - F13: "Missing FFmpeg gives a non-blocking warning that names the places searched";
  - F14: "FFmpeg is located … version ≥ 6";
  - A10: "the warning lists the real search locations";
  - F20: Explorer registration;
  - F22: themes;
  - F23: settings persisted;
  - F24: `--self-test`.
- Tests that need a module the suite might not have yet use `require("module", phase=N)` from `tests.support.phase` instead of a top-level import. Copy the header of the closest existing test file named in each step.
- Translations: `scripts/translations.py update` rescans the UI code into `src/clipper/i18n/clipper_pl.ts` and `clipper_en.ts` with `-no-obsolete`. New strings appear as `<translation type="unfinished"></translation>`. `tests/ui/test_i18n.py` fails while any `type="unfinished"` remains. In `clipper_en.ts` the translation is the source text, copied verbatim. The `.qm` files are gitignored; don't commit them.

## Commands you will need

Run from the repository root. If your working copy has no `.venv` (for example, a git worktree), use the main checkout's interpreter, `C:\File\code\clipper_pro\.venv\Scripts\python.exe`, and set `PYTHONPATH` to your copy's `src` so the tests import your code, not the main checkout's. In Git Bash: `export PYTHONPATH="$PWD/src"`.

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `.venv\Scripts\python.exe -m ruff check .` | `All checks passed!` |
| Format | `.venv\Scripts\python.exe -m ruff format --check .` | no file would be reformatted |
| Types | `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | `0 errors` |
| Tests | `.venv\Scripts\python.exe -m pytest -q` | all pass (baseline at `a127338`: 503 passed, 5 skipped) |
| Self-test | `.venv\Scripts\python.exe -m clipper --self-test` | last line `self-test OK` |
| Translations | `.venv\Scripts\python.exe scripts/translations.py update` | exit 0 |

Don't set `CLIPPER_FFMPEG_DIR` to the repository root: that breaks `tests/integration/test_self_test_cli.py`. Default discovery finds `vendor/ffmpeg`.

## Scope

**In scope** (the only files you should modify or create):

- `src/clipper/core/ffmpeg/readiness.py` (create)
- `src/clipper/ui/explorer_menu.py` (create)
- `src/clipper/ui/apply_settings.py` (create)
- `src/clipper/main.py`
- `src/clipper/selftest.py`
- `src/clipper/ui/main_window.py`: only the import, the one line in `_build`, `set_ffmpeg_search_report` and the first branch of `_blocking_reason`
- `src/clipper/ui/settings_dialog.py`
- `src/clipper/i18n/clipper_pl.ts`, `src/clipper/i18n/clipper_en.ts` (via the update script plus filling in translations)
- `scripts/translations.py`: only the `update()` comment and file list
- `REBUILD_PLAN.md`: only the §3.1 layout block
- `tests/unit/test_ffmpeg_readiness.py` (create)
- `tests/unit/test_selftest.py` (create)
- `tests/ui/test_explorer_menu.py` (create)
- `tests/ui/test_apply_settings.py` (create)
- `tests/ui/test_main_window.py`: add tests only, after `test_missing_ffmpeg_shows_a_banner_not_a_modal`
- `plans/README.md`: your status row only

**Out of scope** (do NOT touch, even though they look related):

- `src/clipper/core/ffmpeg/locate.py`, `process.py`: the readiness module uses them as they are.
- `src/clipper/platform/shell_integration_win.py`: `register`/`unregister`/`notify_shell` stay as they are; `set_registered` wraps them.
- `src/clipper/ui/about_dialog.py`: it keeps taking `ffmpeg_version: str | None`.
- `src/clipper/ui/theme.py`, `src/clipper/platform/settings.py`, `src/clipper/core/session.py`.
- `packaging/` (the installer runs `--register-explorer`/`--unregister-explorer`; their behaviour and exit codes must stay the same), `.github/`.
- Existing tests: `tests/unit/test_locate.py`, `tests/unit/test_cli.py`, `tests/unit/test_shell_integration.py`, `tests/ui/test_settings_dialog.py`, `tests/integration/test_self_test_cli.py`, `tests/ui/conftest.py`, `tests/support/*`. They must pass **unchanged**.
- Start-up order in `run_gui` (single instance, logging, settings, translators) beyond the lines named in the steps.

## Git workflow

- Branch: `chore/29-ffmpeg-readiness-settings-explorer`.
- **Do not commit, push or open a PR.** The owner commits (GPG-signed) from commands the reviewer hands over. Leave your changes in the working tree.
- For reference, commit messages here are one imperative sentence with no prefix, e.g. `Let one module own the Range's time fields and commit them into the Session`.

## Steps

### Step 0: Drift check and baseline

Run the drift check from the header. Then run the full gate (all five commands in the table) and write down the pytest totals.

**Verify**: the drift check prints nothing; the gate is green (pytest 503 passed, 5 skipped at `a127338`; if the counts differ but everything passes, note the new baseline and continue).

### Step 1: Create `core/ffmpeg/readiness.py`

Create `src/clipper/core/ffmpeg/readiness.py` with exactly this interface (bodies may differ in style, behaviour must not):

```python
"""Whether the located FFmpeg can be used (F13, F14): it runs, and it is 6.0 or newer.

``check`` runs ``ffmpeg -version`` once. The app and ``--self-test`` both call it, so the
self-test refuses the same FFmpeg the app refuses. Core reports a state, not text: the
UI words the banner.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from clipper.core.ffmpeg.locate import (
    FfmpegTools,
    Located,
    is_supported_version,
    parse_ffmpeg_version,
)
from clipper.core.ffmpeg.process import Completed, run_sync

log = logging.getLogger(__name__)

Run = Callable[[Sequence[str]], Completed]


class FfmpegState(Enum):
    READY = "ready"
    NOT_FOUND = "not_found"
    DOES_NOT_RUN = "does_not_run"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class Readiness:
    state: FfmpegState
    searched: tuple[str, ...]  # where locate() looked, for the "not found" banner
    ffmpeg: Path | None = None  # the located binary; None only when NOT_FOUND
    tools: FfmpegTools | None = None  # set only when READY
    version: tuple[int, int] | None = None  # None for git builds and when it didn't run
    label: str | None = None  # the version as `ffmpeg -version` names it

    @property
    def version_text(self) -> str | None:
        """``"5.1"`` for (5, 1)."""
        return None if self.version is None else f"{self.version[0]}.{self.version[1]}"

    @property
    def about_label(self) -> str | None:
        """The FFmpeg line in About: the label, marked when the version is refused."""
        if self.label is None or self.state is not FfmpegState.UNSUPPORTED:
            return self.label
        return f"{self.label} (unsupported)"


def _run_version(argv: Sequence[str]) -> Completed:
    return run_sync(argv, timeout_s=15)


def check(located: Located, run: Run = _run_version) -> Readiness:
    """Run the located ffmpeg once and decide whether the app may use it."""
    if located.tools is None:
        return Readiness(FfmpegState.NOT_FOUND, located.searched)
    ffmpeg = located.tools.ffmpeg
    result = run([str(ffmpeg), "-version"])
    if result.exit_code != 0:
        log.warning("ffmpeg -version failed: %s", result.stderr[-500:])
        return Readiness(FfmpegState.DOES_NOT_RUN, located.searched, ffmpeg)
    output = result.stdout.decode("utf-8", "replace")
    version = parse_ffmpeg_version(output)
    words = output.split(maxsplit=3)  # "ffmpeg version n8.1.3-23-g5c4f5744cd Copyright …"
    label = words[2] if len(words) > 2 else None
    if not is_supported_version(version):
        log.warning("unsupported FFmpeg version %s at %s", version, ffmpeg)
        return Readiness(
            FfmpegState.UNSUPPORTED, located.searched, ffmpeg, version=version, label=label
        )
    log.info("ffmpeg %s at %s", version, ffmpeg)
    return Readiness(
        FfmpegState.READY, located.searched, ffmpeg, located.tools, version, label
    )
```

This reproduces `_usable_tools` exactly:
- the same command and the same 15 s timeout;
- the same exit-code test (`!= 0`, so `None` counts as "does not run");
- the same label parsing;
- the same About label, including `"<label> (unsupported)"`, and `None` when there is no label;
- the same log lines.

Write `tests/unit/test_ffmpeg_readiness.py` now (cases in "Test plan" §1). Copy the header style of `tests/unit/test_locate.py`: `require("clipper.core.ffmpeg.readiness", phase=1)`, and also `require("clipper.core.ffmpeg.locate", phase=1)` and `require("clipper.core.ffmpeg.process", phase=1)` for `Located`, `FfmpegTools` and `Completed`.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/unit/test_ffmpeg_readiness.py tests/unit/test_architecture.py` → all pass. `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe src/clipper/core/ffmpeg/readiness.py` → 0 errors.

### Step 2: The window words the banner by state; `run_gui` uses `check`

In `src/clipper/ui/main_window.py`:

1. Next to the `locate` import, add `from clipper.core.ffmpeg.readiness import FfmpegState, Readiness`.
2. Replace `set_ffmpeg_search_report` (lines 584–591) with:

```python
    def set_ffmpeg_readiness(self, readiness: Readiness) -> None:
        """Say in the banner why FFmpeg can't be used. The banner shows only when the
        window was built without tools, so a READY readiness changes nothing."""
        if readiness.state is FfmpegState.READY:
            return
        if readiness.state is FfmpegState.UNSUPPORTED:
            text = self.tr(
                "FFmpeg at {path} is version {version}, but Clipper Pro needs 6.0 or newer, "
                "so cutting is disabled. Put a newer ffmpeg and ffprobe in the “ffmpeg” "
                "folder next to the app, or set CLIPPER_FFMPEG_DIR."
            ).format(path=readiness.ffmpeg, version=readiness.version_text)
        elif readiness.state is FfmpegState.DOES_NOT_RUN:
            text = self.tr(
                "FFmpeg at {path} does not run, so cutting is disabled. Put a working "
                "ffmpeg and ffprobe in the “ffmpeg” folder next to the app, or set "
                "CLIPPER_FFMPEG_DIR."
            ).format(path=readiness.ffmpeg)
        else:
            text = self._not_found_text(readiness.searched)
        self.banner.setText(text)

    def _not_found_text(self, searched: Sequence[str]) -> str:
        text = self.tr(
            "FFmpeg was not found, so cutting is disabled. Put ffmpeg and ffprobe in the "
            "“ffmpeg” folder next to the app, or set CLIPPER_FFMPEG_DIR."
        )
        if searched:
            text += "\n" + self.tr("Looked in: {places}").format(places=", ".join(searched))
        return text
```

   The "not found" source strings must stay **byte-for-byte identical** (curly quotes `“ffmpeg”` included), so their existing translations still match.
3. In `_build`, replace `self.set_ffmpeg_search_report(())` with `self.banner.setText(self._not_found_text(()))`.
4. In `_blocking_reason`, replace `self.tr("FFmpeg was not found.")` with `self.tr("Cutting needs a working FFmpeg.")`.

In `src/clipper/main.py`:

1. Delete `_usable_tools` entirely.
2. In `run_gui`, add `from clipper.core.ffmpeg import readiness` to its local imports (keep the import inside `run_gui`; it pulls in Qt, and `main.py` imports Qt lazily on purpose).
3. Replace `tools, notes, ffmpeg_version = _usable_tools(find_ffmpeg())` with:
   ```python
   ffmpeg = readiness.check(find_ffmpeg())
   tools = ffmpeg.tools
   ```
4. Replace `window.set_ffmpeg_search_report(notes)` with `window.set_ffmpeg_readiness(ffmpeg)`.
5. In `open_about`, pass `ffmpeg.about_label` where `ffmpeg_version` was passed.
6. Remove top-level imports that are now unused (`FfmpegTools`, `is_supported_version`, `parse_ffmpeg_version`). Keep `Located`, `candidate_dirs` and `locate`; `find_ffmpeg` uses them.

Add the three banner tests to `tests/ui/test_main_window.py` ("Test plan" §2).

**Verify**:
- `git grep -n "set_ffmpeg_search_report\|_usable_tools" -- src tests` → no output.
- `.venv\Scripts\python.exe -m pytest -q tests/ui/test_main_window.py` → all pass, including the three new tests.
- `.venv\Scripts\python.exe -m ruff check src/clipper/main.py src/clipper/ui/main_window.py` → `All checks passed!`.

### Step 3: The self-test refuses what the app refuses

In `src/clipper/selftest.py`:

1. Add `from clipper.core.ffmpeg import readiness` (keep the existing `jobs, probe` import on its line, or merge into `from clipper.core.ffmpeg import jobs, probe, readiness`), and `from clipper.core.ffmpeg.readiness import FfmpegState, Readiness`.
2. Define `Check = Callable[[Located], Readiness]` next to `Report`.
3. Change `run`:

```python
def run(located: Located, report: Report = print, *, check: Check = readiness.check) -> int:
    """Return 0 when every step passed, 1 otherwise."""
    _app = QCoreApplication.instance() or QCoreApplication([])
    ffmpeg = check(located)  # after the app exists: it runs ffmpeg through QProcess
    if ffmpeg.tools is None:
        for line in _refusal(ffmpeg):
            report(line)
        return 1
    tools = ffmpeg.tools
    report(f"ffmpeg:  {tools.ffmpeg}")
    report(f"ffprobe: {tools.ffprobe}")
    work = Path(tempfile.mkdtemp(prefix="clipper-selftest-"))
    try:
        _check(tools, work, report)
        _check_library_isolation(tools, report)
    ...  # the rest of run() unchanged


def _refusal(ffmpeg: Readiness) -> list[str]:
    if ffmpeg.state is FfmpegState.UNSUPPORTED:
        return [f"FAIL: {ffmpeg.ffmpeg} is FFmpeg {ffmpeg.version_text}; 6.0 or newer is needed"]
    if ffmpeg.state is FfmpegState.DOES_NOT_RUN:
        return [f"FAIL: {ffmpeg.ffmpeg} does not run"]
    return ["FAIL: ffmpeg/ffprobe not found. Searched:", *(f"  {p}" for p in ffmpeg.searched)]
```

   The "not found" lines are the same as today. Update the module docstring's first sentence after the title, so it says the self-test checks that FFmpeg runs and is a supported version. Example: "It locates FFmpeg and checks that it runs and is 6.0 or newer, generates …".
4. `main()` in `main.py` stays `return selftest.run(find_ffmpeg())`. Do **not** call `readiness.check` in `main()` (Decision 3).

Write `tests/unit/test_selftest.py` ("Test plan" §3).

**Verify**:
- `.venv\Scripts\python.exe -m pytest -q tests/unit/test_selftest.py tests/integration/test_self_test_cli.py` → all pass.
- `.venv\Scripts\python.exe -m clipper --self-test` → last line `self-test OK`.

### Step 4: One `set_registered` for the Explorer menu

Create `src/clipper/ui/explorer_menu.py`:

```python
"""Turning the Explorer menu entries on or off (F20), for the CLI flags and Settings.

The label is translated here, so it lives in ``ui``. Explorer is told about the change
even when the registry refused part of it: a half-written change is still a change.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication

from clipper.platform import shell_integration_win as shell


def set_registered(registry: shell.Registry, wanted: bool, exe: Path) -> None:
    """Register ``exe`` (or remove our entries), then notify the shell. Raises the
    registry's ``OSError``; the caller reports it."""
    try:
        if wanted:
            label = QCoreApplication.translate("Explorer", "Open in Clipper Pro")
            shell.register(registry, exe, label)
        else:
            shell.unregister(registry)
    finally:
        shell.notify_shell()
```

Keep `shell.register` / `shell.unregister` / `shell.notify_shell` as **module-attribute** calls (`shell.x(...)`), not `from … import notify_shell`, so the tests can monkeypatch `shell.notify_shell`.

In `main.py`, `explorer_integration` keeps its two early `return 2` checks, the `QCoreApplication` and translator set-up, and its messages. Replace the `try/except/finally` block with:

```python
    from clipper.ui.explorer_menu import set_registered
    ...
    try:
        set_registered(shell.WinRegistry(), register, shell.running_executable())
    except OSError as exc:
        print(f"Could not change the registry: {exc}", file=sys.stderr)
        return 1
    return 0
```

(Put the import with the function's other local imports.)

In `settings_dialog.py`, `_apply_explorer_integration` keeps its two early returns and replaces the `try/except/finally` with:

```python
        try:
            set_registered(self.registry, wanted, self.exe)
        except OSError as exc:
            log.warning("could not change the Explorer integration: %s", exc)
            QMessageBox.warning(
                self,
                self.tr("Explorer menu"),
                self.tr("Could not change the Explorer menu:\n{error}").format(error=exc),
            )
```

Add `from clipper.ui.explorer_menu import set_registered` at the top. Remove the `QCoreApplication` import if nothing else in the file uses it (ruff will tell you).

Write `tests/ui/test_explorer_menu.py` ("Test plan" §4).

**Verify**:
- `git grep -n "notify_shell()" -- src ":!src/clipper/platform/shell_integration_win.py"` → exactly one line, in `src/clipper/ui/explorer_menu.py`.
- `.venv\Scripts\python.exe -m pytest -q tests/ui/test_explorer_menu.py tests/ui/test_settings_dialog.py tests/unit/test_cli.py tests/unit/test_shell_integration.py` → all pass.

### Step 5: Applying accepted settings

In `src/clipper/ui/settings_dialog.py`:

1. Add, above `class SettingsDialog`:

```python
@dataclass(frozen=True)
class SettingsChanges:
    """What an accepted dialog changed that the running app has to act on."""

    theme_changed: bool
    mode_changed: bool
    restart_required: bool
```

   (Add `from dataclasses import dataclass`.)
2. Add a method on `SettingsDialog`, after `accept`:

```python
    def changes(self) -> SettingsChanges:
        return SettingsChanges(self.theme_changed, self.mode_changed, self.restart_required)
```

3. Update the module docstring's second paragraph: applying a change is `clipper.ui.apply_settings`'s job, and `changes()` says what to apply.

Create `src/clipper/ui/apply_settings.py`:

```python
"""Applying what the Settings dialog changed to the running app (F22, F23).

Theme and default cut mode change live; language and thumbnails need a restart,
which the user is asked about.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from clipper import APP_NAME
from clipper.core.session import Session
from clipper.platform.settings import AppSettings
from clipper.ui.settings_dialog import SettingsChanges
from clipper.ui.theme import ThemeMode, apply_theme


def apply_changes(
    changes: SettingsChanges,
    settings: AppSettings,
    *,
    app: QApplication,
    session: Session,
    ask_restart: Callable[[], bool],
) -> bool:
    """Apply what can change live. Return True when the user wants to restart now."""
    if changes.theme_changed:
        apply_theme(app, ThemeMode(settings.theme))
    # The default is for the next start; a clip that is already open keeps its mode.
    if changes.mode_changed and session.source is None:
        session.set_mode(settings.default_mode)
    return changes.restart_required and ask_restart()


def confirm_restart(parent: QWidget) -> bool:
    answer = QMessageBox.question(
        parent,
        APP_NAME,
        QCoreApplication.translate("Settings", "Restart Clipper Pro now to apply the changes?"),
    )
    return answer == QMessageBox.StandardButton.Yes
```

Call `apply_theme` as a module-level name (as written), so tests can monkeypatch `apply_settings.apply_theme`.

In `main.py` `run_gui`, add `from clipper.ui.apply_settings import apply_changes, confirm_restart` to the local imports and replace `open_settings` with:

```python
    def open_settings() -> None:
        nonlocal restart
        dialog = SettingsDialog(settings, registry=registry, exe=exe, parent=window)
        accepted = dialog.exec()
        dialog.deleteLater()
        if accepted and apply_changes(
            dialog.changes(),
            settings,
            app=app,
            session=session,
            ask_restart=lambda: confirm_restart(window),
        ):
            restart = True
            window.close()  # Settings is disabled during a cut, so this closes now
```

Remove imports that ruff reports as unused in `run_gui` (at least `QCoreApplication` from the `PySide6.QtCore` line). Keep `QMessageBox` (used by `show_error`) and `ThemeMode, apply_theme` (used at start-up, line 215).

Write `tests/ui/test_apply_settings.py` ("Test plan" §5).

**Verify**:
- `git grep -n "translate(" -- src/clipper/main.py` → no output.
- `.venv\Scripts\python.exe -m pytest -q tests/ui/test_apply_settings.py tests/ui/test_settings_dialog.py` → all pass.

### Step 6: Translations

1. In `scripts/translations.py` `update()`, delete the comment `# main.py holds the Explorer menu label, which the installer writes via the app.` and change the file list to the UI files only:
   `files = sorted(str(p) for p in (SOURCES / "ui").rglob("*.py"))`.
2. Run `.venv\Scripts\python.exe scripts/translations.py update`.
3. In `src/clipper/i18n/clipper_pl.ts`, fill in the new entries (replace each `<translation type="unfinished"></translation>` with the text below, without the `type` attribute):

| Context | Source | Polish translation |
|---|---|---|
| `MainWindow` | `FFmpeg at {path} is version {version}, but Clipper Pro needs 6.0 or newer, so cutting is disabled. Put a newer ffmpeg and ffprobe in the “ffmpeg” folder next to the app, or set CLIPPER_FFMPEG_DIR.` | `FFmpeg ({path}) ma wersję {version}, a Clipper Pro wymaga 6.0 lub nowszej, więc przycinanie jest wyłączone. Umieść nowszy ffmpeg i ffprobe w folderze „ffmpeg” obok aplikacji albo ustaw CLIPPER_FFMPEG_DIR.` |
| `MainWindow` | `FFmpeg at {path} does not run, so cutting is disabled. Put a working ffmpeg and ffprobe in the “ffmpeg” folder next to the app, or set CLIPPER_FFMPEG_DIR.` | `FFmpeg ({path}) nie uruchamia się, więc przycinanie jest wyłączone. Umieść działający ffmpeg i ffprobe w folderze „ffmpeg” obok aplikacji albo ustaw CLIPPER_FFMPEG_DIR.` |
| `MainWindow` | `Cutting needs a working FFmpeg.` | `Przycinanie wymaga działającego FFmpeg.` |

4. In `src/clipper/i18n/clipper_en.ts`, fill in the same three entries with the source text verbatim.
5. Check that nothing else changed in meaning. The diff of both `.ts` files must show only:
   - location changes;
   - the three new messages;
   - the removal of `FFmpeg was not found.`;
   - the `Explorer` and `Settings` contexts' locations moving to `ui/explorer_menu.py` and `ui/apply_settings.py`.

   The `Explorer` translation `Otwórz w Clipper Pro` and the `Settings` translation `Uruchomić Clipper Pro ponownie, aby zastosować zmiany?` must still be present.

**Verify**:
- `grep -c 'type="unfinished"' src/clipper/i18n/clipper_pl.ts src/clipper/i18n/clipper_en.ts` → `0` for both.
- `grep -c "Otwórz w Clipper Pro\|aby zastosować zmiany" src/clipper/i18n/clipper_pl.ts` → `2` or more.
- `.venv\Scripts\python.exe -m pytest -q tests/ui/test_i18n.py` → all pass.

### Step 7: Module map

In `REBUILD_PLAN.md` §3.1 (the layout block), add three lines in the matching places, aligned like their neighbours:

- under `ffmpeg/`, after `locate.py`: `readiness.py        does the located ffmpeg run, and is it 6.0+? one check for the app and --self-test`
- under `ui/`, after `settings_dialog.py`: `apply_settings.py     applies an accepted Settings dialog: theme, default mode, restart prompt`
- under `ui/`, after that: `explorer_menu.py      set_registered(): Explorer menu on/off + shell notify, for the CLI and Settings`

**Verify**: `git diff --stat REBUILD_PLAN.md` → 3 insertions, 0 deletions.

### Step 8: Full gate

First run `.venv\Scripts\python.exe -m ruff format <each file you created or changed under src/ and tests/>`. Format only those files, never the whole repository. Then run all five gate commands from the table.

**Verify**: all green; pytest passes with the baseline count plus the new tests (about 25 more; report the exact number).

## Test plan

Every new test carries `@pytest.mark.req(...)` with the IDs given. Use plain asserts, as the neighbouring test files do.

**§1. `tests/unit/test_ffmpeg_readiness.py`** (header like `tests/unit/test_locate.py`). Build `Located(FfmpegTools(Path("/x/ffmpeg"), Path("/x/ffprobe")), ("A", "B"))`. No real files are needed, because `check` only calls `run`. Write a helper `fake_run(code, stdout)` that records the argv it receives and returns `Completed(code, stdout.encode(), b"boom")`.

1. `test_nothing_located_is_not_found` (F13, A10): `Located(None, ("A", "PATH"))` → `state NOT_FOUND`, `searched == ("A", "PATH")`, `tools is None`, `ffmpeg is None`, and `run` is never called.
2. `test_ffmpeg_that_fails_is_does_not_run` (F14): exit code 1 → `DOES_NOT_RUN`, `ffmpeg == Path("/x/ffmpeg")`, `tools is None`, `about_label is None`.
3. `test_ffmpeg_that_cannot_start_is_does_not_run` (F14): exit code `None` → `DOES_NOT_RUN`.
4. `test_old_ffmpeg_is_unsupported` (F14): stdout `"ffmpeg version 5.1.2 Copyright (c) 2000-2022\n"` → `UNSUPPORTED`, `tools is None`, `version == (5, 1)`, `version_text == "5.1"`, `about_label == "5.1.2 (unsupported)"`.
5. `test_supported_ffmpeg_is_ready` (F14): stdout `"ffmpeg version n8.1.3-23-g5c4f5744cd Copyright (c) 2000-2026\n"` → `READY`, `tools == located.tools`, `version == (8, 1)`, `about_label == "n8.1.3-23-g5c4f5744cd"`.
6. `test_git_build_is_given_the_benefit_of_the_doubt` (F14): stdout `"ffmpeg version N-118000-g1234abcd Copyright (c) 2000-2025\n"` → `READY`, `version is None`.
7. `test_check_runs_ffmpeg_version_once` (F14): after a READY check, the recorded argv list is exactly `[[str(Path("/x/ffmpeg")), "-version"]]`.

**§2. `tests/ui/test_main_window.py`** (add after `test_missing_ffmpeg_shows_a_banner_not_a_modal`; use `harness(tools_found=False)` and `h.child("ffmpegMissingBanner").text()`). Get `readiness = require("clipper.core.ffmpeg.readiness", phase=2)` at module level next to the other `require` lines, and `locate`'s `FfmpegTools` via the same mechanism if you need it.

1. `test_banner_names_the_places_searched` (F13, A10): `set_ffmpeg_readiness(Readiness(NOT_FOUND, ("C:\\one", "PATH")))` → the text contains `"not found"` and `"C:\\one, PATH"`.
2. `test_banner_says_when_ffmpeg_is_too_old` (F13, F14): `Readiness(UNSUPPORTED, (), ffmpeg=Path("C:/old/ffmpeg.exe"), version=(5, 1), label="5.1.2")` → the text contains `"5.1"`, `"6.0 or newer"` and `str(Path("C:/old/ffmpeg.exe"))`, and **does not** contain `"not found"`.
3. `test_banner_says_when_ffmpeg_does_not_run` (F13, F14): `Readiness(DOES_NOT_RUN, (), ffmpeg=Path("C:/bad/ffmpeg.exe"))` → the text contains `"does not run"` and the path, and does not contain `"not found"`.

The harness installs no translator, so the texts are the English sources.

**§3. `tests/unit/test_selftest.py`** (header: `selftest = require("clipper.selftest", phase=1)`, plus `readiness`, `locate` and `process` via `require`). Collect `report` lines into a list. **Every test here takes the `qapp` fixture** (pytest-qt), even though it doesn't use it. `selftest.run` creates a bare `QCoreApplication` when no application exists yet. If that happens first in the session, the later UI tests can't get a `QApplication`, and the whole UI suite breaks.

1. `test_self_test_refuses_an_ffmpeg_the_app_refuses` (F24, F14): call `selftest.run(located, lines.append, check=lambda loc: readiness.check(loc, run=<fake returning exit 0 and "ffmpeg version 5.1.2 Copyright">))` → returns `1`; one line starts with `"FAIL:"` and contains `"6.0 or newer"`; no line starts with `"ffmpeg:"` (it stopped before running anything).
2. `test_self_test_reports_an_ffmpeg_that_does_not_run` (F24): fake exit code 1 → returns `1`, and a `"FAIL:"` line contains `"does not run"`.
3. `test_self_test_lists_the_places_searched` (F24, A10): `Located(None, ("A", "PATH"))` with the default `check` → returns `1`, and `lines == ["FAIL: ffmpeg/ffprobe not found. Searched:", "  A", "  PATH"]`.

**§4. `tests/ui/test_explorer_menu.py`** (`pytestmark = [pytest.mark.phase(4)]`; `shell = require("clipper.platform.shell_integration_win", phase=4)`, `menu = require("clipper.ui.explorer_menu", phase=4)`; `MemoryRegistry` from `tests.support.fakes`; `EXE = Path(r"C:\Apps\Clipper Pro\ClipperPro.exe")`). A fixture takes `qapp` and `monkeypatch`, replaces `shell.notify_shell` with a counter, and returns the counter.

1. `test_set_registered_adds_the_menu_and_notifies` (F20): `set_registered(reg, True, EXE)` → `shell.status(reg, EXE) is REGISTERED`, `reg.get_value(shell.context_menu_key(".mp4"), "") == "Open in Clipper Pro"`, notified once.
2. `test_set_registered_removes_the_menu_and_notifies` (F20): register first with `shell.register(reg, EXE, "x")`, then `set_registered(reg, False, EXE)` → `NOT_REGISTERED`, notified once.
3. `test_a_registry_error_is_raised_and_the_shell_still_notified` (F20): a `MemoryRegistry` subclass whose `set_value` raises `OSError("denied")` → `pytest.raises(OSError)` around `set_registered(reg, True, EXE)`, and notified once.

**§5. `tests/ui/test_apply_settings.py`** (`pytestmark = [pytest.mark.phase(5)]`; `require` `clipper.ui.apply_settings`, `clipper.ui.settings_dialog`, `clipper.platform.settings`, `clipper.core.session` and `clipper.ui.theme` with `phase=5`; `media_info` from `tests.support.builders`). Fixtures:
- `settings = AppSettings(tmp_path / "settings.ini")`;
- a fresh `Session()`;
- `qapp`;
- `themes`, a list that `monkeypatch.setattr(apply_settings, "apply_theme", lambda app, mode: themes.append(mode))` records into, so the real palette is never changed.

Build `SettingsChanges(...)` directly; no dialog is needed.

1. `test_a_changed_theme_is_applied_now` (F22): `settings.theme = "dark"`; changes `(True, False, False)` → `themes == [ThemeMode.DARK]`; the return value is `False`.
2. `test_an_unchanged_theme_is_left_alone` (F22): changes `(False, False, False)` → `themes == []`.
3. `test_a_new_default_mode_applies_when_nothing_is_open` (F23): `settings.default_mode = CutMode.ACCURATE`; changes `(False, True, False)` → `session.mode is CutMode.ACCURATE`.
4. `test_an_open_clip_keeps_its_mode` (F23): `session.load(tmp_path / "film.mp4", media_info(100.0))`, remember `before = session.mode`, set `settings.default_mode` to the **other** `CutMode`; changes `(False, True, False)` → `session.mode is before`.
5. `test_restart_is_asked_only_when_needed` (F23): with `restart_required=False` and an `ask_restart` that appends to a list and returns True → returns `False` and the list stays empty.
6. `test_restart_follows_the_answer` (F23): `restart_required=True`; `ask_restart=lambda: True` → `True`; `ask_restart=lambda: False` → `False`.

## Done criteria

ALL must hold:

- [ ] The gate is green: ruff check, ruff format --check, pyright (0 errors), pytest (baseline + new tests, all pass), `python -m clipper --self-test` ends with `self-test OK`.
- [ ] `git grep -n "notify_shell()" -- src ":!src/clipper/platform/shell_integration_win.py"` → exactly one line, `src/clipper/ui/explorer_menu.py`.
- [ ] `git grep -n "_usable_tools\|set_ffmpeg_search_report\|is_supported_version\|parse_ffmpeg_version" -- src/clipper/main.py src/clipper/ui` → no output.
- [ ] `git grep -n "translate(\|QMessageBox.question\|apply_theme(app, ThemeMode(settings.theme))" -- src/clipper/main.py` → exactly one line: the start-up `apply_theme(app, ThemeMode(settings.theme))`.
- [ ] `git grep -n "readiness.check\|check(located)" -- src/clipper/main.py src/clipper/selftest.py` → `run_gui` and `selftest.run` both call it.
- [ ] `grep -c 'type="unfinished"' src/clipper/i18n/clipper_pl.ts src/clipper/i18n/clipper_en.ts` → `0` and `0`.
- [ ] The new test files exist and pass: `tests/unit/test_ffmpeg_readiness.py` (7), `tests/unit/test_selftest.py` (3), `tests/ui/test_explorer_menu.py` (3), `tests/ui/test_apply_settings.py` (6), plus 3 new tests in `tests/ui/test_main_window.py`.
- [ ] `git diff --stat a127338 -- tests/unit/test_locate.py tests/unit/test_cli.py tests/unit/test_shell_integration.py tests/ui/test_settings_dialog.py tests/integration tests/support tests/ui/conftest.py` → no output (unchanged).
- [ ] `git status` lists only files from the "In scope" list.

## STOP conditions

Stop and report back (don't improvise) if:

- The code at the locations in "Current state" doesn't match the excerpts (drift).
- Any of the out-of-scope tests needs a change to pass. That means behaviour changed that this plan says must not change. The tests in question are `test_locate.py`, `test_cli.py`, `test_shell_integration.py`, `test_settings_dialog.py`, `test_self_test_cli.py` and `test_i18n.py` (apart from the `.ts` fill-in).
- `tests/unit/test_architecture.py` fails. A dependency rule would be broken, for example if `readiness.py` seemed to need something from `ui` or `platform`.
- `scripts/translations.py update` drops or changes an existing translation other than `FFmpeg was not found.`, or lupdate fails to pick up the strings in `ui/explorer_menu.py` / `ui/apply_settings.py` (the `Explorer` or `Settings` context disappears from the `.ts` files).
- `--self-test` fails after Step 3 while it passed in Step 0.
- You find another caller of `_usable_tools`, `set_ffmpeg_search_report` or `SettingsDialog._apply_explorer_integration` outside the files in scope.
- A step's verification fails twice after a reasonable fix attempt.

## Maintenance notes

- **The version gate has one home now.** `check` decides, and `MIN_MAJOR_VERSION` in `locate.py` holds the number. The literal "6.0" also appears in the banner string (`main_window.py`) and the self-test refusal (`selftest.py`). If the minimum changes, update both, plus the Polish translation.
- **About's `" (unsupported)"` suffix** is carried over unchanged from `main.py` and isn't translated. To translate it, have `AboutDialog` take the `Readiness` (or its state) and word it there. That is a follow-up, not part of this plan.
- **Linux (#7):** `set_registered` is Windows-only in practice. `run_gui` passes `registry=None` off Windows, and the CLI refuses with exit code 2 before calling it. `readiness.check` is platform-neutral and is what a Linux build should use to explain a missing or old system FFmpeg.
- **Review focus:**
  - the `finally: notify_shell()` in `set_registered`, both on success and on `OSError`;
  - `selftest.run` calls `check` only after the `QCoreApplication` exists;
  - `open_settings` still closes the window only after a "Yes";
  - the "not found" source strings are byte-identical to before (their Polish translation must still apply).
- **Manual check before merge** (for the PR):
  - start the app with `CLIPPER_FFMPEG_DIR` pointing at a folder holding empty `ffmpeg.exe` and `ffprobe.exe` files. The banner should say the FFmpeg "does not run", and `--self-test` should print `FAIL: … does not run`;
  - with the normal FFmpeg, change the theme in Settings: it applies at once;
  - change the language: the restart prompt appears, and "Yes" restarts;
  - with the built app, tick and untick the Explorer menu option.
