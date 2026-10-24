# Plan 013: An About dialog shows the version, the FFmpeg build and the bundled licences

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat b35424a..HEAD -- src/clipper/ui src/clipper/main.py packaging/licenses`

## Status

- **Priority**: P1
- **Effort**: S–M
- **Risk**: LOW
- **Depends on**: plans/012-settings-dialog.md (adds the Help → About action and the `about_requested` signal)
- **Category**: direction (licensing)
- **Planned at**: commit `b35424a`, 2026-10-24

## Why this matters

`REBUILD_PLAN.md` §8.4 says: "The About dialog lists all of them." That means the GPLv3 text and FFmpeg's LICENSE with the build tag, the written source offer, LGPLv3 plus the Qt/PySide6 notices, and the Nuitka notice. §8.3 says the version is "shown in About". There is no About dialog yet. GPL distribution needs the licence and the offer to be reachable by users. Also, the source offer's contact is a personal e-mail. The Phase 4 follow-up asks to switch it to the GitHub Issues page before the first non-test release.

## Current state

- `packaging/licenses/` holds `FFmpeg-source-offer.txt`, `GPL-3.0.txt`, `LGPL-3.0.txt`, `Nuitka-LICENSE*.txt`, `Nuitka-NOTICE.txt`, `Python-LICENSE.txt`, `Qt-PySide6-NOTICE.txt` and `README.txt`. `scripts/build_windows.py:183-185` copies the folder to `dist/ClipperPro/licenses/` and adds `FFmpeg-LICENSE.txt` and `FFmpeg-BUILD.txt` (the BtbN build name).
- `FFmpeg-source-offer.txt` point 2 has the contact `mateusz@sygnator.com`. Replace it with `https://github.com/Sygnator/clipper-pro/issues` (the repo is `origin`).
- `main.py::_usable_tools(located) -> (tools, notes)` parses the FFmpeg version (`parse_ffmpeg_version`) but doesn't return it.
- `main.py::app_dir()` is the exe folder when frozen and the repo root in dev. Licences: `app_dir()/"licenses"` when frozen, `app_dir()/"packaging"/"licenses"` in dev.
- The project's own licence is not chosen yet (REBUILD_PLAN §10 q1). Don't show one. It's a blocking item on the release checklist (plan 016).
- Plan 012 adds `MainWindow.about_requested` and the Help menu.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| About tests | `uv run pytest -q tests/ui/test_about_dialog.py` | all pass |
| Gate | `uv run ruff check . ; uv run ruff format --check . ; uv run pyright ; uv run pytest -q` | exit 0 |

## Scope

**In scope:** `src/clipper/ui/about_dialog.py` (create), `src/clipper/main.py` (version capture and wiring), `packaging/licenses/FFmpeg-source-offer.txt`, `src/clipper/i18n/*.ts`, `tests/ui/test_about_dialog.py` (create).
**Out of scope:** the licence texts themselves and choosing the project licence.

## Steps

### Step 1: `AboutDialog(version, ffmpeg_version, licenses_dir, parent=None)`
- The title reads "About Clipper Pro".
- A rich-text label with "Clipper Pro {version}", "Lossless video trimming on top of FFmpeg." and "FFmpeg {ffmpeg_version or 'not found'}". If `licenses_dir/"FFmpeg-BUILD.txt"` exists, add its first line.
- Links to the source (`https://github.com/Sygnator/clipper-pro`) and "Report a problem" (`…/issues`), with `setOpenExternalLinks(True)`.
- A `QListWidget` named `licenseList` with the `*.txt` names in `licenses_dir`, sorted. Double-click opens the file with `QDesktopServices`.
- An "Open the licences folder" button named `openLicensesButton`. Disable it when the folder doesn't exist.
- A text label: "FFmpeg is licensed under the GPL version 3 and runs as a separate program. Qt and PySide6 are licensed under the LGPL version 3. See the files below for details and for how to get the source code."
- A Close button.

### Step 2: Wiring
- `_usable_tools` returns the version too (`tools, notes, version`). Update the single caller.
- `licenses_dir = app_dir() / "licenses" if is_frozen() else app_dir() / "packaging" / "licenses"`.
- `window.about_requested.connect(lambda: AboutDialog(__version__, ffmpeg_version, licenses_dir, window).exec())`.

### Step 3: Source offer contact
In `FFmpeg-source-offer.txt`, point 2, replace the e-mail line with "opening an issue at https://github.com/Sygnator/clipper-pro/issues". Keep the "three years" wording.

**Verify**: `grep -c "@" packaging/licenses/FFmpeg-source-offer.txt` → 0.

### Step 4: Translations
Run `scripts/translations.py update`, fill both `.ts` files, and leave no `unfinished`.

### Step 5: Tests (`tests/ui/test_about_dialog.py`, `req("F24")`)
- In a tmp licences folder with `GPL-3.0.txt`, `FFmpeg-BUILD.txt` ("autobuild-x/ffmpeg-n8.1…") and `LGPL-3.0.txt`:
  - the dialog text contains the version and the build line;
  - `licenseList` holds the 3 names, sorted.
- A missing folder disables the open button, and the dialog still builds.
- Model after `tests/ui/test_settings_dialog.py` (`qtbot.addWidget`, `findChild` by name).

## Done criteria
- [ ] The new tests pass, and so does the gate.
- [ ] `uv run python -m clipper` → Help → About lists the licence files from `packaging/licenses`.

## STOP conditions
- Someone has chosen a project licence in the meantime (a `LICENSE` file exists at the root). Then also show it, and report it.

## Maintenance notes
When the project licence is chosen, add its name to the label and `LICENSE` to the list (the build would copy it into `licenses/`). If FFmpeg ever moves to an LGPL build, update the text.
