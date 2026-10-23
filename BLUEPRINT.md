# Clipper Pro: blueprint for a rewrite

## 1. What the project is

It's a single-window Windows desktop app that trims one video file at a time. It works by calling ffmpeg as a subprocess.

- **App code:** one file, `video_cutter_gui.py` (~430 lines). It has two helper functions and one `VideoCutterApp` class.
- **No database, network APIs, authentication, config files, persistence or tests.** All state lives in memory for one session.
- **The interface is all in Polish.**

| File                                                   | Role                                                                                                                                     | Needed for a rewrite?          |
| ------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------ |
| `video_cutter_gui.py`                                  | The whole application                                                                                                                    | Yes                            |
| `VideoCutter.spec`                                     | PyInstaller build: one-file windowed exe with ffmpeg and ffprobe bundled                                                                 | Yes, as a concept              |
| `ffmpeg.exe`, `ffprobe.exe` (~100 MB each, gitignored) | Runtime dependency                                                                                                                       | Yes                            |
| `build/`, `dist/`                                      | Build output. `dist/` holds `ClipperPro.exe`, but the spec names the exe `VideoCutter`, so it was renamed or built from a different spec | No                             |
| `.claude/`, `skills-lock.json`                         | Claude Code tooling                                                                                                                      | No, nothing to do with the app |

## 2. Tech stack

- **Python 3.9+** (stated in the docstring) with the standard library only: `tkinter`/`ttk`, `subprocess`, `threading`, `re`, `pathlib`, `shutil`.
- **Optional `tkinterdnd2`** for drag and drop. The app detects it at import time and falls back to a plain `tk.Tk` without it. The existing build did bundle the tkdnd native files, through PyInstaller's hook.
- **ffmpeg and ffprobe**, called as external programs.
- **PyInstaller** packages it as `onefile`, `console=False`, `upx=True`, with the ffmpeg binaries in `binaries`.

## 3. Core workflow (must preserve)

1. **Load a video.** Use the file dialog (filter `mp4 mov mkv avi webm m4v`) or drop a file (only the first is used; `tk.splitlist` handles paths with spaces in `{}`). The path is resolved and checked for existence.
2. **Probe the duration** with:
   `ffprobe -v error -show_entries format=duration -of default=nokey=1:noprint_wrappers=1 <file>` and read the result as a float.
3. **Initialise the range.** Start = 0 and end = duration. Both sliders go from 0 to duration. Output defaults to `clip_<name>` in the source folder.
4. **Edit the range**, in two linked ways:
   - **Sliders:** each slider updates its text field live. Start can't go past end, and end can't go below start.
   - **Text fields plus "Ustaw" (Set):** a field is parsed, clamped to [0, duration] and to the other bound, then written back in normalised form.
   - **Accepted time formats:** `SS(.ms)`, `MM:SS(.ms)` or `HH:MM:SS(.ms)`, with a comma allowed as the decimal separator. The display format is `HH:MM:SS.mmm`.
5. **Choose the output** with a "Save as" dialog (MP4/MKV/MOV/all), or type a path.
6. **Cut.** The app re-applies both text fields, checks that end > start, creates the output folder, and asks before overwriting. Then it runs:
   `ffmpeg -y -ss <start> -i <in> -t <duration> -c copy -progress pipe:1 -nostats <out>`
   on a background thread.
7. **Progress.** It parses `out_time_ms=` (ffmpeg actually reports microseconds, and the code correctly divides by 1e6) against the clip length, and treats `progress=end` as 100%. UI updates go through `root.after(0, …)`. A separate thread drains stderr and keeps the last 20 lines to show on error.
8. **Finish, error or cancel.** On success it shows a dialog with the output path. On failure it shows the stderr tail. Cancel calls `process.terminate()`.
9. **Startup check.** If ffmpeg or ffprobe is missing, it shows a warning but doesn't block.

**Locating ffmpeg:** `resource_path()` returns `sys._MEIPASS/<name>` when frozen, and the bare name otherwise (so it's found on PATH or in the current folder).

## 4. Bugs and pitfalls (fix in the rewrite)

**Correctness**

- **Cancel shows a false error.** After `terminate()`, the worker thread sees a non-zero exit code and calls `finish_error`, so the user gets a "Błąd ffmpeg" (ffmpeg error) dialog after cancelling. The partial output file is also left on disk.
- **Typing both times can silently produce the wrong range.** `start_cut` applies start before end. With a range of 0–10, typing start=20 and end=30 clamps start to the old end (10), so the clip is 10–30.
- **A parse error doesn't stop the cut.** `apply_*_entry` shows an error and returns, but `start_cut` carries on with the old values.
- **Output can equal input.** Nothing checks for this, and `-y` makes ffmpeg overwrite the source while reading it, which can corrupt it.
- **Timestamp rounding.** `seconds_to_time` can produce `SS=60.000` (for example 59.9996 → `00:00:60.000`). Passing plain seconds (`"%.3f"`) to ffmpeg avoids this.

**Robustness**

- **Text decoding of ffmpeg output.** `Popen(..., text=True)` decodes with the system code page (cp1250). Non-ASCII paths or messages can crash the stderr reader thread. If that happens, nothing drains stderr, the pipe fills up and ffmpeg can hang. Use `encoding="utf-8", errors="replace"`.
- **Console windows flash.** In the windowed exe, every ffprobe and ffmpeg call opens a console window. Pass `creationflags=subprocess.CREATE_NO_WINDOW`.
- **ffprobe blocks the UI.** It runs on the UI thread, which can freeze on large or network files. Its `CalledProcessError` message also leaves out stderr, so errors aren't informative.
- **Windows only.** The `.exe` names are hard-coded, and the warning text mentions PATH even when the binaries are bundled.

**Behaviour to document or rethink**

- **`-c copy` with `-ss` before `-i` cuts on keyframes.** The start can land before the requested time or show frozen frames at the beginning, so it isn't frame-accurate. It's also not container-safe: copying, say, an AVI codec into `.mp4` can fail.
- **Packaging cost.** A one-file exe with ~200 MB of ffmpeg unpacks to a temp folder on every launch, which is slow. `upx` adds little here.

**Cosmetic**

- The unused `shlex` import, the unused `app` variable, the redundant `universal_newlines`, and the typo "Nazwa/pliki wyjściowy" in a label.

## 5. Essential vs. unnecessary

**Keep:**

- Load by dialog and drag and drop
- Probing the duration
- The start/end range with sliders and typed times, kept in sync and clamped
- Flexible time parsing
- The default output name and the overwrite prompt
- Lossless copy-cut
- Real progress reporting
- Cancel
- Showing the stderr tail on error
- Bundled ffmpeg in a standalone exe

**Simplify:**

- Drop the "Ustaw" buttons and validate on Enter or focus-out instead, or once when the cut starts. That removes the ordering bug.
- Have one source of truth for start and end in seconds, with the UI as a view of it.
- Pass seconds straight to ffmpeg.
- Collapse the two reader threads into one (for example `stderr=STDOUT`, or read progress from a file).

**Worth adding (optional):**

- An **Accurate (re-encode)** mode alongside **Fast (copy)**.
- Keep the source extension by default.
- Delete the partial output on cancel or error.
- Run the probe in the background.
- Handle ffmpeg errors when no exe is bundled.

## 6. Suggested rewrite shape

```
core/time.py      parse_time(str)->float, format_time(float)->str   (pure, unit-testable)
core/ffmpeg.py    locate_binaries(), probe_duration(path),
                  cut(in, out, start, end, mode, on_progress, cancel_event) -> Result
ui/app.py         Tk window; holds state {path, duration, start, end, output}; no subprocess code
main.py
```

This keeps all the ffmpeg handling (encoding, `CREATE_NO_WINDOW`, cancel semantics, progress parsing) in one testable module. The UI framework is then interchangeable: Tk is still fine, or PySide6 if you want a video preview.

## 7. Recommendations

### 7.1 What the new requirements imply

| Requirement                                    | What it demands technically                                                                                                                                                                                                              |
| ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Built-in mini player                           | Real video decoding inside the UI. It must play **everything the cutter accepts** (MP4, MOV, MKV, AVI, WebM; H.264, HEVC, VP9, AV1…), seek precisely, and step frame by frame. This is the hardest requirement and it decides the stack. |
| Visual timeline                                | A custom-drawn widget: thumbnail strip, playhead, draggable in/out handles, zoom, and ideally keyframe markers, so users can see where a `-c copy` cut will actually snap (see §4).                                                      |
| Drag and drop + Explorer "Open in Clipper Pro" | Native file drag and drop, a shell registration (registry or package manifest), and **single-instance handling** so a second launch passes the file to the window that's already open.                                                   |
| Language + light/dark themes                   | A real i18n system (translation catalogs, not hard-coded Polish strings) and palette-based theming that can follow the OS.                                                                                                               |
| No runtime install, portable, Linux later      | A self-contained build (runtime bundled), a relocatable folder, settings that can live next to the exe, and a toolkit with first-class Linux support.                                                                                    |
| FFmpeg stays                                   | Keep the **ffmpeg CLI as a subprocess** for cutting. It runs in its own process, cancelling is just a kill, there's no linking or licensing entanglement, and it already works.                                                          |

The key point: the application logic is tiny (see §3). The performance-critical work happens inside FFmpeg and the video decoder, not in the app's own code. So the language barely matters for speed. What matters most is **how well the video player is integrated and the quality of the UI toolkit.**

### 7.2 Options compared

| Stack                           | Video preview                                                                                                                                                     | UI quality / custom timeline                                                                                                                  | Package size & portability                                                       | Linux                                              | Maintainability                                                           | Verdict                                            |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- | -------------------------------------------------- | ------------------------------------------------------------------------- | -------------------------------------------------- |
| **Python + PySide6 (Qt 6)**     | Qt Multimedia has used an FFmpeg backend by default since Qt 6.5, so it plays what FFmpeg plays. libmpv (via `python-mpv`) is an upgrade path.                    | Very good. `QPainter` and `QGraphicsView` suit a timeline; native drag and drop; Fusion style plus palettes for themes; Qt Linguist for i18n. | Self-contained folder, roughly 80–150 MB with Qt and FFmpeg. No runtime install. | First-class                                        | High. Keeps the current language and knowledge; the codebase stays small. | **Recommended**                                    |
| C++ + Qt 6                      | Same as above, plus direct access to the libmpv and FFmpeg APIs                                                                                                   | Same as above                                                                                                                                 | Smallest Qt option, fastest startup                                              | First-class                                        | Lower. More code, slower iteration, more build tooling (CMake, vcpkg).    | Only if you prefer C++ or need builds under ~50 MB |
| .NET 8 + Avalonia + LibVLCSharp | VLC plays nearly everything. Embedding it in Avalonia has had limitations with drawing UI over the video ("airspace").                                            | Good. XAML styling, themes built in.                                                                                                          | Self-contained single file, ~70–120 MB plus libVLC                               | Good                                               | Good, if you know C#                                                      | Solid runner-up                                    |
| Flutter + media_kit (libmpv)    | Excellent (mpv)                                                                                                                                                   | Good; custom painting is easy                                                                                                                 | ~50–100 MB folder                                                                | Good                                               | Good, but means Dart plus native plugins                                  | Viable; smaller desktop ecosystem                  |
| Tauri (Rust + web UI)           | The weak point. WebView2 / WebKitGTK `<video>` won't play MKV or AVI and has limited HEVC support, so you'd need proxy transcoding or a native player workaround. | Excellent web UI                                                                                                                              | Tiny on Windows (~10 MB; WebView2 is preinstalled)                               | Works, but codecs depend on the distro's GStreamer | Two languages (Rust and JS)                                               | Not recommended for a video tool                   |
| Electron                        | Chromium codecs, with the same container and codec gaps as Tauri                                                                                                  | Excellent web UI                                                                                                                              | Heavy (150 MB+ before FFmpeg), high RAM use                                      | Good                                               | Fine                                                                      | Not recommended                                    |
| Python + Tkinter (current)      | No video support; would need workarounds such as pushing frames into a canvas                                                                                     | Dated; no real theming, weak custom widgets                                                                                                   | Small                                                                            | OK                                                 | —                                                                         | Outgrown                                           |

### 7.3 Recommended stack

**Python 3.12+ with PySide6 (Qt 6.8 LTS line), Qt Widgets, Qt Multimedia, and the FFmpeg CLI.**

Is Python still the best choice? Yes, for this app:

- The app's own code is orchestration: state, UI, and launching FFmpeg. Python is fast enough for that, and the heavy work runs in C and C++ (Qt, FFmpeg).
- Qt covers the hard requirements natively, from the same code: video playback, a custom-painted timeline, drag and drop, i18n, theming and Linux support.
- It keeps the existing knowledge and logic (time parsing, ffmpeg commands, progress parsing).
- The trade-offs: a bigger download than C++ or Tauri, a slightly slower cold start, and antivirus tools sometimes flag packaged Python apps. Nuitka and code signing reduce the last problem.

**Building blocks**

| Concern            | Choice                                                                                                                                                                                                                                                                                                                                             |
| ------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| UI toolkit         | PySide6 (the official Qt bindings, LGPL). Use Qt Widgets rather than QML: it's simpler from Python, and a `QPainter` timeline is straightforward. QML is the alternative if you want an animated, touch-style UI.                                                                                                                                  |
| Player             | `QMediaPlayer` + `QVideoWidget` (FFmpeg backend). Hide it behind a small `Player` interface (`load`, `play`, `pause`, `seek(seconds)`, `step_frame(±1)`, `position_changed`). You can then swap in **libmpv** (`python-mpv`) if you need precise frame stepping or `hr-seek` (mpv's exact seeking).                                                |
| Timeline           | A custom `QWidget` drawn in `paintEvent`: thumbnail strip, playhead, in/out handles, zoom and scroll, keyframe ticks. Generate thumbnails and keyframe lists with ffmpeg/ffprobe off the UI thread, and cache them per file.                                                                                                                       |
| FFmpeg integration | `QProcess` instead of `subprocess` plus threads. It's event-driven (no reader threads, no `root.after`), `kill()` gives a clean cancel, and its signals deliver output on the UI thread. On Windows, make sure no console window appears; if one does, set `CREATE_NO_WINDOW` through `setCreateProcessArgumentsModifier`. Decode output as UTF-8. |
| Settings           | `QSettings` in INI format. **Portable mode:** if a `portable.ini` / `settings.ini` exists next to the exe, use it. Otherwise use `%APPDATA%` (Windows) or `~/.config` (Linux).                                                                                                                                                                     |
| i18n               | `self.tr()` everywhere, `.ts` catalogs edited in Qt Linguist, compiled to `.qm` and loaded with `QTranslator`. Start with Polish and English, and apply language changes at startup (live switching is optional).                                                                                                                                  |
| Themes             | Fusion style with light and dark `QPalette`s, defaulting to "follow system" via `QStyleHints.colorScheme()` (Qt 6.5+). Keep the timeline's custom colours in the palette too, so it changes theme with the rest of the app.                                                                                                                        |
| Single instance    | `QLocalServer` / `QLocalSocket`. A second launch sends its file path to the window that's already open, then exits. The Explorer context menu feels broken without this.                                                                                                                                                                           |
| Tooling            | `uv` (environments, lock file), `ruff` (lint and format), `pyright` or `mypy` (types), `pytest` + `pytest-qt` (tests), and a GitHub Actions matrix (Windows + Ubuntu) that builds the release artifacts.                                                                                                                                           |

### 7.4 Packaging and distribution

- **Bundler:** **Nuitka** in `--standalone` mode, with its PySide6 plugin. It compiles to C, which gives faster startup and fewer antivirus false positives than PyInstaller. PyInstaller in **onedir** mode is the simpler fallback.
- **Ship a folder build, not a one-file exe.** A one-file build unpacks ~200 MB into a temp folder on every launch (the pitfall noted in §4). A folder build also makes it easy for users to replace the LGPL Qt libraries, which the licence requires.
- **Windows deliverables:**
  1. **Portable ZIP:** unzip and run, with settings stored next to the exe.
  2. **Installer** (Inno Setup): per-user install with no admin rights, a Start menu entry, an optional "Open in Clipper Pro" context menu, and an uninstaller that removes the registry entries.
  3. Later, optionally, **MSIX**. It's only needed for a top-level entry in the Windows 11 context menu (see §7.5).
- **Code signing:** sign the exe and installer (for example with Azure Trusted Signing or an OV certificate) to reduce SmartScreen and antivirus warnings.
- **FFmpeg build:** use an **LGPL "shared" build** (for example from BtbN's FFmpeg-Builds). `ffmpeg.exe` and `ffprobe.exe` then share their DLLs, so the total is much smaller than two static ~100 MB executables. Stream copy and common re-encoding work without GPL-only components. If you want x264/x265 re-encoding, you need a GPL build, and distributing it means meeting GPL obligations (licence text, source offer). Put FFmpeg in an `ffmpeg/` subfolder and look there first, then on PATH.
- **Linux (later):** AppImage first, since it's one portable file and closest to the portable ZIP. Add Flatpak if you want store distribution. Ship a `.desktop` file with `MimeType=video/*` so "Open with" works in file managers. Bundle FFmpeg here too, because distro builds vary.

### 7.5 Windows Explorer integration

- **Classic context menu entry.** This works on every Windows version; on Windows 11 it appears under "Show more options". Add per-user registry keys (no admin needed) for each supported extension:
  `HKCU\Software\Classes\SystemFileAssociations\.mp4\shell\ClipperPro`, with `(Default) = "Open in Clipper Pro"`, an `Icon` value, and a `command` subkey set to `"C:\…\ClipperPro.exe" "%1"`.
- **"Open with" entry.** Register `HKCU\Software\Classes\Applications\ClipperPro.exe` with `SupportedTypes`. The app then shows up in "Open with" without becoming the default player.
- **A top-level entry in the Windows 11 menu** needs an `IExplorerCommand` handler plus package identity (MSIX or a sparse package). That's significant extra work, so defer it.
- Have the installer write these keys, and also offer "Add/remove Explorer integration" in Settings. That way the portable build can register itself too, using its current exe path.
- Single-instance forwarding (§7.3) means right-clicking several files doesn't open several windows.

### 7.6 Architecture for future growth

```
clipper/
  core/                     # pure Python, no Qt widgets; unit-tested
    timecode.py             # parse/format; seconds are the single source of truth
    project.py              # Session state: source, duration, in/out, output, mode
    ffmpeg/
      locate.py             # bundled folder -> PATH; version check
      probe.py              # duration, streams, keyframe times
      jobs.py               # build cut commands (copy / accurate); progress parser
      runner.py             # QProcess wrapper: start, progress signal, cancel, cleanup partial output
      thumbnails.py         # timeline thumbnails, cached
  player/
    base.py                 # Player interface
    qt_player.py            # QMediaPlayer implementation (libmpv later if needed)
  ui/
    main_window.py
    timeline.py             # custom-painted timeline widget
    settings_dialog.py
    theme.py                # palettes, follow-system logic
  platform/
    single_instance.py
    shell_integration_win.py    # register/unregister context menu
  i18n/                     # .ts sources, compiled .qm
  main.py
```

Principles:

- **One state model, many views.** The player, timeline, time fields and output panel all read and write the same `Session` object, with times in seconds as floats. This removes the ordering bugs listed in §4.
- **Keep FFmpeg command building pure.** It takes the session and options and returns an argument list, which makes it trivial to unit-test and extend.
- **Keep platform-specific code in small modules** (`platform/`). Linux support then means adding a module, not editing the UI.
- **Leave room for the likely next features:** an "Accurate" (re-encode) mode, a queue of several cuts from one file, multiple segments per file (a cut list), an audio waveform on the timeline, and export presets. The structure above supports all of these without a redesign.

### 7.7 Suggested delivery order

1. Core (timecode, probe, job building, runner) with tests. This fixes the bugs from §4.
2. Main window with the player, time fields, and cut/progress/cancel. This matches today's features.
3. Visual timeline (thumbnails, handles, keyframe markers).
4. Single instance, drag and drop, Explorer integration, installer and portable ZIP.
5. Settings: language (PL/EN) and themes.
6. Linux build (AppImage) via CI.
