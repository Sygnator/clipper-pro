# Clipper Pro

A desktop app for trimming one video at a time with FFmpeg. Open or drop a video, preview it, mark the start and end, and save the clip, either losslessly in seconds or frame-exact with a re-encode.

> **Status:** phases 1–4 of [`REBUILD_PLAN.md`](REBUILD_PLAN.md): the MVP, the visual timeline, Explorer integration and the Windows build. Settings, themes and Linux packages come in later phases.

## Features

- Open a video with **Open video…**, drag and drop, `ClipperPro.exe <file>`, or **Open in Clipper Pro** in the Explorer menu. Supported: `.mp4 .mov .mkv .avi .webm .m4v`.
- One window: opening more videos from Explorer, or starting the app again, reuses the open window. With several files selected, the one you right-clicked is opened. A running cut is never interrupted.
- Preview it with play/pause, frame stepping and a timeline you can click to seek.
- The timeline shows keyframe ticks. **Ctrl+wheel** zooms around the playhead, and the wheel scrolls a zoomed timeline. Thumbnails on the timeline are turned off for now (`THUMBNAILS_ENABLED` in `src/clipper/main.py`): they load too slowly on large (4K) videos. They'll come back with an on/off setting, off by default, and faster loading; see `plans/README.md`.
- Set the range by dragging the timeline handles, using the playhead (`I` / `O`), or typing a time such as `12.5`, `1:02,5` or `00:01:02.500`.
- Choose a mode:
  - **Fast (lossless copy):** no re-encoding, very quick. The clip starts at the keyframe before your start point. The timeline marks that keyframe with a dashed line and the window names its time, and **Snap start to keyframes** makes the start handle jump to keyframes so the clip starts exactly where you see it.
  - **Accurate (re-encode):** starts exactly on your frame. Uses H.264/AAC, or VP9/Opus for `.webm`.
- Progress bar and cancel. A cancelled or failed cut leaves no file behind and never damages an existing one.
- Errors show FFmpeg's last 20 lines under **Show details**.
- Polish or English UI, following the system language.

### Keyboard shortcuts

| Key | Action |
|---|---|
| Space | Play / pause |
| ← / → | Previous / next frame |
| Shift+← / Shift+→ | Back / forward 1 s |
| I / O | Set start / end at the playhead |
| Home / End | Jump to the start / end |
| Ctrl+O | Open a video |
| Ctrl+Enter | Cut |
| Esc | Cancel the running cut |

## Getting started (Windows or Linux)

You need [uv](https://docs.astral.sh/uv/). On Windows: `winget install astral-sh.uv`.

```sh
uv sync                                         # Python 3.12 + dependencies into .venv
uv run python scripts/fetch_ffmpeg.py           # pinned FFmpeg 8.1 build into vendor/ffmpeg
uv run python scripts/translations.py build     # compile the Polish/English UI strings
uv run python -m clipper                        # start the app
```

To check the FFmpeg pipeline without a window:

```sh
uv run python -m clipper --self-test
```

### Explorer menu (Windows)

The installer adds **Open in Clipper Pro** for video files if its Explorer task is ticked, and removes it on uninstall. The portable build adds or removes it with:

```sh
ClipperPro.exe --register-explorer
ClipperPro.exe --unregister-explorer
```

The entries are per user (`HKCU\Software\Classes`), need no admin rights and point at the exe they were registered from. Register again after moving the folder. On Windows 11 the entry is under **Show more options**.

FFmpeg is looked up in `CLIPPER_FFMPEG_DIR`, then `ffmpeg/` next to the app, then `vendor/ffmpeg/bin`, then `PATH`. It must be version 6 or newer. Logs are written to `%LOCALAPPDATA%\ClipperPro\logs` on Windows and `~/.local/state/ClipperPro/logs` on Linux.

## Development

```sh
uv run pytest                  # unit, integration (real FFmpeg) and UI tests
uv run ruff check . && uv run ruff format --check .
uv run pyright
```

- **Windows release:** `uv run python scripts/build_windows.py` compiles the app with Nuitka (MSVC needed) into `dist/ClipperPro/`, bundles FFmpeg and the licences, runs the built app's `--self-test`, and writes `dist/ClipperPro-<version>-win64-portable.zip`. With [Inno Setup 6](https://jrsoftware.org/isinfo.php) installed it also writes `dist/ClipperPro-<version>-win64-setup.exe`. A `v*` tag runs the same build in `.github/workflows/release.yml` and publishes both files. Before a release, go through [`docs/release-checklist.md`](docs/release-checklist.md).
- **Phases:** the test suite is the contract for every phase. [`TEST_PLAN.md`](TEST_PLAN.md) describes it. Tests for later phases are skipped until `clipper_phase` in `pyproject.toml` is raised.
- **Translations:** after changing UI strings, run `uv run python scripts/translations.py update`, then translate the new entries in `src/clipper/i18n/clipper_pl.ts`, using Qt Linguist (`uv run pyside6-linguist`) or a text editor.
- **Design docs:** the decisions behind the design are in [`docs/adr/`](docs/adr), and the domain terms are in [`GLOSSARY.md`](GLOSSARY.md).

## Licences

Clipper Pro runs FFmpeg as a separate program. The fetched build is BtbN's GPL shared build, whose licence is in `vendor/ffmpeg/LICENSE.txt`. Qt / PySide6 are used under the LGPL. The built app carries every licence in its `licenses/` folder (source: [`packaging/licenses/`](packaging/licenses)); the contact in `FFmpeg-source-offer.txt` is the maintainer's e-mail for the test releases.
