# Clipper Pro

A desktop app for trimming one video at a time with FFmpeg. Open or drop a video, preview it, mark the start and end, and save the clip, either losslessly in seconds or frame-exact with a re-encode.

Free, with no account, no ads and no telemetry. Cut a clip out of a video in seconds, on Windows and Linux.

<!-- screenshot: site/src/assets/screenshots/en/dark/main.png -->

Website and downloads: https://sygnator.github.io/clipper-pro/

## Download

Free, with no account, no ads and no telemetry. FFmpeg is included, so there is nothing else to install.

- [**ClipperPro-win64-setup.exe**](https://github.com/Sygnator/clipper-pro/releases/latest/download/ClipperPro-win64-setup.exe): the installer (Windows, recommended). It installs for your user only, no admin rights needed, and can add **Open in Clipper Pro** to the Explorer menu for video files.
- [**ClipperPro-win64-portable.zip**](https://github.com/Sygnator/clipper-pro/releases/latest/download/ClipperPro-win64-portable.zip): the portable ZIP. Unzip it anywhere, even to a USB stick, and run `ClipperPro.exe`. Settings, cache and logs stay in that folder.
- [**ClipperPro-x86_64.AppImage**](https://github.com/Sygnator/clipper-pro/releases/latest/download/ClipperPro-x86_64.AppImage): one file for most Linux distributions. Make it executable and run it.

Requirements: Windows 10 (version 1809 or later) or Windows 11, 64-bit; or Linux x86_64 with glibc 2.35 or newer (Debian 12, Ubuntu 22.04, Fedora 36, Arch or later) and FUSE 3, or run it with `--appimage-extract-and-run`.

To check a download, compare the file's SHA-256 with `SHA256SUMS` from the same release. All versions and release notes are on [GitHub Releases](https://github.com/Sygnator/clipper-pro/releases).

## Features

- Open a video with **Open video…**, drag and drop, `ClipperPro.exe <file>`, or **Open in Clipper Pro** in the Explorer menu. Supported: `.mp4 .mov .mkv .avi .webm .m4v`.
- One window: opening more videos from Explorer, or starting the app again, reuses the open window. With several files selected, the one you right-clicked is opened. A running cut is never interrupted.
- Preview it with play/pause, frame stepping and a timeline you can click to seek.
- The timeline shows keyframe ticks. **Ctrl+wheel** zooms around the playhead, and the wheel scrolls a zoomed timeline. Thumbnails on the timeline are off by default because they load slowly on large (4K) videos; turn them on in **File → Settings…**. An audio waveform under them shows where the sound is; it is off by default too, and turned on in the same place.
- Set the range by dragging the timeline handles, using the playhead (`I` / `O`), or typing a time such as `12.5`, `1:02,5` or `00:01:02.500`.
- **Several clips from one video:** set a range and press **Add to queue** (`Q`), repeat, then **Cut all**. The **Clips** panel on the right lists them (rename, edit the range, remove), the timeline shows them as numbered bands, and they are saved as `clip_01_<name>`, `clip_02_<name>`… next to the source or in a folder you choose, optionally in a new subfolder.
- Choose a mode:
  - **Fast (lossless copy):** no re-encoding, very quick. The clip starts at the keyframe before your start point. The timeline marks that keyframe with a dashed line and the window names its time, and **Snap start to keyframes** makes the start handle jump to keyframes so the clip starts exactly where you see it.
  - **Accurate (re-encode):** starts exactly on your frame. Uses H.264/AAC, or VP9/Opus for `.webm`.
- Progress bar and cancel. A cancelled or failed cut leaves no file behind and never damages an existing one.
- Errors show FFmpeg's last 20 lines under **Show details**.
- Polish or English UI, following the system language or the one chosen in Settings.
- Light, dark or system theme, switched live.

### Keyboard shortcuts

| Key | Action |
|---|---|
| Space | Play / pause |
| ← / → | Previous / next frame |
| Shift+← / Shift+→ | Back / forward 1 s |
| I / O | Set start / end at the playhead |
| Home / End | Jump to the start / end |
| Ctrl+O | Open a video |
| Ctrl+W | Close the video |
| Ctrl+, | Settings |
| Q | Add the range to the clip queue |
| F2 / Del | Rename / remove the selected queued clip |
| Ctrl+L | Show or hide the clip queue |
| Ctrl+Enter | Cut |
| Ctrl+Shift+Enter | Cut all queued clips |
| Esc | Cancel the running cut, or the range edit |
| Ctrl+Q | Quit |
| F1 | Show the keyboard shortcuts |

The **Playback** and **Clip** menus show the same keys, and on the timeline Ctrl+wheel zooms and the wheel scrolls.

## Using Clipper Pro

### Linux

Download `ClipperPro-x86_64.AppImage`, make it executable (`chmod +x ClipperPro-x86_64.AppImage`) and run it. It needs glibc 2.35 or newer (Debian 12+, Ubuntu 22.04+, Fedora 36+, Arch) and FUSE 3 (`fusermount3`); on a system without it, run it with `--appimage-extract-and-run`. It uses the desktop's own GLib, OpenGL, fontconfig, X11 and sound (PulseAudio or PipeWire) libraries, which every Linux desktop has, and brings the small X11 helper libraries Qt 6 needs. In Settings, the applications-menu check adds Clipper Pro to the menu and to "Open with" for video files.

### Settings

**File → Settings…** chooses the language, the theme (system, light or dark), the cut mode the app starts in, timeline thumbnails, the audio waveform and, in the built app on Windows, the Explorer menu entry. Language, thumbnails and the waveform change after a restart, which the app offers to do. On Linux, Settings has a check that adds Clipper Pro to the applications menu and to "Open with" for video files (it writes `~/.local/share/applications/clipper-pro.desktop`; if you move the AppImage, tick it again). **Help → About** shows the version, the FFmpeg build and the bundled licences.

Settings are saved in `%APPDATA%\ClipperPro\settings.ini` on Windows and `~/.config/ClipperPro/settings.ini` on Linux. **Portable mode:** if a `settings.ini` file sits next to the executable (the portable ZIP ships an empty one), settings, cache and logs all stay in that folder instead.

### Explorer menu (Windows)

The installer adds **Open in Clipper Pro** for video files if its Explorer task is ticked, and removes it on uninstall. The portable build adds or removes it with:

```sh
ClipperPro.exe --register-explorer
ClipperPro.exe --unregister-explorer
```

The entries are per user (`HKCU\Software\Classes`), need no admin rights and point at the exe they were registered from. Register again after moving the folder. On Windows 11 the entry is under **Show more options**.

FFmpeg is looked up in `CLIPPER_FFMPEG_DIR`, then `ffmpeg/` next to the app, then `vendor/ffmpeg/bin`, then `PATH`. It must be version 6 or newer. Logs are written to `%LOCALAPPDATA%\ClipperPro\logs` on Windows and `~/.local/state/ClipperPro/logs` on Linux.

## Development

> **Status:** phases 1–5 of [`REBUILD_PLAN.md`](REBUILD_PLAN.md): the MVP, the visual timeline, Explorer integration, the Windows build, and settings with themes. Phase 6, the Linux AppImage, is built too and comes out with 1.2.

### Running from source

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

```sh
uv run pytest                  # unit, integration (real FFmpeg) and UI tests
uv run ruff check . && uv run ruff format --check .
uv run pyright
```

- **Windows release:** `uv run python scripts/build_windows.py` compiles the app with Nuitka (MSVC needed) into `dist/ClipperPro/`, bundles FFmpeg and the licences, runs the built app's `--self-test`, and writes `dist/ClipperPro-win64-portable.zip`. With [Inno Setup 6](https://jrsoftware.org/isinfo.php) installed it also writes `dist/ClipperPro-win64-setup.exe`. A `v*` tag runs the same build in `.github/workflows/release.yml` and publishes both files, the Linux AppImage and `SHA256SUMS`. The file names carry no version, so `https://github.com/Sygnator/clipper-pro/releases/latest/download/<file>` always points at the latest stable release. Before a release, go through [`docs/release-checklist.md`](docs/release-checklist.md).
- **Phases:** the test suite is the contract for every phase. [`TEST_PLAN.md`](TEST_PLAN.md) describes it. Tests for later phases are skipped until `clipper_phase` in `pyproject.toml` is raised.
- **Translations:** after changing UI strings, run `uv run python scripts/translations.py update`, then translate the new entries in `src/clipper/i18n/clipper_pl.ts`, using Qt Linguist (`uv run pyside6-linguist`) or a text editor.
- **Design docs:** the decisions behind the design are in [`docs/adr/`](docs/adr), and the domain terms are in [`GLOSSARY.md`](GLOSSARY.md).

## Licences

Clipper Pro runs FFmpeg as a separate program. The fetched build is BtbN's GPL shared build, whose licence is in `vendor/ffmpeg/LICENSE.txt`. Qt / PySide6 are used under the LGPL. The built app carries every licence in its `licenses/` folder (source: [`packaging/licenses/`](packaging/licenses)), and **Help → About** lists them. Requests for the FFmpeg source go through [GitHub Issues](https://github.com/Sygnator/clipper-pro/issues).

Clipper Pro's own code is free software under the [GNU GPL version 3 or later](LICENSE). Anyone may use it, including at work, and share or change it under the GPL's terms.

### Name and logo

"Clipper Pro" and its logo identify this project and its official builds. The GPL covers the code, not the name: a modified version must use a different name and logo. Clipper Pro is free; the official downloads are on [GitHub Releases](https://github.com/Sygnator/clipper-pro/releases).
