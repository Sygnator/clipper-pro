# Plan 027: A Settings check adds Clipper Pro to the Linux applications menu and "Open with"

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When done, update the status row for this plan
> in `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 56c328b..HEAD -- src/clipper/platform src/clipper/ui/settings_dialog.py src/clipper/ui/explorer_menu.py src/clipper/main.py src/clipper/i18n tests/ui/test_settings_dialog.py tests/ui/test_explorer_menu.py TEST_PLAN.md GLOSSARY.md README.md`
> Plan 026 changes `main.py`, `platform/reveal.py` and `TEST_PLAN.md`; that is
> expected (it must be done first). For anything else that changed, compare the
> "Current state" excerpts against the live code; on a mismatch, STOP.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED (it reshapes the Settings dialog's constructor and moves four translated strings)
- **Depends on**: plans/026-linux-runtime.md (`launcher_path()`, `APP_ID`, `packaging/linux/clipper.desktop`, requirement `F27`, `clipper_phase = "6"`)
- **Category**: direction
- **Planned at**: commit `56c328b`, 2026-11-09
- **Issue**: #7

## Why this matters

Issue #7 makes Clipper Pro an AppImage for Linux. The owner's decision (2026-11-09): on Linux, integrate with the file manager through a `.desktop` file only, with no Dolphin/Nautilus context actions. A `.desktop` file *inside* an AppImage is invisible to the desktop, though. File managers list an app under "Open with" and in the applications menu only when its `.desktop` file sits in `~/.local/share/applications` (`$XDG_DATA_HOME/applications`). Tools like AppImageLauncher or Gear Lever do that, but most users don't have them. So the owner chose a **Settings check on Linux**, the counterpart of the Windows "Explorer menu" check: ticking it writes `clipper-pro.desktop` (with `Exec=` naming the `.AppImage` file) plus the icon, and unticking removes them. Like the Explorer integration it is per user, needs no root, is reversible, and notices when the entry points at another copy (STALE).

## Current state

- **Windows integration today**:
  - `src/clipper/platform/shell_integration_win.py` holds `IntegrationStatus` (lines 31–34) and imports on every OS:

    ```python
    class IntegrationStatus(Enum):
        NOT_REGISTERED = "not_registered"
        REGISTERED = "registered"
        STALE = "stale"  # partly there, or pointing at another exe
    ```

    plus `register(registry, exe, label)`, `unregister(registry)`, `status(registry, exe)`, `notify_shell()`. `SUPPORTED_EXTENSIONS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")`.
  - `src/clipper/ui/explorer_menu.py` (whole file, 22 lines): `set_registered(registry, wanted, exe)` registers with the translated label `QCoreApplication.translate("Explorer", "Open in Clipper Pro")` or unregisters, then calls `shell.notify_shell()` in a `finally`. `main.explorer_integration` (the `--register-explorer` CLI flag) uses it too; keep that function unchanged.
  - `src/clipper/ui/settings_dialog.py`: the constructor is `SettingsDialog(settings, *, registry: shell.Registry | None, exe: Path, parent=None)`. Lines 94–114 build the check:

    ```python
    self.explorer_check: QCheckBox | None = None
    self._was_registered = False
    if registry is not None:
        current = shell.status(registry, exe)
        self._was_registered = current is shell.IntegrationStatus.REGISTERED
        self.explorer_check = QCheckBox(
            self.tr("Add “Open in Clipper Pro” to the Explorer menu for video files")
        )
        self.explorer_check.setObjectName("explorerIntegrationCheck")
        self.explorer_check.setChecked(self._was_registered)
        form.addRow(self.explorer_check)
        if current is shell.IntegrationStatus.STALE:  # moved, or another copy registered
            stale = QLabel(
                self.tr(
                    "The Explorer menu opens another copy of Clipper Pro. "
                    "Tick this to use this copy instead."
                )
            )
            stale.setObjectName("explorerStaleNote")
            stale.setWordWrap(True)
            form.addRow(stale)
    ```

    `accept()` calls `self._apply_explorer_integration()` (lines 159–173), which does nothing when unchanged, else calls `set_registered(...)` and on `OSError` logs and shows `QMessageBox.warning(self, self.tr("Explorer menu"), self.tr("Could not change the Explorer menu:\n{error}").format(error=exc))`.
  - `src/clipper/main.py` (`run_gui`) builds it:

    ```python
    # Registering the interpreter in dev would point Explorer at python.exe.
    registry = shell.WinRegistry() if sys.platform == "win32" and is_frozen() else None
    exe = launcher_path()          # after plan 026; it was executable_path()
    ...
        dialog = SettingsDialog(settings, registry=registry, exe=exe, parent=window)
    ```

- **Tests that use it**: `tests/ui/test_settings_dialog.py` has a `make(registry=None)` fixture that calls `SettingsDialog(settings, registry=registry, exe=Path(r"C:\Apps\Clipper Pro\ClipperPro.exe"))`. Seven tests touch the check by object name `explorerIntegrationCheck` / `explorerStaleNote`. `test_a_failed_save_is_reported_and_no_restart_is_offered` constructs the dialog directly with `registry=None, exe=...`. `tests/ui/test_explorer_menu.py` tests `set_registered` with `MemoryRegistry` (`tests/support/fakes.py`) and a `notified` fixture that monkeypatches `shell.notify_shell`.
- **Translations**: `src/clipper/i18n/clipper_pl.ts` and `clipper_en.ts` hold the four Explorer strings in the `SettingsDialog` context, with these Polish translations (the English file repeats the source text):
  - `Add “Open in Clipper Pro” to the Explorer menu for video files` → `Dodaj „Otwórz w Clipper Pro” do menu Eksploratora dla plików wideo`
  - `The Explorer menu opens another copy of Clipper Pro. Tick this to use this copy instead.` → `Menu Eksploratora otwiera inną kopię Clipper Pro. Zaznacz, aby używać tej kopii.`
  - `Explorer menu` → `Menu Eksploratora`
  - `Could not change the Explorer menu:\n{error}` → `Nie udało się zmienić menu Eksploratora:\n{error}`

  `scripts/translations.py update` rescans `src/clipper/ui/**/*.py` with `pyside6-lupdate -no-obsolete`; `build` compiles the `.qm` files (gitignored). `tests/ui/test_i18n.py` fails on any `type="unfinished"`. Earlier runs showed lupdate pre-filling a moved string with its old translation but marking it unfinished; you then only remove `type="unfinished"`.
- **Plan 026 already added** `APP_ID = "clipper-pro"` (`src/clipper/__init__.py`), `launcher_path()` (`main.py`), the requirement `F27` in `TEST_PLAN.md` §6, and `packaging/linux/clipper.desktop`:

  ```
  [Desktop Entry]
  Type=Application
  Name=Clipper Pro
  GenericName=Video Trimmer
  GenericName[pl]=Przycinanie wideo
  Comment=Cut clips from videos
  Comment[pl]=Wycinanie fragmentów z filmów
  Exec=ClipperPro %F
  Icon=clipper-pro
  Terminal=false
  Categories=AudioVideo;Video;AudioVideoEditing;
  Keywords=cut;trim;clip;video;ffmpeg;
  Keywords[pl]=wytnij;przytnij;klip;wideo;film;
  MimeType=video/mp4;video/x-matroska;video/quicktime;video/x-msvideo;video/webm;video/x-m4v;
  ```

- **Conventions**: a platform module that imports on every OS and touches the system only through its arguments (`shell_integration_win.py`, `paths.py`: pure functions taking `env`/`home`). The `ui` layer translates user-facing text (`explorer_menu.py` docstring: "The label is translated here, so it lives in `ui`"). `tests/unit/test_architecture.py` forbids `subprocess` and `threading` anywhere in `src/clipper`; use `shutil` or Qt.
- **Desktop Entry spec facts the code must follow** (freedesktop Desktop Entry Specification 1.5, "The Exec key"):
  - an argument containing a reserved character (space, tab, newline, `" ' \ > < ~ | & ; $ * ? # ( )` and backtick) must be in double quotes;
  - inside the quotes, `"`, backtick, `$` and `\` are escaped with a backslash;
  - afterwards the general string escaping applies to the whole value, so every backslash is doubled again;
  - a literal `%` is written `%%`;
  - `%F` passes all selected files to one process, so a multi-select is one launch.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `.venv\Scripts\python.exe -m ruff check .` | exit 0 |
| Format | `.venv\Scripts\python.exe -m ruff format --check .` | exit 0 |
| Types | `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | `0 errors` |
| Tests | `.venv\Scripts\python.exe -m pytest -q` | all pass, header `enforcing phase 6` |
| Translations | `.venv\Scripts\python.exe scripts\translations.py update` then `… build` | exit 0 |
| Self-test | `.venv\Scripts\python.exe -m clipper --self-test` | `self-test OK` |

## Scope

**In scope**:
- `src/clipper/platform/integration.py` (create), `src/clipper/platform/shell_integration_win.py` (only: move `IntegrationStatus` out, import it back)
- `src/clipper/platform/desktop_entry_linux.py` (create)
- `src/clipper/ui/explorer_menu.py`, `src/clipper/ui/applications_menu.py` (create), `src/clipper/ui/settings_dialog.py`
- `src/clipper/main.py` (only the menu wiring in `run_gui`)
- `src/clipper/i18n/clipper_pl.ts`, `src/clipper/i18n/clipper_en.ts`
- `tests/unit/test_desktop_entry_linux.py` (create), `tests/ui/test_applications_menu.py` (create), `tests/ui/test_explorer_menu.py`, `tests/ui/test_settings_dialog.py`
- `TEST_PLAN.md` (§5.4, §5.5), `GLOSSARY.md`, `README.md`

**Out of scope**:
- `main.explorer_integration` and the `--register-explorer` / `--unregister-explorer` flags: Windows only, used by the installer. No Linux CLI flag.
- `packaging/linux/clipper.desktop`: plan 026 owns its content; this plan only tests that the code produces the same text.
- Any Dolphin service menu or Nautilus script: the owner ruled them out.
- `tests/integration/test_registry_win.py`: it tests the real registry adapter, unchanged.

## Git workflow

- Branch: `feature/7-linux-appimage`. Do NOT commit, push or open a PR.

## Steps

### Step 1: Move `IntegrationStatus` to a neutral module

Create `src/clipper/platform/integration.py`:

```python
"""What the Settings check knows about a file-manager menu entry, on any OS."""

from __future__ import annotations

from enum import Enum


class IntegrationStatus(Enum):
    NOT_REGISTERED = "not_registered"
    REGISTERED = "registered"
    STALE = "stale"  # partly there, or pointing at another copy of the app
```

In `shell_integration_win.py`, delete the class and add `from clipper.platform.integration import IntegrationStatus` to the imports (drop `from enum import Enum` if nothing else uses it). `shell.IntegrationStatus` keeps working for every existing caller and test.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/ui/test_explorer_menu.py tests/ui/test_settings_dialog.py tests/unit` → all pass; pyright 0 errors.

### Step 2: `platform/desktop_entry_linux.py`

Create the module. It imports on every OS and touches only files under the `data_home` it is given:

```python
"""The Linux applications-menu entry: ``clipper-pro.desktop`` in the user's XDG data folder.

With it, Clipper Pro is in the applications menu and in file managers' "Open with" for
video files (F27). Like the Explorer integration it is per user, needs no root and is
reversible. An AppImage has no installer, so the app writes the entry from Settings. The
module imports on every OS and only touches files under the ``data_home`` it is given.
"""
```

Public names (exact):

- `MIME_TYPES = ("video/mp4", "video/x-matroska", "video/quicktime", "video/x-msvideo", "video/webm", "video/x-m4v")`: the same six types as `shell_integration_win.SUPPORTED_EXTENSIONS`.
- `data_home(env: Mapping[str, str], home: Path) -> Path`: `Path(env.get("XDG_DATA_HOME") or home / ".local" / "share")`, the same style as `paths.data_dirs`.
- `entry_file(data_home: Path) -> Path`: `data_home / "applications" / f"{APP_ID}.desktop"`.
- `icon_file(data_home: Path) -> Path`: `data_home / "icons" / "hicolor" / "256x256" / "apps" / f"{APP_ID}.png"`.
- `exec_value(program: str) -> str`: the `Exec=` value. Raise `OSError(f"{program!r} contains a line break and can't be written to a .desktop file")` if `program` contains `\n` or `\r`. Otherwise:

  ```python
  _RESERVED = frozenset(" \t\"'\\><~|&;$*?#()`")

  arg = program.replace("%", "%%")
  if any(c in _RESERVED for c in arg):
      arg = '"' + "".join("\\" + c if c in '"`$\\' else c for c in arg) + '"'
  return arg.replace("\\", "\\\\") + " %F"
  ```

- `entry_text(program: str) -> str`: the whole file. It must equal `packaging/linux/clipper.desktop` byte for byte when `program == "ClipperPro"`. Build it from a list of lines, with the `Exec=` line made by `exec_value(program)`, the `MimeType=` line made by `";".join(MIME_TYPES) + ";"`, and the `Icon=` line from `APP_ID`; end with `"\n"`.
- `install(data_home: Path, program: Path, icon: Path | None) -> None`:
  1. If `icon` is given and `icon.is_file()`, create `icon_file(data_home).parent` and copy the icon there (`shutil.copyfile`).
  2. Create `entry_file(data_home).parent`. Write `entry_text(str(program))` (UTF-8, `newline="\n"`) to `entry_file(...).with_name(f"{APP_ID}.desktop.tmp")`, then `os.replace` it onto `entry_file(...)`, so a menu never reads a half-written file.
  Errors propagate as `OSError`.
- `uninstall(data_home: Path) -> None`: `unlink(missing_ok=True)` on `entry_file` and `icon_file`. Nothing else in those folders is touched.
- `status(data_home: Path, program: Path) -> IntegrationStatus`:
  - no `entry_file` → `NOT_REGISTERED`;
  - its `Exec=` line (the first line starting with `Exec=`, text after `=`) equals `exec_value(str(program))` → `REGISTERED`;
  - anything else (another path, no `Exec=` line, unreadable file: catch `OSError` and `UnicodeDecodeError`) → `STALE`;
  - a `program` that `exec_value` rejects → `STALE`.
- `refresh_menus(data_home: Path) -> None`: if `shutil.which("update-desktop-database")` finds it, start it detached with `QProcess.startDetached(tool, [str(data_home / "applications")])` (lazy import from `PySide6.QtCore`). It refreshes the MIME cache that GNOME's "Open with" reads; KDE watches the folder itself. The result is ignored: a stale cache is not an error.

Imports: `os`, `shutil`, `Mapping` from `collections.abc`, `Path`, `from clipper import APP_ID`, `from clipper.platform.integration import IntegrationStatus`.

Create `tests/unit/test_desktop_entry_linux.py` with `desktop = require("clipper.platform.desktop_entry_linux", phase=6)`. Use the existing `test_linux_desktop_entry.py` and `test_paths.py` as style models. Tests, all `@pytest.mark.req("F27")`:

1. `test_the_generated_entry_matches_the_packaged_one`: `desktop.entry_text("ClipperPro") == (ROOT / "packaging" / "linux" / "clipper.desktop").read_text(encoding="utf-8")`. Plain `read_text` translates CRLF to LF, so the test also passes on a Windows checkout where git converted the line endings.
2. `test_exec_quotes_only_when_needed` (parametrized):
   - `"/opt/ClipperPro.AppImage"` → `"/opt/ClipperPro.AppImage %F"`
   - `"/home/jan/Pobrane/Clipper Pro.AppImage"` → `'"/home/jan/Pobrane/Clipper Pro.AppImage" %F'`
   - `'/home/jan/a$b"c.AppImage'` → `'"/home/jan/a\\\\$b\\\\"c.AppImage" %F'`
   - `"/home/jan/100%.AppImage"` → `"/home/jan/100%%.AppImage %F"`
3. `test_a_line_break_cannot_be_written`: `pytest.raises(OSError)` for `"/tmp/a\nb"`.
4. `test_data_home_follows_xdg(tmp_path)`: `{}` → `home/.local/share`; `{"XDG_DATA_HOME": str(tmp_path / "x")}` → that path.
5. `test_install_writes_the_entry_and_the_icon(tmp_path)`: icon = a file with bytes `b"png"`. After `install`, `status(...) is REGISTERED`, `icon_file` has `b"png"`, and no `*.tmp` file is left in `applications/`.
6. `test_install_without_an_icon_still_writes_the_entry(tmp_path)`: `icon=None` and a missing path both give `REGISTERED`, and `icon_file` doesn't exist.
7. `test_another_copy_is_stale(tmp_path)`: install for `/opt/a/Clipper.AppImage`; `status` for `/home/jan/Clipper.AppImage` is `STALE`; for the first it's `REGISTERED`.
8. `test_uninstall_removes_only_our_files(tmp_path)`: put `applications/other.desktop` next to ours; after `uninstall`, ours and our icon are gone, `other.desktop` stays, `status` is `NOT_REGISTERED`, and a second `uninstall` doesn't raise.
9. `test_a_broken_entry_is_stale(tmp_path)`: an `entry_file` containing `"[Desktop Entry]\nName=x\n"` → `STALE`.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/unit/test_desktop_entry_linux.py` → 12 passed (9 tests, one parametrized ×4).

### Step 3: One interface for the Settings check, with two adapters

**3a.** In `src/clipper/ui/settings_dialog.py`, define the protocol the dialog uses (above `SettingsDialog`):

```python
class FileManagerMenu(Protocol):
    """A per-user menu entry for video files that Settings can turn on and off: the Explorer
    menu on Windows, the applications menu on Linux. Each adapter translates its own text."""

    def status(self) -> IntegrationStatus: ...

    def set_registered(self, wanted: bool) -> None:
        """Add or remove the entry, then tell the desktop. Raises ``OSError``."""
        ...

    def check_text(self) -> str: ...

    def stale_text(self) -> str: ...

    def failure_title(self) -> str: ...

    def failure_text(self, error: OSError) -> str: ...
```

**3b.** In `src/clipper/ui/explorer_menu.py`, keep `set_registered` as it is and add:

```python
class ExplorerMenu:
    """The Explorer menu entries (F20), for the Settings check."""

    def __init__(self, registry: shell.Registry, exe: Path) -> None:
        self._registry = registry
        self._exe = exe

    def status(self) -> IntegrationStatus:
        return shell.status(self._registry, self._exe)

    def set_registered(self, wanted: bool) -> None:
        set_registered(self._registry, wanted, self._exe)

    def check_text(self) -> str:
        return QCoreApplication.translate(
            "Explorer", "Add “Open in Clipper Pro” to the Explorer menu for video files"
        )

    def stale_text(self) -> str:
        return QCoreApplication.translate(
            "Explorer",
            "The Explorer menu opens another copy of Clipper Pro. "
            "Tick this to use this copy instead.",
        )

    def failure_title(self) -> str:
        return QCoreApplication.translate("Explorer", "Explorer menu")

    def failure_text(self, error: OSError) -> str:
        return QCoreApplication.translate(
            "Explorer", "Could not change the Explorer menu:\n{error}"
        ).format(error=error)
```

Update the module docstring's first line to `"""Turning the Explorer menu entries on or off (F20), for the CLI flags and the Settings check.`.

**3c.** Create `src/clipper/ui/applications_menu.py`:

```python
"""The Linux applications-menu entry (F27), for the Settings check.

The text is translated here, so it lives in ``ui``. The desktop is told about the change
even when writing failed half-way: a half-written change is still a change.
"""
```

with `class ApplicationsMenu`: `__init__(self, data_home: Path, program: Path, icon: Path | None)`. `status()` returns `desktop.status(data_home, program)`. `set_registered(wanted)` calls `desktop.install(data_home, program, icon)` or `desktop.uninstall(data_home)` inside `try`, with `desktop.refresh_menus(data_home)` in `finally`. The texts use context `"ApplicationsMenu"`:
- `check_text`: `Add Clipper Pro to the applications menu and to “Open with” for video files`
- `stale_text`: `The applications menu opens another copy of Clipper Pro, or one that was moved. Tick this to use this copy instead.`
- `failure_title`: `Applications menu`
- `failure_text`: `Could not change the applications menu:\n{error}` with `.format(error=error)`

(`desktop` is `from clipper.platform import desktop_entry_linux as desktop`.)

**3d.** Change `SettingsDialog`:
- The constructor becomes `SettingsDialog(settings: AppSettings, *, menu: FileManagerMenu | None, parent: QWidget | None = None)`. Remove `registry`, `exe`, the `shell` import and the `set_registered` import. Store `self.menu = menu`.
- The check block becomes:

  ```python
  self.menu_check: QCheckBox | None = None
  self._was_registered = False
  if menu is not None:
      current = menu.status()
      self._was_registered = current is IntegrationStatus.REGISTERED
      self.menu_check = QCheckBox(menu.check_text())
      self.menu_check.setObjectName("menuIntegrationCheck")
      self.menu_check.setChecked(self._was_registered)
      form.addRow(self.menu_check)
      if current is IntegrationStatus.STALE:  # moved, or another copy registered
          stale = QLabel(menu.stale_text())
          stale.setObjectName("menuStaleNote")
          stale.setWordWrap(True)
          form.addRow(stale)
  ```

- Rename `_apply_explorer_integration` to `_apply_menu_integration`. It returns early when `self.menu is None or self.menu_check is None` or nothing changed, calls `self.menu.set_registered(wanted)`, and on `OSError` logs `"could not change the file-manager menu: %s"` and shows `QMessageBox.warning(self, self.menu.failure_title(), self.menu.failure_text(exc))`.
- Module docstring: replace "Explorer menu" with "file-manager menu", and "(and, on Windows, the Explorer registration)" with "(and the file-manager menu entry: Explorer on Windows, the applications menu on Linux)".

**3e.** In `main.py` `run_gui`, replace the `registry = …` line and the dialog call:

```python
    exe = launcher_path()
    # Registering the interpreter in dev would point the menu at python.
    menu: FileManagerMenu | None = None
    if is_frozen() and sys.platform == "win32":
        menu = ExplorerMenu(shell.WinRegistry(), exe)
    elif is_frozen() and sys.platform.startswith("linux"):
        home = desktop_entry_linux.data_home(os.environ, Path.home())
        menu = ApplicationsMenu(home, exe, app_dir() / f"{APP_ID}.png")
```

and `dialog = SettingsDialog(settings, menu=menu, parent=window)`. Add the function-local imports next to the existing ones (`from clipper.platform import desktop_entry_linux`, `from clipper.ui.applications_menu import ApplicationsMenu`, `from clipper.ui.explorer_menu import ExplorerMenu`, and `FileManagerMenu` from `clipper.ui.settings_dialog`). If `exe` is now only used here, keep it where it is.

**Verify**: Lint, Types → clean. Tests will fail in `test_settings_dialog.py` until step 4.

### Step 4: Update and add the UI tests

`tests/ui/test_settings_dialog.py`:
- Add `explorer_menu = require("clipper.ui.explorer_menu", phase=5)` and a module constant `EXE = Path(r"C:\Apps\Clipper Pro\ClipperPro.exe")`.
- The fixture becomes `def build(menu=None)` calling `dialog_mod.SettingsDialog(settings, menu=menu)`.
- Every `make(registry)` becomes `make(explorer_menu.ExplorerMenu(registry, EXE))`. `make(registry=None)` becomes `make(menu=None)`; rename that test to `test_menu_check_hidden_without_a_menu`.
- Every `"explorerIntegrationCheck"` becomes `"menuIntegrationCheck"`, and `"explorerStaleNote"` becomes `"menuStaleNote"`.
- In `test_a_failed_save_is_reported_and_no_restart_is_offered`, the direct call becomes `dialog_mod.SettingsDialog(settings, menu=None)`.
- Leave every assertion about the registry as it is.
- Add two tests with the Linux adapter. Use `tmp_path` as the data home and monkeypatch `desktop_entry_linux.refresh_menus` to a no-op:
  - `test_the_applications_menu_check_writes_the_entry` (`req("F27")`): unticked at first; tick it and `accept()` → `desktop.status(home, program) is REGISTERED`.
  - `test_a_moved_appimage_is_explained` (`req("F27")`): install for `/old/Clipper.AppImage`; build with program `/new/Clipper.AppImage` → `menuStaleNote` visible, check unticked.

`tests/ui/test_explorer_menu.py`: add one test, `test_explorer_menu_adapter_registers_and_reports(notified)` (`req("F20")`): `ExplorerMenu(MemoryRegistry(), EXE)`, `set_registered(True)` → `status()` is `REGISTERED` and `len(notified) == 1`.

Create `tests/ui/test_applications_menu.py` (model it on `test_explorer_menu.py`; `require("clipper.ui.applications_menu", phase=6)`; a `refreshed` fixture monkeypatching `desktop.refresh_menus`):
- `test_set_registered_adds_and_removes_the_entry` (`req("F27")`): on, then off; `refreshed` counts 2.
- `test_a_write_error_is_raised_and_the_menus_still_refreshed` (`req("F27")`): data home is an existing **file** (`tmp_path / "file"`, written first), so `mkdir` raises. Expect `pytest.raises(OSError)` and one refresh.
- `test_texts_are_translatable` (`req("F21", "F27")`): every text method returns a non-empty string; `failure_text(OSError("x"))` contains `x`.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/ui tests/unit` → all pass.

### Step 5: Translations

Run `.venv\Scripts\python.exe scripts\translations.py update`. Then, in **both** `.ts` files:
- the four Explorer strings now sit in the `Explorer` context. Their translations are the ones listed in "Current state" (English: the source text). Make sure each has its translation and no `type="unfinished"`;
- they no longer appear in the `SettingsDialog` context;
- the new `ApplicationsMenu` context has four strings. Polish:
  - `Add Clipper Pro to the applications menu and to “Open with” for video files` → `Dodaj Clipper Pro do menu aplikacji i do „Otwórz za pomocą” dla plików wideo`
  - `The applications menu opens another copy of Clipper Pro, or one that was moved. Tick this to use this copy instead.` → `Menu aplikacji otwiera inną kopię Clipper Pro albo kopię, która została przeniesiona. Zaznacz, aby używać tej kopii.`
  - `Applications menu` → `Menu aplikacji`
  - `Could not change the applications menu:\n{error}` → `Nie udało się zmienić menu aplikacji:\n{error}`
  
  English: the source text.

Then run `… translations.py build`.

**Verify**: `git grep -c 'type="unfinished"' -- src/clipper/i18n` → no output; `.venv\Scripts\python.exe -m pytest -q tests/ui/test_i18n.py` → passes.

### Step 6: Documentation

- `TEST_PLAN.md` §5.4: after the `shell_integration_win` block add a `desktop_entry_linux` bullet (Phase 6; importable on every OS) listing `MIME_TYPES`, `data_home(env, home)`, `entry_file`, `icon_file`, `exec_value(program)`, `entry_text(program)` (equal to `packaging/linux/clipper.desktop` for `ClipperPro`), `install(data_home, program, icon)`, `uninstall(data_home)`, `status(data_home, program)`, `refresh_menus(data_home)`, and that `IntegrationStatus` now lives in `platform/integration.py`.
- `TEST_PLAN.md` §5.5: replace the `settings_dialog.SettingsDialog(settings, registry, exe)` bullet's start with `settings_dialog.SettingsDialog(settings, *, menu)` … `menuIntegrationCheck`, which is hidden when `menu` is `None` (`ExplorerMenu(registry, exe)` on Windows, `ApplicationsMenu(data_home, program, icon)` on Linux; the app passes one only in the built app).
- `GLOSSARY.md`, "Installation" section, after **App dir**:

  ```
  **Applications-menu entry**:
  The Linux counterpart of the Explorer integration: a `clipper-pro.desktop` file in `~/.local/share/applications`, written from Settings, that puts Clipper Pro in the applications menu and in "Open with" for video files. It names the `.AppImage` file.
  _Avoid_: shortcut, launcher, desktop integration
  ```

- `README.md`, in the paragraph about settings, add a sentence: on Linux, Settings has a check that adds Clipper Pro to the applications menu and to "Open with" for video files (it writes `~/.local/share/applications/clipper-pro.desktop`; move the AppImage → tick it again).

**Verify**: the full gate: Lint, Format, Types 0 errors, Tests all pass, Self-test OK.

## Test plan

- New: `tests/unit/test_desktop_entry_linux.py` (12 cases), `tests/ui/test_applications_menu.py` (3), +2 in `test_settings_dialog.py`, +1 in `test_explorer_menu.py`.
- Changed: `test_settings_dialog.py` construction and object names only. Every assertion about the registry is unchanged; that is the regression proof for Windows.
- Expected: baseline passed count + 18 (state both numbers in the execution notes).

## Done criteria

- [ ] `git grep -n "explorerIntegrationCheck\|explorerStaleNote\|registry=" -- src tests/ui/test_settings_dialog.py` → no output
- [ ] `git grep -n "class IntegrationStatus" -- src` → only `src/clipper/platform/integration.py`
- [ ] `desktop.entry_text("ClipperPro")` equals `packaging/linux/clipper.desktop` (test 1 passes)
- [ ] No `type="unfinished"` in `src/clipper/i18n/*.ts`
- [ ] ruff check, ruff format --check, pyright 0 errors, pytest all pass (phase 6), `--self-test` OK
- [ ] `git status` lists only in-scope files (plus the gitignored `.qm` files)
- [ ] `plans/README.md` status row updated

## Manual check (owner, on Linux with the AppImage from plan 028)

- [ ] Settings shows "Add Clipper Pro to the applications menu…" (and no Explorer check). Ticking it puts Clipper Pro, with its icon, in the applications menu and in Dolphin's "Open with" for .mp4 and .mkv, without making it the default player.
- [ ] Choosing 3 videos → Open with → Clipper Pro opens one window.
- [ ] Moving the AppImage to another folder and opening Settings shows the "another copy … moved" note; ticking fixes "Open with".
- [ ] Unticking removes the menu entry (`ls ~/.local/share/applications/clipper-pro.desktop` → not found).
- [ ] Windows built app: the Explorer check still works exactly as before (release checklist, "Settings and About").

## STOP conditions

- The excerpts in "Current state" don't match (in particular, if plan 026 is not done: no `launcher_path`, no `APP_ID`, no `F27`).
- `entry_text("ClipperPro")` can't match `packaging/linux/clipper.desktop` without changing that file. Report the difference; don't edit the file.
- `translations.py update` drops or changes translations other than the eight strings named here.
- Any existing registry assertion in `test_settings_dialog.py` needs to change to pass.

## Maintenance notes

- `MIME_TYPES` and `shell_integration_win.SUPPORTED_EXTENSIONS` describe the same six formats. If a format is added, change both, plus `packaging/linux/clipper.desktop` (the test catches a mismatch with the code, not with Windows).
- An entry written by AppImageLauncher or Gear Lever has its own file name, so it can sit next to ours; the menu then shows two entries. That's acceptable; mention it in the README if users report it.
- `FileManagerMenu` is the seam for a later Dolphin/Nautilus context action (an owner-deferred idea): a new adapter, not a new dialog branch.
