# Plan 012: A settings dialog changes language, theme, default cut mode, thumbnails and Explorer integration

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat b35424a..HEAD -- src/clipper/ui src/clipper/main.py src/clipper/i18n tests/ui`
> Plans 010 and 011 legitimately add `platform/settings.py` and change `ui/theme.py` and `main_window.py`'s style handling.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED (start-up wiring, restart)
- **Depends on**: plans/010-app-settings-store.md, plans/011-themes.md
- **Category**: direction (Phase 5)
- **Planned at**: commit `b35424a`, 2026-10-24

## Why this matters

1.1.0-beta.1's notes promise a settings window in the next beta. Users can't choose the language (it always follows the system), the theme or the starting cut mode. Thumbnails are hard-wired off (`THUMBNAILS_ENABLED = False`). The Explorer menu can only be changed by the installer or by `--register-explorer`.

## Current state

- `tests/ui/test_settings_dialog.py` (phase 5) expects:
  - `SettingsDialog(settings, registry=…, exe=Path)` with children named `languageCombo`, `themeCombo` and `modeCombo` (item data "system"/"pl"/"en", "system"/"light"/"dark" and `CutMode` members), plus `explorerIntegrationCheck`;
  - `accept()` saves and `reject()` saves nothing;
  - `restart_required` is True after a language change;
  - with a `MemoryRegistry`, ticking the Explorer check and accepting registers `exe`, which `shell.status(registry, exe)` reports as `REGISTERED`;
  - with `registry=None`, the Explorer check is absent or hidden.
- `src/clipper/platform/shell_integration_win.py`:
  - `register(registry, exe, label)`, `unregister(registry)`, `status(registry, exe) -> IntegrationStatus`;
  - `WinRegistry()`, `running_executable()`, `notify_shell()`.
  - It's pure apart from `WinRegistry`, so it imports on any OS.
- `src/clipper/main.py`:
  - `explorer_integration()` (lines ~85-112) shows the label pattern: `QCoreApplication.translate("Explorer", "Open in Clipper Pro")`. Reuse the same context and string so the existing translation applies.
  - `run_gui` builds `dirs = data_dirs(...)`, chooses the language with `i18n.system_language()`, installs translators, and builds `MainWindow(session=Session(), …, thumbnails=ThumbnailService(...) if tools and THUMBNAILS_ENABLED else None)`. `THUMBNAILS_ENABLED = False` is at the top of the file.
  - `is_frozen()` exists. Registering in dev would point Explorer at `python.exe`, and the CLI refuses that.
- `MainWindow` (`src/clipper/ui/main_window.py`) has no menu bar. Its collaborators are injected, and tests build it through `tests/ui/conftest.py::harness`, which must keep working without new arguments.
- `Session.load` keeps the cut mode ("The cut mode is kept"), so the default mode means the mode the app starts in. After OK in the dialog it also becomes the current mode, unless a cut is running.
- Translations: `scripts/translations.py update` rescans `ui/*.py` and `main.py` into `src/clipper/i18n/clipper_{pl,en}.ts`, and `… build` compiles them. Every new string must be translated in both files: Polish in `clipper_pl.ts`, and in `clipper_en.ts` the translation equals the source text. No entry may be left with `type="unfinished"`. The phase-5 test `test_english_catalogue_is_complete` checks the English file.
- UI string style: sentence case, "…" for actions that open a dialog, and `self.tr()` everywhere. Exemplar: `main_window.py` `_build`.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Dialog tests | `CLIPPER_PHASE=5 uv run pytest -q tests/ui/test_settings_dialog.py tests/ui/test_i18n.py` | all pass |
| Translations | `uv run python scripts/translations.py update` then edit, then `… build` | exit 0 |
| Gate | `uv run ruff check . ; uv run ruff format --check . ; uv run pyright ; uv run pytest -q` | exit 0 |

## Scope

**In scope:** `src/clipper/ui/settings_dialog.py` (create), `src/clipper/ui/main_window.py` (menu bar and signals only), `src/clipper/main.py`, `src/clipper/i18n/*.ts`, `tests/ui/test_settings_dialog.py`, `tests/ui/test_main_window.py` (add tests only).
**Out of scope:** the About dialog (plan 013; the menu entry is added here and emits a signal), and thumbnail speed.

## Steps

### Step 1: `SettingsDialog`
A `QDialog` with a `QFormLayout`:
- Language: system / Polski / English. The language names are not translated; "System default" is.
- Theme: system / light / dark.
- Default cut mode: the same two labels as the main window's mode combo.
- A "Show thumbnails on the timeline (slow on 4K videos)" check, named `thumbnailsCheck`.
- An "Add “Open in Clipper Pro” to the Explorer menu" check, named `explorerIntegrationCheck`. Create it only when `registry is not None`, initialised from `status(registry, exe) is REGISTERED`.
- A note label: "Language and thumbnails change after a restart."
- `QDialogButtonBox` with OK and Cancel.

`accept()` writes the changed values into `settings`, then `sync()`. If the Explorer check changed: register with `label = QCoreApplication.translate("Explorer", "Open in Clipper Pro")`, or unregister, then `notify_shell()`. An `OSError` shows a warning and still closes. Set `self.restart_required` when the language or thumbnails changed. Also expose `theme_changed` and `mode_changed` attributes (bools) so the caller knows what to apply live.

**Verify**: `CLIPPER_PHASE=5 uv run pytest -q tests/ui/test_settings_dialog.py` → 5 pass.

### Step 2: Menu bar on `MainWindow`
- Signals: `settings_requested = Signal()`, `about_requested = Signal()`, `log_folder_requested = Signal()`.
- Menus:
  - "&File": "&Open video…" (Ctrl+O, the existing `_choose_source`; remove the duplicate `QKeySequence.StandardKey.Open` shortcut from `_install_shortcuts` so Ctrl+O isn't ambiguous), "&Settings…" (Ctrl+,), a separator, "&Quit" (Ctrl+Q, calls `close()`).
  - "&Help": "Open the log folder", "&About Clipper Pro".
- Give the actions object names (`settingsAction`, `aboutAction`) for tests.
- While a cut runs, disable Settings (`_refresh_actions`).

**Verify**: `uv run pytest -q tests/ui/test_main_window.py` → all pass. Ctrl+O still opens (an existing test covers this).

### Step 3: Wiring in `main.py`
- `settings = AppSettings(dirs.settings_file)` right after `data_dirs`.
- `language = settings.language if settings.language != "system" else i18n.system_language()`.
- `apply_theme(app, ThemeMode(settings.theme))` replaces `app.setStyle("Fusion")`.
- `session = Session()`, then `session.set_mode(settings.default_mode)`.
- Delete `THUMBNAILS_ENABLED` and its comment, and use `settings.thumbnails`.
- `registry = shell.WinRegistry() if sys.platform == "win32" and is_frozen() else None`, and `exe = shell.running_executable() if registry else Path(sys.executable)`.
- `window.settings_requested`:
  1. run `SettingsDialog(settings, registry=registry, exe=exe, parent=window)`;
  2. if accepted: apply the theme if it changed, and set the session mode if it changed and no cut is running;
  3. if `restart_required`: ask "Restart Clipper Pro now to apply the changes?" (Yes/No). On Yes, set `restart = True` and call `window.close()`. `closeEvent` already asks about a running cut, so if the window didn't close, reset `restart`.
- `window.log_folder_requested`: `QDesktopServices.openUrl(QUrl.fromLocalFile(str(dirs.log_dir)))`.
- After `app.exec()` and `instance.close()`: if `restart`, start `QProcess.startDetached(str(exe), [])` when frozen. In dev, use `sys.executable` with `["-m", "clipper"]`. The new process becomes primary because the old server is already closed.

**Verify**: `uv run python -m clipper` → File → Settings… opens. Dark applies live. Switching language to English and accepting the restart reopens the window in English.

### Step 4: Translations
Run `scripts/translations.py update`, fill every new entry in both `.ts` files, then run `build`.

**Verify**: `CLIPPER_PHASE=5 uv run pytest -q tests/ui/test_i18n.py` → all pass. `grep -c 'type="unfinished"' src/clipper/i18n/*.ts` → 0 for both files.

### Step 5: Tests
- `tests/ui/test_settings_dialog.py` (`req("F22", "F23")`):
  - the thumbnails check saves;
  - changing only the theme sets `theme_changed` and not `restart_required`;
  - with a registry that's already registered, the check starts ticked, and unticking unregisters (`req("F20")`).
- `tests/ui/test_main_window.py`: triggering `settingsAction` emits `settings_requested`, and the action is disabled while the fake runner is running (`req("F23")`).

## Done criteria
- [ ] The phase-5 dialog and i18n tests pass.
- [ ] The gate passes.
- [ ] `grep -n THUMBNAILS_ENABLED -r src` finds nothing.

## STOP conditions
- The harness in `tests/ui/conftest.py` would need a new required `MainWindow` argument. Keep every new parameter optional, or report.
- `QProcess.startDetached` relaunch leaves two windows (single-instance race). Report it and fall back to a "Please restart" message.

## Maintenance notes
A new setting touches `AppSettings`, the dialog, `main.py` wiring and both `.ts` files. Live-applied settings go through the `*_changed` flags; everything else sets `restart_required`.
