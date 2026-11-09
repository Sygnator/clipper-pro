# Plan 028: A tag builds, tests and publishes a Linux AppImage next to the Windows build

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When done, update the status row for this plan
> in `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 56c328b..HEAD -- scripts .github/workflows packaging tests/integration/test_packaging.py docs README.md TEST_PLAN.md`
> Plans 025–027 change `scripts/fetch_ffmpeg.py`, `packaging/`, `TEST_PLAN.md`
> and `README.md`; that is expected (they must be done first). For anything else
> that changed, compare the "Current state" excerpts with the live files; on a
> mismatch, STOP.

## Status

- **Priority**: P1
- **Effort**: L
- **Risk**: HIGH. Packaging on Linux has unknowns (Nuitka with uv's Python, which system libraries get bundled, appimagetool on a FUSE-less runner). Most of the verification can only run in GitHub Actions.
- **Depends on**: plans/025-repin-ffmpeg-month-end.md (the FFmpeg pin must download on a cold cache), plans/026-linux-runtime.md (`APP_ID`, the icon file name, `launcher_path`, phase 6), plans/027-linux-applications-menu.md (the Settings check)
- **Category**: direction
- **Planned at**: commit `56c328b`, 2026-11-09
- **Issue**: #7

## Why this matters

Issue #7, milestone 1.2.0: Clipper Pro for Linux. The owner's decisions (2026-11-09):
- an **AppImage**, built on the GitHub **`ubuntu-22.04`** runner, so the glibc baseline is **2.35**. It covers Debian 12+ (the owner uses Debian with KDE Plasma), Ubuntu 22.04+, Fedora 36+ and Arch (a friend uses it);
- the bundled FFmpeg is BtbN's GPL shared build, as on Windows;
- manual checks run in WSL2 + WSLg and on the owner's Debian.

`REBUILD_PLAN.md` Phase 6 asks for "An AppImage built in CI … bundling BtbN `linux64-gpl-shared` FFmpeg and `clipper.desktop` …" and "`release.yml` adds the Linux job, which also runs `--self-test` on the AppImage". Today the release workflow builds Windows only. This plan adds the Linux build script, a Linux job that tests the AppImage (self-test, a real window under Xvfb, and the glibc ceiling on Debian 12 and Arch), and one publish job for both platforms.

## Current state

- **How the Windows build works**, `scripts/build_windows.py` (read it whole before starting). Its steps:
  1. `compile_translations()` runs `scripts/translations.py build`;
  2. `draw_icon(ICON)` paints the icon with QPainter at sizes 16…256 into PNG bytes and packs them into an ICO;
  3. `compile_app(version)` runs Nuitka:

     ```python
     run([
         sys.executable, "-m", "nuitka",
         "--mode=standalone",
         "--enable-plugin=pyside6",
         "--include-qt-plugins=multimedia",
         "--windows-console-mode=disable",
         f"--windows-icon-from-ico={ICON}",
         *data_files,
         "--company-name=Clipper Pro", ... ,
         "--assume-yes-for-downloads",
         f"--output-dir={NUITKA_OUT}",
         "--output-folder-name=ClipperPro.dist",
         f"--output-filename={EXE_NAME}",
         f"--report={NUITKA_OUT / 'report.xml'}",
         REPO_ROOT / "packaging" / "ClipperPro.py",
     ])  # fmt: skip
     ```

     `data_files` are the `.qm` files, a `VERSION` file (read by `clipper/__init__.py` in the built app) and Qt's `qtbase_pl.qm`/`qtbase_en.qm`;
  4. `assemble()` copies the Nuitka folder to `dist/ClipperPro/`, `vendor/ffmpeg/bin` → `ffmpeg/`, `packaging/licenses` → `licenses/`, plus `FFmpeg-LICENSE.txt` and `FFmpeg-BUILD.txt`;
  5. `self_test()` runs the built exe with `--self-test` (env without `CLIPPER_FFMPEG_DIR`, cwd a temp dir, timeout 300 s) and fails unless the output names `dist/ClipperPro/ffmpeg`.

  The script's helpers `step()`, `run()`, `project_version()` and `compile_translations()`, the icon painting and the Nuitka data files are needed by the Linux build too.
- **FFmpeg on Linux**: `scripts/fetch_ffmpeg.py` already has the `linux` asset and keeps `bin/ffmpeg`, `bin/ffprobe` and `lib/*.so*`. The shared build loads `lib/` through an `$ORIGIN/../lib` rpath, so the bundle must keep `ffmpeg/bin` and `ffmpeg/lib` side by side. `src/clipper/core/ffmpeg/locate.py` searches `<app dir>/ffmpeg` and `<app dir>/ffmpeg/bin`. `selftest._check_library_isolation` already treats `bin/`'s parent as the FFmpeg folder and reads `/proc/self/maps` on Linux.
- **The app at run time** (after plans 026/027): `main.app_dir()` is the folder of the running binary (inside the AppImage mount); `run_gui` sets the window icon from `app_dir() / "clipper-pro.png"` if that file exists, and the Settings check copies the same file into the user's icon theme. `licenses_dir = app_dir() / "licenses"` when frozen; the About dialog lists `licenses/*.txt`. `packaging/linux/clipper.desktop` exists (`Exec=ClipperPro %F`, `Icon=clipper-pro`).
- **`.github/workflows/release.yml`** has one job, `windows` (on `push: tags: ["v*"]` and `workflow_dispatch`). Its steps: checkout, setup-uv, `uv sync --locked`, a tag/version check (step id `version`, output `prerelease`), FFmpeg cache + fetch, Inno Setup, signing, build, `uv run pytest -m packaging -p no:cacheprovider` with `CLIPPER_BUILT_APP`, upload artifact `ClipperPro-windows`, and **"Publish the release"** (`gh release create` with `dist/*.zip` and `dist/*-setup.exe`, notes from `docs/releases/<tag>.md` if present, `--prerelease` when the version is a pre-release). `workflow_dispatch` is a dry run that builds, tests and uploads the artifact only.
- **`.github/workflows/ci.yml`** installs these Qt runtime libraries on Ubuntu: `libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3 libpulse0`.
- **`tests/integration/test_packaging.py`** (marker `packaging`, phase 4): `test_built_app_passes_self_test` runs `CLIPPER_BUILT_APP --self-test`; `test_folder_build_layout` checks the Windows folder (skipped elsewhere). Its docstring already says `CLIPPER_BUILT_APP` points "at ClipperPro.exe (Windows) or the AppImage (Linux)".
- **Pinned AppImage tools**, read on 2026-11-09 with `gh release view … --json assets`:
  - `https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage`, sha256 `ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0`;
  - `https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64`, sha256 `2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d`.

  The type2 runtime is static, so the AppImage needs no `libfuse2` on the user's machine. Without FUSE it can still run with `--appimage-extract-and-run`, or with the variable `APPIMAGE_EXTRACT_AND_RUN=1`.
- **Decisions this plan carries out** (record them in ADR 0009, step 7):
  - **AppDir layout:** the app folder goes to `AppDir/usr/lib/clipper-pro/` (Nuitka output + `ffmpeg/bin` + `ffmpeg/lib` + `licenses/` + `clipper-pro.png`). The AppDir root holds `AppRun`, `clipper-pro.desktop`, `clipper-pro.png` and `.DirIcon`.
  - **`AppRun` sets no `LD_LIBRARY_PATH`.** The Nuitka binary finds its libraries through its own rpath and FFmpeg through `$ORIGIN/../lib`. Qt Multimedia's FFmpeg (in the Nuitka folder) and ours never mix (REBUILD_PLAN §8.5), and a child `ffmpeg` doesn't inherit Qt's libraries.
  - **Libraries that must come from the user's system** are removed from the bundle when Nuitka copied them: the glibc family, GL/EGL/drm/gbm (driver-specific), core X11/xcb (must match the X server), fontconfig/freetype (must match the system's font configuration).
  - **glibc ceiling 2.35:** the build fails if any bundled ELF file needs a newer `GLIBC_x.y` symbol.
  - **Licences of bundled system libraries:** every bundled `.so` that came from an Ubuntu package gets its package's `/usr/share/doc/<package>/copyright` copied into `licenses/` and listed in `licenses/bundled-system-libraries.txt`.
  - **Portable mode doesn't exist in the AppImage** (its app dir is read-only); settings go to XDG folders (ADR 0008 is unchanged).

## Commands you will need

On the owner's Windows machine (the executor's environment):

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `.venv\Scripts\python.exe -m ruff check .` | exit 0 |
| Format | `.venv\Scripts\python.exe -m ruff format --check .` | exit 0 |
| Types | `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | `0 errors` |
| Tests | `.venv\Scripts\python.exe -m pytest -q` | all pass |
| Windows build script still imports | `.venv\Scripts\python.exe scripts\build_windows.py --help` | usage text, exit 0 |
| Linux build script parses its arguments | `.venv\Scripts\python.exe scripts\build_linux.py --help` | usage text, exit 0 (main checks the platform after parsing `--help`; see step 3) |

There is no YAML parser or actionlint in the venv. The workflow is checked by the dry run (below), so read your YAML diff carefully for indentation.

In GitHub Actions (the real verification, run by the reviewer/owner after the branch is pushed, see "Done criteria"):

| Purpose | Command | Expected |
|---|---|---|
| Dry-run release | `gh workflow run release.yml --ref feature/7-linux-appimage` | a run starts |
| Watch it | `gh run watch <run id>` / `gh run view <run id> --log-failed` | jobs `windows` and `linux` green, `publish` skipped |
| Get the AppImage | `gh run download <run id> -n ClipperPro-linux -D <folder>` | `ClipperPro-<version>-x86_64.AppImage` |

## Scope

**In scope**:
- `scripts/build_common.py` (create), `scripts/build_windows.py` (only: import the shared helpers instead of defining them), `scripts/build_linux.py` (create), `scripts/check_glibc.py` (create)
- `.github/workflows/release.yml`
- `tests/integration/test_packaging.py`
- `TEST_PLAN.md` (one requirement row, §7 manual note), `docs/adr/0009-linux-appimage.md` (create), `docs/release-checklist.md`, `README.md`, `packaging/licenses/README.txt`, `REBUILD_PLAN.md` (Phase 6 status line only)

**Out of scope**:
- `src/clipper/**`: the app code is done by plans 026/027. If the AppImage needs an app change, STOP and report it.
- `.github/workflows/ci.yml`: tests keep running on `ubuntu-latest`; only builds need the old baseline.
- `scripts/fetch_ffmpeg.py`: plan 025 owns the pin.
- Version bump, `docs/releases/v1.2.0.md`, tagging: a separate release plan, as for 1.1.0 (plan 018).
- Flatpak, `.deb`, AppImage update information (zsync), signing the AppImage.

## Git workflow

- Branch: `feature/7-linux-appimage`. Do NOT commit, push or open a PR; the owner commits and pushes. The GitHub Actions dry run happens after their push.

## Steps

### Step 1: Move the shared build helpers to `scripts/build_common.py`

Create `scripts/build_common.py` and **move** (not copy) these from `build_windows.py`: `REPO_ROOT`, `BUILD`, `DIST`, `FFMPEG`, `LICENSES`, `I18N`, `step`, `run`, `project_version`, `compile_translations`. Add:

- `render_icon(sizes: Sequence[int]) -> list[tuple[int, bytes]]`: the painting loop from `draw_icon`, unchanged, returning `(size, png_bytes)` pairs (including the `QGuiApplication` / `QT_QPA_PLATFORM=offscreen` setup);
- `nuitka_data_files(version: str) -> list[str]`: the `--include-data-files=…` list from `compile_app` (the `.qm` files, writing `BUILD / "VERSION"`, Qt's two `qtbase_*.qm`), unchanged.

In `build_windows.py`, import them (`from build_common import …`; running `python scripts/build_windows.py` puts `scripts/` on `sys.path`). `draw_icon(target)` keeps its signature and writes the ICO from `render_icon((16, 24, 32, 48, 64, 128, 256))`; `compile_app` uses `nuitka_data_files(version)`. Nothing else changes in `build_windows.py`.

Before editing, save the current icon for comparison:

```
.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'scripts'); import build_windows as b; from pathlib import Path; b.draw_icon(Path(r'<scratch>\before.ico'))"
```

(`<scratch>` is any temp folder outside the repo.)

**Verify**:
- the same command with `after.ico` → then `fc /b <scratch>\before.ico <scratch>\after.ico` → `no differences encountered`;
- `.venv\Scripts\python.exe scripts\build_windows.py --help` → usage, exit 0;
- ruff check and format → clean.

### Step 2: `scripts/check_glibc.py`

A small tool, also imported by `build_linux.py`:

```python
"""Fail if any ELF file under a folder needs a newer glibc than the baseline (ADR 0009).

    python scripts/check_glibc.py <folder> [--max 2.35]

Reads each file's dynamic symbol versions with ``objdump -T`` (binutils) and reports the
highest GLIBC_x.y found. The AppImage is built on Ubuntu 22.04, whose glibc is 2.35.
"""
```

- `BASELINE = (2, 35)`.
- `is_elf(path) -> bool`: a regular file (not a symlink) whose first 4 bytes are `b"\x7fELF"`.
- `glibc_versions(objdump_output: str) -> set[tuple[int, int]]`: every `GLIBC_(\d+)\.(\d+)` match (ignore `GLIBC_PRIVATE`).
- `highest_needed(folder) -> dict[Path, tuple[int, int]]`: for each ELF file, the max version (files with none are skipped). Run `objdump -T <file>` with `subprocess.run(..., capture_output=True, text=True)`; on a non-zero exit, skip the file (objdump fails on some non-dynamic objects).
- `main()`: parse `folder` and `--max` (`"2.35"` → `(2, 35)`); print the highest version overall and the file that needs it; list every file above the maximum and return 1 if there are any; else return 0. If `objdump` isn't on PATH, print `objdump not found; install binutils` and return 2.

**Verify**:
- `.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'scripts'); import check_glibc as c; print(sorted(c.glibc_versions('0000 DF *UND* GLIBC_2.17 memcpy\n0000 DF *UND* GLIBC_2.34 __libc_start_main\n0000 DF *UND* GLIBC_PRIVATE x')))"` → `[(2, 17), (2, 34)]`;
- ruff → clean.

### Step 3: `scripts/build_linux.py`

Model the layout and style on `build_windows.py` (numbered sections, `step()` before each, module docstring listing the steps):

```python
"""Build the Linux AppImage (REBUILD_PLAN §6 Phase 6, ADR 0009).

    uv run python scripts/build_linux.py [--skip-compile]

1. Compile the translations and draw the icon (clipper-pro.png, 256 px).
2. Compile packaging/ClipperPro.py with Nuitka into a standalone folder.
3. Assemble build/AppDir: the app in usr/lib/clipper-pro/ with FFmpeg (bin/ and lib/), the
   licences and the icon; AppRun, the .desktop file and the icon at the root.
4. Remove libraries that must come from the user's system, and record the licences of the
   system libraries that stay bundled.
5. Check the glibc ceiling (2.35) and run the app's --self-test from the AppDir.
6. Pack dist/ClipperPro-<version>-x86_64.AppImage with the pinned appimagetool and runtime.
7. Run --self-test on the AppImage itself.

Needs Ubuntu 22.04 (the glibc baseline) with patchelf, binutils and the Qt runtime libraries
installed; see .github/workflows/release.yml for the list.
"""
```

Constants: `APP_DIR = BUILD / "AppDir"`, `APP = APP_DIR / "usr" / "lib" / APP_ID` (import `APP_ID` from `clipper`: the project is installed in the venv by `uv sync`), `BINARY_NAME = "ClipperPro"`, `NUITKA_OUT = BUILD / "nuitka-linux"`, `NUITKA_DIST = NUITKA_OUT / "ClipperPro.dist"`, `ICON = BUILD / "icon" / f"{APP_ID}.png"`, `TOOLS = BUILD / "appimage-tools"`, and the two pinned tools as `(url, sha256, filename)` from "Current state".

Functions:

1. `draw_png(target)`: `render_icon((256,))[0][1]` written to `target`.
2. `compile_app(version)`: Nuitka with `--mode=standalone`, `--enable-plugin=pyside6`, `--include-qt-plugins=multimedia`, `*nuitka_data_files(version)`, `--assume-yes-for-downloads`, `--output-dir`, `--output-folder-name=ClipperPro.dist`, `--output-filename=ClipperPro`, `--report=…/report.xml`, and `packaging/ClipperPro.py`. No Windows flags.
3. `assemble()`:
   - fail with a clear message if `NUITKA_DIST / BINARY_NAME` or `FFMPEG / "bin" / "ffmpeg"` is missing (same wording style as Windows);
   - `rmtree(APP_DIR)`; `copytree(NUITKA_DIST, APP)`; `copytree(FFMPEG / "bin", APP / "ffmpeg" / "bin", symlinks=True)`; `copytree(FFMPEG / "lib", APP / "ffmpeg" / "lib", symlinks=True)` (the `.so` version symlinks must stay symlinks);
   - copy `LICENSES` → `APP / "licenses"`, plus `FFMPEG/LICENSE.txt` → `FFmpeg-LICENSE.txt` and `FFMPEG/BUILD.txt` → `FFmpeg-BUILD.txt` (as on Windows);
   - copy `ICON` to `APP / f"{APP_ID}.png"`, `APP_DIR / f"{APP_ID}.png"` and `APP_DIR / ".DirIcon"`;
   - write `APP_DIR / f"{APP_ID}.desktop"` from `REPO_ROOT / "packaging" / "linux" / "clipper.desktop"` (read text, write with `newline="\n"`: the checkout may have CRLF on Windows);
   - write `APP_DIR / "AppRun"` with `newline="\n"` from this constant, then `chmod 0o755`:

     ```sh
     #!/bin/sh
     # Starts Clipper Pro from the AppImage's mount point. No LD_LIBRARY_PATH on purpose:
     # the app finds its libraries through its rpath and FFmpeg through $ORIGIN/../lib, so
     # Qt's FFmpeg and the bundled one never mix (ADR 0009, REBUILD_PLAN §8.5).
     HERE="$(dirname "$(readlink -f "$0")")"
     exec "$HERE/usr/lib/clipper-pro/ClipperPro" "$@"
     ```

4. `prune_host_libraries()`: delete files under `APP` whose name matches any of these `fnmatch` patterns, and print each one removed:
   `libc.so*`, `libm.so*`, `libdl.so*`, `libpthread.so*`, `librt.so*`, `libresolv.so*`, `ld-linux*.so*`, `libGL.so*`, `libGLX*.so*`, `libGLdispatch.so*`, `libEGL.so*`, `libOpenGL.so*`, `libdrm.so*`, `libgbm.so*`, `libX11.so*`, `libX11-xcb.so*`, `libxcb.so*`, `libfontconfig.so*`, `libfreetype.so*`.
   Never delete anything under `APP / "ffmpeg"` (BtbN's libraries are self-contained).
5. `record_system_licences()`: for each `*.so*` file under `APP` (not under `ffmpeg/`, not a symlink), run `dpkg -S <realpath>`. When it names a package (`<package>:<arch>: <path>` → `<package>` before the colon), and `/usr/share/doc/<package>/copyright` exists, copy that to `APP / "licenses" / f"system-{package}-copyright.txt"`. Write `APP / "licenses" / "bundled-system-libraries.txt"`: a short header ("These libraries were copied from Ubuntu 22.04 packages; each package's copyright file is next to this list.") and one line `<library file> — <package>` per library, sorted. Files `dpkg -S` doesn't know (Qt/PySide6 from the wheel, Python) are skipped: `Qt-PySide6-NOTICE.txt` and `Python-LICENSE.txt` cover them.
6. `self_test(target: Path, expected_ffmpeg: str, env_extra: dict[str, str])`: like Windows `self_test`, with the given target and the extra environment. It fails unless the output contains `self-test OK` and `expected_ffmpeg`.
7. `fetch_tool(url, sha256, name) -> Path`: download into `TOOLS` once (skip if the file exists and its hash matches), verify SHA-256, `chmod 0o755`. Reuse `fetch_ffmpeg.download` (`from fetch_ffmpeg import download`; it returns the hex digest).
8. `make_appimage(version) -> Path`: `target = DIST / f"ClipperPro-{version}-x86_64.AppImage"`; run `[appimagetool, "--runtime-file", runtime, APP_DIR, target]` with the environment `ARCH=x86_64` and `APPIMAGE_EXTRACT_AND_RUN=1` (the runner has no FUSE).
9. `main()`: parse `--skip-compile` first (so `--help` works on any OS), **then** `if not sys.platform.startswith("linux"): sys.exit("This script builds the Linux AppImage; run it on Linux.")`. Run the steps in docstring order. Between 5 and 6, call `check_glibc.highest_needed(APP_DIR)` and exit non-zero if any file needs more than `check_glibc.BASELINE`, listing the files. Self-test the AppDir binary (`APP / BINARY_NAME`, expecting `str(APP / "ffmpeg")`). After packing, self-test the AppImage with `APPIMAGE_EXTRACT_AND_RUN=1`, expecting `/usr/lib/clipper-pro/ffmpeg/`. Finally print the AppImage's path and size, as Windows does.

**Verify**: `.venv\Scripts\python.exe scripts\build_linux.py --help` → usage, exit 0; `.venv\Scripts\python.exe scripts\build_linux.py` → exits with the "run it on Linux" message; ruff clean.

### Step 4: Packaging tests for the AppImage

In `tests/integration/test_packaging.py` add three tests, skipped unless `sys.platform.startswith("linux")`. Use `@pytest.mark.req("F24", "A12", "F28")`, except where noted:

1. `test_appimage_layout(app, tmp_path)`: run `[str(app), "--appimage-extract"]` with `cwd=tmp_path` (it unpacks to `tmp_path / "squashfs-root"`). Assert:
   - `usr/lib/clipper-pro/ClipperPro`, `…/ffmpeg/bin/ffmpeg`, `…/ffmpeg/bin/ffprobe` are files;
   - at least one `…/ffmpeg/lib/libavcodec.so*` exists;
   - `…/clipper-pro.png` exists;
   - `AppRun` is executable and contains no `LD_LIBRARY_PATH`;
   - `clipper-pro.desktop` at the root equals `packaging/linux/clipper.desktop` (both via `read_text`);
   - the same licence-name checks as `test_folder_build_layout` on `usr/lib/clipper-pro/licenses`, plus `bundled-system-libraries.txt`;
   - `settings.ini` does not exist next to the binary.
2. `test_appimage_needs_at_most_glibc_2_35(app, tmp_path)`: extract as above; `check_glibc.highest_needed(root)` has no value above `(2, 35)`. Import `check_glibc` via `sys.path.insert(0, str(ROOT / "scripts"))` inside the test.
3. `test_the_appimage_opens_a_window(app, tmp_path)` (`req("F28")`): skip unless the `DISPLAY` environment variable is set (CI runs the packaging tests under `xvfb-run`). Start `[str(app)]` with `subprocess.Popen` and an environment of `os.environ` plus `XDG_CONFIG_HOME`, `XDG_CACHE_HOME`, `XDG_STATE_HOME`, `XDG_DATA_HOME` under `tmp_path`, `QT_QPA_PLATFORM=xcb` and `APPIMAGE_EXTRACT_AND_RUN=1`. Poll for up to 60 s for a log file under `tmp_path/state/ClipperPro/logs/` containing `window shown`. Then assert the process is still running, `terminate()` it and `wait(timeout=30)`. On failure, include the log text and the process's stderr in the assertion message.

Also give `test_built_app_passes_self_test` an environment with `APPIMAGE_EXTRACT_AND_RUN=1` added (harmless on Windows).

Add the requirement row to `TEST_PLAN.md` §6 after `F27`:

```
| F28 | Linux: an AppImage built on the glibc 2.35 baseline with bundled FFmpeg and licences; `--self-test` passes on it, also on Debian 12 and Arch, and it opens a window | BP §7.4 | 6 | auto |
```

**Verify**: `.venv\Scripts\python.exe -m pytest -q` → all pass (the three new tests skip on Windows without `CLIPPER_BUILT_APP`); traceability passes.

### Step 5: The release workflow

Edit `.github/workflows/release.yml`:

1. **`windows` job**: delete the "Publish the release" step. Add `outputs: prerelease: ${{ steps.version.outputs.prerelease }}` to the job. Everything else stays.
2. **New `linux` job** (`runs-on: ubuntu-22.04`, `env: CLIPPER_REQUIRE_FFMPEG: "1"`). Steps:
   - checkout; `astral-sh/setup-uv@v6` with cache;
   - install build and runtime packages:
     ```
     sudo apt-get update && sudo apt-get install -y --no-install-recommends
     patchelf binutils xvfb
     libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libfontconfig1 libdbus-1-3 libpulse0
     libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0
     libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1
     ```
   - `uv sync --locked`;
   - the tag/version check, as a `bash` port of the Windows step (only `if: startsWith(github.ref, 'refs/tags/v')`; no output needed here);
   - FFmpeg cache (same key expression as Windows) and `uv run python scripts/fetch_ffmpeg.py`;
   - `uv run python scripts/build_linux.py`;
   - packaging tests: `xvfb-run -a uv run pytest -m packaging -p no:cacheprovider` with `CLIPPER_BUILT_APP: ${{ github.workspace }}/dist/ClipperPro-<version>-x86_64.AppImage`. The file name has the version, so resolve it in a preceding step: `echo "app=$(ls dist/*.AppImage)" >> "$GITHUB_OUTPUT"` (step id `appimage`) and use `${{ github.workspace }}/${{ steps.appimage.outputs.app }}`. Also set `APPIMAGE_EXTRACT_AND_RUN: "1"`;
   - **portability on the owner's targets**: run the self-test in clean containers. Desktops have these libraries; minimal images don't:
     ```
     docker run --rm -v "$PWD/dist:/dist:ro" -e APPIMAGE_EXTRACT_AND_RUN=1 -w /tmp debian:12 \
       sh -c 'apt-get update -qq && apt-get install -y -qq libegl1 libgl1 libfontconfig1 libfreetype6 libx11-6 libxcb1 libxkbcommon0 >/dev/null && /dist/<file> --self-test'
     docker run --rm -v "$PWD/dist:/dist:ro" -e APPIMAGE_EXTRACT_AND_RUN=1 -w /tmp archlinux:latest \
       sh -c 'pacman -Sy --noconfirm --quiet libglvnd fontconfig freetype2 libx11 libxcb libxkbcommon >/dev/null && /dist/<file> --self-test'
     ```
     (`<file>` from `steps.appimage.outputs.app`, without the `dist/` prefix.) Each must end with `self-test OK`;
   - upload artifact `ClipperPro-linux` with `dist/*.AppImage`.
3. **New `publish` job**: `needs: [windows, linux]`, `if: startsWith(github.ref, 'refs/tags/v')`, `runs-on: ubuntu-latest`. Steps: checkout (for `docs/releases/`); `actions/download-artifact@v4` with `path: dist` and `merge-multiple: true`; then a `bash` port of the old publish step: files `dist/*.zip dist/*-setup.exe dist/*.AppImage`, title `Clipper Pro $GITHUB_REF_NAME`, notes file if present else `--generate-notes`, `--prerelease` when `needs.windows.outputs.prerelease == 'true'`, `GH_TOKEN: ${{ github.token }}`.
4. Update the header comment to: `# A version tag builds the Windows and Linux releases, tests the built apps and publishes them.`

**Verify**: `git diff .github/workflows/release.yml` shows the three jobs with two-space indentation throughout, and `gh release create` appears only in `publish`. Ruff and pytest still pass. The real check is the dry run in "Done criteria".

### Step 6: If Nuitka refuses uv's Python on Linux (conditional)

Only if the dry run's "Build" step fails with a Nuitka error about the Python installation (for example, about a static or missing `libpython`): add `actions/setup-python@v5` with `python-version: "3.12"` before `setup-uv` in the `linux` job, and set `UV_PYTHON: python3.12` and `UV_PYTHON_PREFERENCE: only-system` in the job's `env`. Record that it was needed in the execution notes. If that doesn't help either, STOP.

### Step 7: Documentation

1. **`docs/adr/0009-linux-appimage.md`** (front matter `status: accepted`, the same shape as ADR 0003/0007; one paragraph of decision, then "## Considered options" and "## Consequences"). Decision: the Nuitka standalone folder (ADR 0007) wrapped in an AppImage (type2 static runtime, pinned appimagetool 1.9.1), built on Ubuntu 22.04 so glibc 2.35 is the ceiling, checked by `scripts/check_glibc.py`; the layout and the `AppRun` without `LD_LIBRARY_PATH`; the host-library prune list and why; licences of bundled system libraries copied from their packages; the applications-menu entry written from Settings, because an AppImage has no installer (plan 027); no portable mode inside an AppImage. The AppImage is mounted, not unpacked, on each launch, so A12's intent (no unpacking on every launch) holds. Considered options: Flatpak (store distribution, sandbox vs. FFmpeg and file access; later if wanted), a tarball of the folder (no menu integration, no single file), building in a Debian 11 container for glibc 2.31 (the owner chose 2.35; revisit if a target machine is older), linuxdeploy with its Qt plugin (duplicates what Nuitka already bundles).
2. **`README.md`**:
   - in "Getting started" or a new "Linux" subsection: download `ClipperPro-<version>-x86_64.AppImage`, `chmod +x` it, run it. It needs glibc 2.35+ (Debian 12+, Ubuntu 22.04+, Fedora 36+, Arch) and FUSE 3 (`fusermount3`; on systems without it, run it with `--appimage-extract-and-run`). Settings → the applications-menu check puts it in "Open with";
   - update the status line ("Linux packages come in 1.2.") to say Phase 6 (Linux AppImage) is built.
3. **`docs/release-checklist.md`**: add a section `## Linux (Phase 6)`. Run it on Debian 12 or newer (the owner's KDE Plasma) or WSLg (`wsl --install -d Debian`; then `sudo apt install libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 fuse3 dbus-x11` if a library is missing). Items:
   - the AppImage starts by double click and from a terminal;
   - it plays and cuts an MKV in both modes (REBUILD_PLAN Phase 6 exit);
   - the window and task bar show the icon;
   - the Settings applications-menu check adds and removes the menu entry and "Open with" for .mp4/.mkv;
   - three files → Open with → one window;
   - Show in folder selects the clip in Dolphin;
   - Settings → language → Restart reopens the AppImage;
   - the theme follows the desktop's dark mode;
   - the UI is in Polish on a Polish system;
   - the logs are in `~/.local/state/ClipperPro/logs`;
   - About lists the licences, including `bundled-system-libraries.txt`.
4. **`packaging/licenses/README.txt`**: make the FFmpeg and Qt paragraphs name both platforms (Windows: `ffmpeg.exe`, DLLs, `qt6*.dll`…; Linux: `ffmpeg/bin/ffmpeg`, `ffprobe`, `ffmpeg/lib/*.so*`, `libQt6*.so*`, `libpyside6*.so*`, `libshiboken6*.so*`). Add a paragraph: "Other system libraries (Linux): listed in bundled-system-libraries.txt, each with its Ubuntu package's copyright file (system-<package>-copyright.txt)."
5. **`REBUILD_PLAN.md`** Phase 6 heading area: add one line `Status: built by plans 025–028 (issue #7); released with 1.2.0.` Don't rewrite the phase text.
6. **`TEST_PLAN.md`** §7 ("What the suite does not automate"): add that the Linux desktop checks (menu entry in a real desktop, Dolphin selection, Wayland vs X11) are manual, in `docs/release-checklist.md` "Linux".

**Verify**: the full local gate. Lint, Format, Types 0 errors, Tests all pass, Self-test OK.

## Test plan

- Local (executor): the full gate, the ICO byte comparison (step 1), `--help` of both build scripts, and the `glibc_versions` parse check (step 2).
- GitHub Actions dry run (reviewer/owner, after the push), where the plan is really tested:
  - `linux` job: the build passes its own glibc check and both self-tests; `pytest -m packaging` passes 4 tests (self-test, layout, glibc, window; the Windows layout test is skipped); the Debian 12 and Arch containers print `self-test OK`.
  - `windows` job: unchanged behaviour, green. That proves the helper move in step 1.
  - `publish` job: skipped (not a tag).

## Done criteria

- [ ] Local gate: ruff check, ruff format --check, pyright 0 errors, pytest all pass, `--self-test` OK
- [ ] `fc /b` of the ICO before/after → no differences
- [ ] `git grep -n "def step\|def run(\|def project_version" -- scripts/build_windows.py` → no output (they live in `build_common.py`)
- [ ] `git grep -n "LD_LIBRARY_PATH" -- scripts/build_linux.py` → only the AppRun comment
- [ ] `release.yml` has jobs `windows`, `linux` (on `ubuntu-22.04`) and `publish` (`needs: [windows, linux]`); the `windows` job has no `gh release create`
- [ ] `docs/adr/0009-linux-appimage.md` exists; `TEST_PLAN.md` has `F28`
- [ ] `git status` lists only in-scope files
- [ ] **After the owner's push** (reviewer runs it, asks before `gh workflow run`): the `release.yml` dry run on `feature/7-linux-appimage` is green for `windows` and `linux`; the `ClipperPro-linux` artifact holds one `.AppImage`
- [ ] `plans/README.md` status row updated

## Manual check (owner, before merge)

The `docs/release-checklist.md` "Linux" section, on the dry run's AppImage, in WSLg or on Debian/KDE. Prerequisites for WSLg: `wsl --install -d Debian`, then inside it `sudo apt install fuse3 libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0`. Plus the manual checks of plans 026 and 027.

## STOP conditions

- Plans 025–027 are not done (no month-end FFmpeg pin, no `APP_ID`, no applications-menu adapter).
- The ICO comparison in step 1 shows differences.
- Nuitka fails on Linux for a reason other than the Python installation (step 6), for example the pyside6 plugin rejecting `--include-qt-plugins=multimedia`. Report the log excerpt.
- The glibc check finds a bundled file above 2.35. Report which file and version. If it's from BtbN's FFmpeg, the baseline decision has to go back to the owner.
- `appimagetool` rejects `--runtime-file` or the `.desktop` file. Report its message; don't edit `packaging/linux/clipper.desktop` (plans 026/027 own it).
- A container self-test fails with a missing library not in the install lists above. Report the library: whether to bundle it or require it is a decision for the owner.
- `test_the_appimage_opens_a_window` fails under Xvfb with a Qt platform-plugin error (for example `Could not load the Qt platform plugin "xcb"`). Report the stderr; the fix (bundling a missing xcb library or dropping one from the prune list) needs review.
- Anything requires changing `src/clipper/**`.

## Maintenance notes

- **Bumping the baseline**: when GitHub retires `ubuntu-22.04`, either move to a container build on the same glibc or raise the baseline knowingly (ADR 0009 and README together). `check_glibc.BASELINE` and the README must change in the same commit.
- **Pinned tools**: appimagetool 1.9.1 and runtime 20251108 are tagged releases, unlike BtbN's autobuilds. Update both together when a security fix lands in the runtime.
- **Wayland**: the build includes the Qt plugins that Nuitka's pyside6 plugin picks by default. If the Wayland platform plugin isn't among them, Qt falls back to X11 through XWayland on KDE and GNOME. Check `build/nuitka-linux/report.xml` or the AppDir's `qt-plugins/platforms` after the first build and note the result in the execution notes. Native Wayland is a possible follow-up issue.
- **Licences**: the bundle now has many `system-*-copyright.txt` files; the "licence bundle reviewed by someone qualified" item in the release checklist covers them before 1.2.0.
- **Release plan**: version 1.2.0, `docs/releases/v1.2.0.md` (English, with a Linux section: requirements and FUSE note) and the tag come in a separate plan once 025–028 are merged and the manual checks pass.
