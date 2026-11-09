# Plan 026: On Linux the app restarts the AppImage, shows its icon, and selects a finished clip in the file manager

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When done, update the status row for this plan
> in `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 56c328b..HEAD -- pyproject.toml src/clipper/__init__.py src/clipper/main.py src/clipper/platform/reveal.py tests/unit/test_cli.py tests/unit/test_reveal.py TEST_PLAN.md packaging/linux`
> If an in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition. Plan 025 touching other files is expected.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: LOW
- **Depends on**: none (independent of 025; 027 and 028 build on this one)
- **Category**: direction
- **Planned at**: commit `56c328b`, 2026-11-09
- **Issue**: #7

## Why this matters

Issue #7 ships Clipper Pro for Linux as an AppImage (release 1.2.0). An AppImage is one file. When it starts, a small runtime mounts its contents read-only at a temporary path like `/tmp/.mount_ClipperXXXX/`, sets the environment variables `APPIMAGE` (the path of the `.AppImage` file) and `APPDIR` (the mount point), and runs the real binary inside the mount. When the app exits, the mount disappears. Three things in today's code don't fit that:

1. **Restart after a language change** runs `executable_path()`: the binary inside the mount, which is gone once the old process exits. It must start the `.AppImage` file instead. Plan 027 also needs that path, for the applications-menu entry.
2. **No window icon on Linux.** Windows takes the icon from the exe; nothing sets one at run time, so Linux desktops show a generic icon. Qt also needs `setDesktopFileName` to tie the window to its `.desktop` entry on Wayland (KDE Plasma, GNOME).
3. **"Show in folder" only opens the folder on Linux.** Dolphin, Nautilus, Nemo and Thunar implement the freedesktop `org.freedesktop.FileManager1.ShowItems` D-Bus method, which opens the folder with the file selected. The owner (Debian + KDE Plasma) asked for it, falling back to opening the folder.

The plan also starts Phase 6 of `REBUILD_PLAN.md`: it raises the suite's phase to 6 and adds the `.desktop` file the existing phase-6 test expects, so every Linux test from here on actually runs.

## Current state

Repository facts (verified at `56c328b`):

- `pyproject.toml:43`: `clipper_phase = "5"`. Tests marked `@pytest.mark.phase(6)` (or modules using `require(..., phase=6)`) are **skipped** until this is `"6"`. `TEST_PLAN.md` §3: "The PR that completes a phase also raises the number." Here it is raised at the start of Phase 6 instead, so the Linux tests run while Phase 6 is built. That is an owner-approved deviation; record it in the execution notes.
- Running `pytest --phase 6` today gives exactly one failure: `tests/unit/test_linux_desktop_entry.py::test_desktop_entry_registers_open_with_for_video_types`, because `packaging/linux/clipper.desktop` doesn't exist. That test reads the file with `configparser` and checks `Type=Application`, `Name=Clipper Pro`, `%f` or `%F` in `Exec`, and that `MimeType` includes `video/mp4`, `video/x-matroska`, `video/quicktime`, `video/x-msvideo` and `video/webm`.
- `src/clipper/__init__.py`: defines `APP_NAME = "Clipper Pro"` and `__version__`.
- `src/clipper/main.py:30-56`:

  ```python
  def is_frozen() -> bool:
      """True in the built app (Nuitka sets ``__compiled__``, PyInstaller ``sys.frozen``)."""
      return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


  def executable_path() -> Path:
      """The program that was started: ClipperPro.exe when built, else the interpreter."""
      if is_frozen() and sys.platform == "win32":
          from clipper.platform.shell_integration_win import running_executable

          return running_executable()
      return Path(sys.argv[0] if is_frozen() else sys.executable).resolve()


  def relaunch_command() -> tuple[str, list[str]]:
      if is_frozen():
          return str(executable_path()), []
      return sys.executable, ["-m", "clipper"]


  def app_dir() -> Path:
      return resolve_app_dir(
          frozen=is_frozen(),
          executable=executable_path(),  # sys.executable is an 8.3 path to a missing file there
          package_dir=Path(__file__).resolve().parent,
      )
  ```

  `app_dir()` must keep using `executable_path()`: the bundled `ffmpeg/` and `licenses/` folders live next to the binary **inside** the mount.
- `src/clipper/main.py:160-163` creates the app:

  ```python
  app = QApplication(sys.argv[:1])
  app.setApplicationName(APP_NAME)
  app.setOrganizationName("ClipperPro")
  app.setApplicationVersion(__version__)
  ```

  `main.py:223-229` passes `exe = executable_path()` to `SettingsDialog(settings, registry=registry, exe=exe, parent=window)`.
- `src/clipper/main.py:255-262`:

  ```python
  def show_in_folder(path: Path) -> None:
      command = reveal_command(path) if path.exists() else None
      if command is not None:
          QProcess.startDetached(*command)
      else:  # no file manager command here, or the clip was moved: open the folder
          QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
  ```

- `src/clipper/platform/reveal.py` (whole file): `reveal_command(path, platform=sys.platform) -> tuple[str, list[str]] | None` returns `("explorer.exe", ["/select,", str(path)])` on `win32`, else `None`.
- `tests/unit/test_reveal.py`: `reveal = require("clipper.platform.reveal", phase=5)`; tests carry `@pytest.mark.req("F9", "F10")`. `test_other_platforms_have_no_command` asserts `None` for `linux` and `darwin`; it stays true.
- `tests/unit/test_cli.py:30-41` is the pattern for testing the frozen-app paths with `monkeypatch` (`cli.is_frozen`, `cli.sys.platform`, `cli.sys.executable`).
- **Architecture rules** (`tests/unit/test_architecture.py`): nothing under `src/clipper` may import `subprocess`, `threading` or `tkinter`; `platform/` may use Qt. PySide6 6.8 ships `PySide6.QtDBus` on Windows and Linux (`from PySide6.QtDBus import QDBusMessage` works in this venv).
- **Ownership pattern for Qt objects with no Python owner:** the repo parents such objects to the application (see `plans/README.md`, notes on 015 and 021: "parented to the application and live until exit"; "a process owned only by its Qt parent survives `gc.collect()`"). Follow it for the D-Bus watcher.
- **Requirement IDs** live in `TEST_PLAN.md` §6, a table `| ID | Requirement | Source | Phase | Verified by |`. `tests/test_traceability.py` fails if a test's `req(...)` names an ID missing from the table, or if an `auto` ID has no test. The last F row is `F25` (Linux XDG paths and `.desktop`).

## Commands you will need

`uv` is not installed on the owner's machine; use the venv (from `CLAUDE.md`).

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `.venv\Scripts\python.exe -m ruff check .` | exit 0 |
| Format | `.venv\Scripts\python.exe -m ruff format --check .` | exit 0 |
| Types | `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | `0 errors` |
| Tests | `.venv\Scripts\python.exe -m pytest -q` | all pass |
| One file | `.venv\Scripts\python.exe -m pytest -q tests/unit/test_cli.py` | all pass |
| Self-test | `.venv\Scripts\python.exe -m clipper --self-test` | `self-test OK` |

## Scope

**In scope**:
- `pyproject.toml` (only `clipper_phase`)
- `packaging/linux/clipper.desktop` (create)
- `src/clipper/__init__.py`
- `src/clipper/main.py`
- `src/clipper/platform/reveal.py`
- `tests/unit/test_cli.py`, `tests/unit/test_reveal.py`
- `TEST_PLAN.md` (§5.4 `reveal` line, §6 two new rows)

**Out of scope**:
- `src/clipper/ui/settings_dialog.py` and anything about the applications-menu entry: that is plan 027. In `main.py`, change only what the steps say. Leave `registry` and the `SettingsDialog(...)` call alone, except that `exe` gets the launcher path (step 3).
- `scripts/`, `.github/`: the build is plan 028.
- `platform/single_instance.py`: Linux forwarding already passes CI (`ubuntu-latest`), and the `.desktop` file uses `%F`, so a multi-select is one launch with every file and the import-time fallback in `process_start_time()` never decides between launches.
- `platform/paths.py` / portable mode: an AppImage's app dir is read-only, so portable mode can't be on there; nothing to change.

## Git workflow

- Branch: `feature/7-linux-appimage` (the reviewer's worktree branch).
- Do NOT commit, push or open a PR; the owner makes GPG-signed commits.

## Steps

### Step 1: Start Phase 6 and add the `.desktop` file

1. In `pyproject.toml` change `clipper_phase = "5"` to `clipper_phase = "6"`.
2. Create `packaging/linux/clipper.desktop` with exactly this content, ending with one newline. Plan 027 generates the same text in code and a test compares them byte for byte, so copy it exactly:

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

   The file is UTF-8 with LF line endings. Check `.gitattributes` doesn't exist or doesn't force CRLF; if your editor writes CRLF, convert it.

**Verify**: `.venv\Scripts\python.exe -m pytest -q` → all pass. The header line says `clipper: enforcing phase 6`, and `test_linux_desktop_entry.py` passes instead of being skipped.

### Step 2: Name the app's Linux id once

In `src/clipper/__init__.py`, below `APP_NAME = "Clipper Pro"`, add:

```python
APP_ID = "clipper-pro"  # Linux: the .desktop file is APP_ID.desktop, the icon APP_ID.png
```

**Verify**: `.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'src'); from clipper import APP_ID; print(APP_ID)"` → `clipper-pro`.

### Step 3: `launcher_path()`: what the user started

In `src/clipper/main.py`, add after `executable_path()`:

```python
def launcher_path() -> Path:
    """What the user starts: the .AppImage file when running from one, else the executable.

    Inside an AppImage the executable lives under a temporary mount point (``APPDIR``) that
    disappears when the app exits, so restarting and the applications-menu entry must name
    the ``APPIMAGE`` file instead. The variables are only trusted when this executable is
    really inside ``APPDIR``: a child of another AppImage inherits them.
    """
    exe = executable_path()
    appimage, appdir = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if is_frozen() and sys.platform.startswith("linux") and appimage and appdir:
        if exe.is_relative_to(Path(appdir).resolve()):
            return Path(appimage)
    return exe
```

Then:
- In `relaunch_command()`, replace `str(executable_path())` with `str(launcher_path())`.
- In `run_gui`, replace `exe = executable_path()` with `exe = launcher_path()`. On Windows they are the same; on Linux plan 027 writes this path into the menu entry.

Add to `tests/unit/test_cli.py`, after `test_built_app_uses_the_real_exe_folder`, following its monkeypatch style:

```python
@pytest.mark.req("F23", "F27")
def test_an_appimage_restarts_the_appimage_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """The binary sits in a mount point that disappears on exit; the .AppImage file stays."""
    mount = tmp_path / ".mount_Clipper"
    binary = mount / "usr" / "lib" / "clipper-pro" / "ClipperPro"
    appimage = tmp_path / "Pobrane" / "Clipper Pro.AppImage"
    monkeypatch.setattr(cli, "is_frozen", lambda: True)
    monkeypatch.setattr(cli.sys, "platform", "linux")
    monkeypatch.setattr(cli.sys, "argv", [str(binary)])
    monkeypatch.setenv("APPDIR", str(mount))
    monkeypatch.setenv("APPIMAGE", str(appimage))
    assert cli.launcher_path() == appimage
    assert cli.relaunch_command() == (str(appimage), [])
    assert cli.app_dir() == binary.resolve().parent  # the bundled files stay in the mount


@pytest.mark.req("F23", "F27")
def test_inherited_appimage_variables_are_ignored(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    binary = tmp_path / "ClipperPro" / "ClipperPro"
    monkeypatch.setattr(cli, "is_frozen", lambda: True)
    monkeypatch.setattr(cli.sys, "platform", "linux")
    monkeypatch.setattr(cli.sys, "argv", [str(binary)])
    monkeypatch.setenv("APPDIR", str(tmp_path / ".mount_Other"))
    monkeypatch.setenv("APPIMAGE", str(tmp_path / "Other.AppImage"))
    assert cli.launcher_path() == binary.resolve()
```

`F27` is added to `TEST_PLAN.md` in step 6. Until then, `test_traceability.py` fails; that's expected between steps.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/unit/test_cli.py` → all pass (7 tests).

### Step 4: Window icon and desktop file name

In `run_gui` (`main.py`), right after `app.setApplicationVersion(__version__)`, add:

```python
    app.setDesktopFileName(APP_ID)  # ties the window to APP_ID.desktop on Wayland
    icon = app_dir() / f"{APP_ID}.png"  # only the Linux build ships it; Windows uses the exe's
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
```

Import `APP_ID` next to `APP_NAME` (`from clipper import APP_ID, APP_NAME, __version__`) and add `QIcon` to the existing function-local import `from PySide6.QtGui import QDesktopServices` (→ `from PySide6.QtGui import QDesktopServices, QIcon`). Plan 028 puts `clipper-pro.png` next to the Linux binary. In a source checkout and in the Windows build the file doesn't exist, so nothing changes there.

**Verify**: Lint, Types → clean. `.venv\Scripts\python.exe -m pytest -q tests/ui` → all pass.

### Step 5: Select the clip through the FileManager1 D-Bus interface

Add to `src/clipper/platform/reveal.py`. Keep `reveal_command` as it is. Update the module docstring to: `"""How to show a file selected in the system file manager: Explorer on Windows, the freedesktop FileManager1 D-Bus interface on Linux."""`.

```python
FILE_MANAGER = "org.freedesktop.FileManager1"  # service and interface name
FILE_MANAGER_PATH = "/org/freedesktop/FileManager1"
DBUS_TIMEOUT_MS = 5000  # a file manager started by D-Bus activation takes a moment

# Sends the message and reports whether the call succeeded. Injected by the tests.
DbusCall = Callable[[QDBusMessage, Callable[[bool], None]], None]


def file_uri(path: PurePath) -> str:
    """``path`` as a percent-encoded file:// URI, as ShowItems expects."""
    return QUrl.fromLocalFile(path.as_posix()).toString(QUrl.ComponentFormattingOption.FullyEncoded)


def show_items_message(path: PurePath) -> QDBusMessage:
    message = QDBusMessage.createMethodCall(FILE_MANAGER, FILE_MANAGER_PATH, FILE_MANAGER, "ShowItems")
    message.setArguments([[file_uri(path)], ""])  # (as uris, s startup id)
    return message


def reveal_in_file_manager(
    path: PurePath, on_failure: Callable[[], None], call: DbusCall | None = None
) -> None:
    """Ask the session's file manager to show ``path`` selected. ``on_failure`` runs, once,
    when there is no session bus, no file manager answers, or it reports an error."""
    (call or _session_bus_call)(show_items_message(path), lambda ok: None if ok else on_failure())


def _session_bus_call(message: QDBusMessage, done: Callable[[bool], None]) -> None:
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        done(False)
        return
    # Parented to the application: nothing in Python holds the watcher until it finishes.
    watcher = QDBusPendingCallWatcher(bus.asyncCall(message, DBUS_TIMEOUT_MS), QCoreApplication.instance())

    def finished(w: QDBusPendingCallWatcher) -> None:
        done(not w.isError())
        w.deleteLater()

    watcher.finished.connect(finished)
```

Imports go at the top: `from collections.abc import Callable`, `from pathlib import Path, PurePath`, `from PySide6.QtCore import QCoreApplication, QUrl`, `from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher`. Let ruff format wrap the long lines.

In `main.py`, import `reveal_in_file_manager` next to `reveal_command` and replace `show_in_folder` with:

```python
    def show_in_folder(path: Path) -> None:
        def open_folder() -> None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

        if not path.exists():  # the clip was moved or deleted: open the folder
            open_folder()
        elif (command := reveal_command(path)) is not None:
            QProcess.startDetached(*command)
        elif sys.platform.startswith("linux"):
            reveal_in_file_manager(path, open_folder)
        else:
            open_folder()
```

Add to `tests/unit/test_reveal.py` (keep the existing tests):

```python
@pytest.mark.req("F26")
def test_file_uri_is_percent_encoded() -> None:
    path = PurePosixPath("/home/jan/Filmy/zażółć 1.mp4")
    assert reveal.file_uri(path) == "file:///home/jan/Filmy/za%C5%BC%C3%B3%C5%82%C4%87%201.mp4"


@pytest.mark.req("F26")
def test_show_items_asks_the_file_manager_for_the_file() -> None:
    message = reveal.show_items_message(PurePosixPath("/home/jan/a,b.mp4"))
    assert message.service() == "org.freedesktop.FileManager1"
    assert message.path() == "/org/freedesktop/FileManager1"
    assert message.interface() == "org.freedesktop.FileManager1"
    assert message.member() == "ShowItems"
    assert message.arguments() == [["file:///home/jan/a,b.mp4"], ""]


@pytest.mark.req("F26")
@pytest.mark.parametrize(("ok", "fallbacks"), [(True, 0), (False, 1)])
def test_the_folder_opens_only_when_the_file_manager_fails(ok: bool, fallbacks: int) -> None:
    sent: list[object] = []
    opened: list[int] = []

    def call(message, done) -> None:
        sent.append(message)
        done(ok)

    reveal.reveal_in_file_manager(PurePosixPath("/tmp/a.mp4"), lambda: opened.append(1), call)
    assert len(sent) == 1
    assert len(opened) == fallbacks
```

Add `from pathlib import Path, PurePosixPath` (the file already imports `Path`).

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/unit/test_reveal.py` → all pass (traceability may still fail until step 6).

### Step 6: Document the requirements and interfaces

In `TEST_PLAN.md`:
1. §6, after the `F25` row, add:

```
| F26 | Linux: "Show in folder" selects the clip through the freedesktop FileManager1 D-Bus interface, else opens the folder | BP §7.4 | 6 | auto |
| F27 | Linux: an applications-menu entry ("Open with" for video types) from Settings, per user, reversible, naming the .AppImage file | BP §7.4, §7.5 | 6 | auto |
```

2. §5.4, after the `shell_integration_win` block, add:

```
- **`reveal`** (Phase 5–6): `reveal_command(path, platform)` is Explorer's `/select,` on Windows and `None` elsewhere. On Linux `reveal_in_file_manager(path, on_failure, call=None)` sends `org.freedesktop.FileManager1.ShowItems([file URI], "")` on the session bus; `on_failure` runs once when there's no bus or the call fails, and the window then opens the folder.
```

3. In §5.5 (or wherever `main`'s CLI bullets are, near "`parse_args` takes any number of `files`"), add one bullet: `- **Phase 6:** `launcher_path()` is the `APPIMAGE` file when the executable runs inside that AppImage's `APPDIR`, else the executable. Restarts and the applications-menu entry use it; `app_dir()` keeps using the executable.`

**Verify**: the full gate. Lint, Format, Types (0 errors), Tests (all pass, header `enforcing phase 6`), Self-test `self-test OK`.

## Test plan

- `tests/unit/test_cli.py`: +2 tests (AppImage restart and app dir; inherited variables ignored).
- `tests/unit/test_reveal.py`: +4 test cases (URI encoding, message shape, success and failure).
- `tests/unit/test_linux_desktop_entry.py`: existing, now runs at phase 6.
- Expected count: the suite's baseline passed count + 6 new + 1 un-skipped (record both numbers in the execution notes).
- **Not covered automatically:** the real D-Bus round trip, and whether PySide6 sends the argument as `as` (array of strings), which Dolphin's `ShowItems(as, s)` requires. That is a manual check (below).

## Done criteria

- [ ] `pyproject.toml` has `clipper_phase = "6"`; `pytest -q` passes with header `enforcing phase 6`
- [ ] `packaging/linux/clipper.desktop` exists with the exact content of step 1
- [ ] `git grep -n "launcher_path" -- src/clipper/main.py` shows the definition, `relaunch_command` and `run_gui`
- [ ] `git grep -n "reveal_in_file_manager" -- src` shows `reveal.py` and `main.py`
- [ ] ruff check, ruff format --check, pyright (0 errors), pytest, `--self-test` all pass
- [ ] `git status` lists only in-scope files
- [ ] `plans/README.md` status row updated

## Manual check (owner, on Linux: WSLg or Debian/KDE, once plan 028 builds the AppImage)

- [ ] After a cut, **Show in folder** opens Dolphin with the clip selected (try a path with spaces and Polish letters). On WSLg without a file manager, the folder opens instead or nothing visible happens; note which.
- [ ] Settings → language → **Restart now** reopens the AppImage in the new language.
- [ ] The window and the task bar show the Clipper Pro icon.

## STOP conditions

- The excerpts in "Current state" don't match the code.
- `pytest --phase 6` before your change fails anywhere other than `test_linux_desktop_entry.py`.
- `message.arguments()` in `test_show_items_asks_the_file_manager_for_the_file` comes back as something other than `[["file:///…"], ""]` (for example a tuple, or `QVariant`s). Report the actual value; PySide6's conversion would then need a different approach.
- `QDBusPendingCallWatcher(...)` with the application as parent fails to construct or pyright rejects the signature in a way a cast doesn't fix.

## Maintenance notes

- `launcher_path()` is the one place that knows about AppImage variables. If a Flatpak or `.deb` build ever comes, it decides there too.
- If Dolphin doesn't select the file, check with `dbus-monitor "interface='org.freedesktop.FileManager1'"` whether the argument went out as `as`. If it went out as `av`, build the argument with `QDBusArgument` and `beginArray(QMetaType.QString)`.
- `reveal_command` stays Windows-only on purpose: a command for Linux (`dbus-send`) can't report failure back, and its `array:string:` syntax splits on commas, which file names may contain.
