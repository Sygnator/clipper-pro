# Clipper Pro: rebuild plan

> **Status:** proposed · **Date:** 2026-10-23 · **Baseline:** commit `12dd79f` (`master`)
> **Requirements source:** `BLUEPRINT.md` (cited below as §N). Where this plan departs from the blueprint, it says so explicitly.

## 1. Purpose and scope

Clipper Pro is a single-window desktop tool that losslessly trims one video at a time using the FFmpeg CLI. The current implementation (`video_cutter_gui.py`, Tkinter) works, but it has the correctness and robustness defects listed in §4. It also can't grow into the product described in §7: a mini player, a visual timeline, Explorer integration, PL/EN, themes, portable and installer builds, and Linux.

**Goal:** rebuild the app on the stack recommended in §7.3 (**Python 3.12+, PySide6 / Qt 6.8 LTS, Qt Widgets, Qt Multimedia, FFmpeg CLI as a subprocess**). The rebuild must:

1. preserve every behaviour in the §3 core workflow,
2. fix every defect in §4, each with a regression test,
3. deliver the §7 features in independently shippable phases (§7.7 order).

**Confirmed decisions**
- Target the full §7 vision, phased. Phase 2 is the parity milestone; the legacy app is retired there.
- Bundle the **GPL shared** FFmpeg build (BtbN `ffmpeg-n8.x-latest-win64-gpl-shared`, and `linux64-gpl-shared` later) so Accurate mode can use libx264/libx265. This **departs from §7.4**, which suggests LGPL. Consequence: every release ships the GPL text and a source offer for FFmpeg (see §8.4).

**Out of scope for this plan:** multiple segments per file, a cut queue, audio waveforms, export presets, MSIX packaging, and a top-level Windows 11 context menu (§7.5, §7.6). The architecture leaves room for all of them (see §3.5).

---

## 2. Current-state analysis

### 2.1 What exists

| Artifact | Assessment | Fate |
|---|---|---|
| `video_cutter_gui.py` | One `VideoCutterApp` class mixes UI, state, subprocess handling and parsing. There are no tests. | Reference for behaviour and Polish strings. Deleted at the end of Phase 2. |
| `VideoCutter.spec` | PyInstaller one-file build, `upx=True`, `console=False`. The exe name (`VideoCutter`) doesn't match `dist/ClipperPro.exe`. | Replaced by a Nuitka standalone folder build. Deleted in Phase 2. |
| `ffmpeg.exe`, `ffprobe.exe` (repo root, gitignored) | gyan.dev 8.1.2 essentials, GPL **static**, ~100 MB each | Replaced by `scripts/fetch_ffmpeg.py` → `vendor/ffmpeg/` (gitignored, checksum-pinned) |
| `build/`, `dist/` | Stale output | Ignored; cleaned locally |
| `README.md` | Describes the legacy app | Rewritten in Phase 2 |
| `.claude/`, `skills-lock.json` | Tooling | Untouched |

### 2.2 Logic worth carrying over (rewritten, not copied)

- Time parsing rules (`time_to_seconds`, `video_cutter_gui.py:47`): `SS(.ms)`, `MM:SS(.ms)`, `HH:MM:SS(.ms)`, comma as the decimal separator.
- The default output name `clip_<source name>` in the source folder (`:258`). It already keeps the source extension.
- Progress semantics (`:395-406`): `out_time_ms` is really microseconds, and `progress=end` means 100%.
- The stderr tail (last 20 lines) on failure (`:413`).
- The Polish UI wording becomes the seed of `clipper_pl.ts`. The source strings move to English.

### 2.3 Defect inventory

Every item in §4 is confirmed against the code. Appendix A maps each one to its fix and its test.

- Cancel → false "Błąd ffmpeg" dialog, and the partial file stays (`cancel_cut` `:438` + `run_ffmpeg` `:408-414`).
- Order-dependent clamping when both times are typed (`start_cut` `:324-325`).
- A parse error doesn't abort the cut (`apply_*_entry` returns silently, `:296-298`).
- The output can equal the input. `-y` then overwrites the source mid-read (`:348-358`).
- `seconds_to_time(59.9996)` → `00:00:60.000` (`:39-44`).
- `text=True` decodes with cp1250, so the stderr reader can crash, the pipe fills and ffmpeg hangs (`:374-381`).
- Console windows flash in the windowed exe. ffprobe blocks the UI thread, and its errors leave out stderr (`:262-271`).
- `.exe` names are hard-coded, and the warning text mentions PATH even when the binaries are bundled (`:181-187`).
- Cosmetic: the unused `shlex` and `app`, the redundant `universal_newlines`, and the label typo "Nazwa/pliki wyjściowy".

---

## 3. Target architecture

### 3.1 Repository layout

```
pyproject.toml            uv project; ruff, pyright, pytest config
uv.lock
GLOSSARY.md               domain terms (see Appendix C)
docs/adr/                 decision records (see §4)
src/clipper/
  __main__.py             `python -m clipper [file]`
  main.py                 builds QApplication, wires the modules, CLI parsing, --self-test
  core/                   NO QtWidgets/QtGui; pure modules import no Qt at all
    timecode.py           parse_time, format_time, ffmpeg_seconds              (pure)
    session.py            Session: source, media info, range, output, mode    (pure)
    opening.py            SourceOpener: probe → Session.load → keyframes; drops stale answers (pure)
    ffmpeg/
      locate.py           find binaries: env override → <app>/ffmpeg → PATH; version check
      readiness.py        does the located ffmpeg run, and is it 6.0+? one check for the app and --self-test
      process.py          FfmpegProcess: the single QProcess wrapper (QtCore only)
      probe.py            parse_probe_json (pure) + probe()/probe_keyframes() via FfmpegProcess
      jobs.py             plan_cut(session, opts) -> CutJob | list[Problem]     (pure)
      progress.py         ProgressParser: bytes in → progress events out        (pure)
      runner.py           CutRunner: start(job), cancel(); progress/finished signals
      thumbnails.py       ThumbnailService: bounded-concurrency extraction + cache
  player/
    base.py               Player protocol
    qt_player.py          QMediaPlayer + QVideoWidget + QAudioOutput adapter
    fake_player.py        test adapter (lives in tests/ if preferred)
  ui/
    main_window.py        composes the views; owns no media or process logic
    timeline.py           custom-painted TimelineWidget
    range_editor.py       the Range's two time fields: parse, flag, commit together (A3, A4)
    output_panel.py       output path, Save as, mode selector
    dialogs.py            error dialog with details (stderr tail), about/licences
    settings_dialog.py    language, theme, default mode, Explorer integration
    apply_settings.py     applies an accepted Settings dialog: theme, default mode, restart prompt
    explorer_menu.py      set_registered(): Explorer menu on/off + shell notify, for the CLI and Settings
    theme.py              Fusion + palettes, follow system, timeline colour tokens
    i18n.py               load_translator(), system-locale → pl/en
  platform/
    paths.py              app dir (frozen/dev), portable detection, settings/cache/log dirs
    settings.py           AppSettings: typed QSettings INI wrapper (language, theme, default mode)
    single_instance.py    QLocalServer/QLocalSocket forwarding
    shell_integration_win.py   HKCU register/unregister/status via winreg
  i18n/
    clipper_pl.ts, clipper_en.ts   (sources) → .qm compiled at build time
tests/
  unit/  integration/  ui/  conftest.py (fixture-video generation)
scripts/
  fetch_ffmpeg.py         download pinned FFmpeg build, verify SHA-256, unpack to vendor/ffmpeg
  build_windows.py        Nuitka build → dist/ClipperPro/ → portable zip
  build_linux.py          Nuitka build → build/AppDir → AppImage (Phase 6); the .desktop
                          file comes from platform/desktop_entry_linux.py
packaging/
  windows/clipper.iss     Inno Setup script
  licenses/               GPL/LGPL texts, FFmpeg source offer, third-party notices
.github/workflows/        ci.yml (lint, types, tests: windows + ubuntu), release.yml
```

**Departure from §7.6:** `core/project.py` is named `core/session.py`, after the concept it holds. Two modules are added. `ffmpeg/process.py` is the one place that knows how to launch a process (encoding, no-window, kill). `ffmpeg/progress.py` keeps progress parsing pure and testable.

### 3.2 Dependency rules (enforced by a test that inspects imports)

```
ui  ──►  player, core, platform
player ──► QtMultimedia only (no core.ffmpeg)
core.ffmpeg.{process,runner,probe,thumbnails} ──► QtCore only (thumbnails may also use QtGui.QImage)
core.{timecode,session}, core.ffmpeg.{jobs,progress}, probe parsing ──► stdlib only
platform ──► stdlib (+ QtCore/QtNetwork for single_instance)
```

Nothing in `core` imports from `ui`. User-facing strings live only in `ui`, and `core` reports problems as enums or typed errors that the UI translates.

### 3.3 Module interfaces (deep modules, small surfaces)

```python
# core/timecode.py
def parse_time(text: str) -> float            # raises TimecodeError; accepts SS, MM:SS, HH:MM:SS, ',' or '.'
def format_time(seconds: float) -> str        # "HH:MM:SS.mmm"; rounds to integer ms FIRST (no "60.000")
def ffmpeg_seconds(seconds: float) -> str     # "%.3f" — what goes on the ffmpeg command line

# core/session.py
class CutMode(Enum): FAST_COPY; ACCURATE
class Problem(Enum): NO_SOURCE; NO_OUTPUT; EMPTY_RANGE; OUTPUT_IS_SOURCE; OUTPUT_DIR_MISSING ...
@dataclass(frozen=True) class MediaInfo: duration, container, streams(codec, fps, w, h), keyframes|None
class Session:                                 # single source of truth; times are float seconds
    def load(source: Path, info: MediaInfo)    # range := [0, duration]; output := default; mode kept
    def set_start(t) / set_end(t)              # clamp to [0, duration] ONLY — never to the other bound
    def set_output(path) / set_mode(mode)
    def problems() -> list[Problem]            # inverted/empty range is a Problem, not a silent clamp
    def subscribe(callback) -> unsubscribe     # observer; views re-read state on change

# core/ffmpeg/jobs.py
@dataclass(frozen=True) class CutJob: argv, source, final_output, temp_output, clip_duration, mode
def plan_cut(session: Session, ffmpeg: Path, opts: CutOptions) -> CutJob | list[Problem]

# core/ffmpeg/runner.py
class CutRunner(QObject):
    progress = Signal(float)                   # 0.0–1.0
    finished = Signal(CutResult)               # status: SUCCEEDED | FAILED | CANCELLED; stderr_tail; output
    def start(job: CutJob) -> None
    def cancel() -> None

# player/base.py
class Player(Protocol):
    def load(path) / play() / pause() / seek(seconds) / step_frame(n: int)
    position_changed, duration_changed, playing_changed, error  (signals)
```

**Seams:** `Player` has two adapters (`QtPlayer` and `FakePlayer`), so it's a real seam, and libmpv can become a third (§7.3). `CutRunner` takes a `CutJob`, and the UI tests use a fake runner with the same signals. `shell_integration_win` reaches the registry through a three-method `Registry` protocol, with `winreg` in production and an in-memory dict in tests.

### 3.4 Key flows

**Load:** a dialog, a drop, a CLI argument or a single-instance message → `MainWindow.open(path)` → resolve the path and check it exists → `probe()`, which is **async** through QProcess, so the UI keeps responding and the status shows "Reading…" → `Session.load()` → every view refreshes → `player.load()` → keyframes and thumbnails are requested in the background (Phase 3).

**Edit range:** timeline handles and the time fields write to `Session`. Handles can't cross because the widget's drag constraint keeps a minimum gap of one frame. Typed values commit on Enter or focus-out and are clamped only to [0, duration]. If a commit inverts the range, the field shows an error state and **Cut is disabled**; nothing is silently moved. Clicking Cut first commits both fields, then aborts if either fails to parse.

**Cut:**
1. `plan_cut()` validates the session, including output ≠ source (`os.path.samefile` when the output exists, otherwise `normcase(resolve())`) and an existing or creatable output folder.
2. The overwrite prompt appears if `final_output` exists.
3. `CutRunner.start()` runs ffmpeg writing to a temp file next to the target (`<stem>.clipper-part<ext>`, so ffmpeg still infers the muxer).
4. Progress comes from stdout; stderr goes into a 20-line ring buffer.
5. On exit 0, `os.replace(temp, final)` makes the replacement atomic, so an existing file is replaced only after success. On failure or cancel, the temp file is deleted, and **cancel emits CANCELLED with no error dialog.**

### 3.5 Room for growth (§7.6)

A cut list or queue becomes `Session.ranges: list[Range]` plus a job queue that feeds the same `CutRunner`. Export presets are `CutOptions` profiles in settings. An audio waveform is a second track in `TimelineWidget`, fed by a `WaveformService` that mirrors `ThumbnailService`. libmpv is a new `Player` adapter. None of these change the interfaces above.

---

## 4. Key technical decisions

Each decision gets a short ADR in `docs/adr/` (format from the `domain-modeling` skill). The list below holds only decisions that are hard to reverse, surprising, or a real trade-off.

| # | Decision | Rationale | Fallback |
|---|---|---|---|
| 0001 | PySide6 (Qt 6.8 LTS) + Qt Widgets | §7.2/§7.3: Qt plays what FFmpeg plays, `QPainter` timeline, native DnD, i18n, theming, Linux | — |
| 0002 | FFmpeg **CLI subprocess**, not libav bindings | §7.1: process isolation, cancel = kill, no linking entanglement | — |
| 0003 | **GPL shared** FFmpeg build bundled in `ffmpeg/` subfolder | Enables x264/x265 Accurate mode; shared DLLs ≈ half the size of two static exes | LGPL build + native `mpeg4`/AAC encoders |
| 0004 | `QProcess` for all external processes, no Python threads | Signals arrive on the UI thread, so there are no `after(0)` hops and no reader threads (§5 "collapse readers") | — |
| 0005 | Write to temp file + atomic `os.replace` | Source and existing outputs are never corrupted. Cancel and failure leave nothing behind | — |
| 0006 | Typed times never cross-clamp; an invalid range blocks Cut | Removes the ordering bug at its root rather than special-casing it | — |
| 0007 | Nuitka `--standalone` **folder** build | §7.4: fast start, fewer AV false positives, LGPL Qt replaceable | PyInstaller `--onedir` |
| 0008 | Settings in QSettings INI; portable when `settings.ini` sits next to the exe | §7.3 portable mode, with a single rule users can understand | — |

Smaller choices that don't need an ADR: `uv`, `ruff` (lint + format), `pyright` (strict on `core/`, basic elsewhere), `pytest` + `pytest-qt`, and English source strings with Polish as a translation.

---

## 5. Behaviour specification (what "done" means)

### 5.1 Preserved from §3
- File dialog filter `*.mp4 *.mov *.mkv *.avi *.webm *.m4v` + all files. On drop, only the first file is used.
- Duration from ffprobe, read through `-print_format json -show_format -show_streams` (a superset of today's call). If the format duration is `N/A`, fall back to the longest stream duration, then fail with a clear message.
- Range initialised to [0, duration]. Output defaults to `clip_<source name>` in the source folder.
- Accepted time formats as in §3.4. The display format is `HH:MM:SS.mmm`.
- "Save as" with MP4/MKV/MOV/WebM/all, or a typed path. The output folder is created and overwriting needs confirmation.
- Fast (copy) cut with real progress, cancel, and the stderr tail on error.
- A missing-ffmpeg warning that doesn't block. The app shows a non-modal banner naming where it looked (bundled folder, PATH), and the Cut button explains why it's disabled.

### 5.2 FFmpeg command reference

**Common prefix:** `ffmpeg -hide_banner -nostdin -y -ss <ffmpeg_seconds(start)> -i <source> -t <ffmpeg_seconds(end-start)>`. `-y` is safe now because the target is always a fresh temp file.

| Mode | Codec arguments | Suffix |
|---|---|---|
| Fast (copy) | `-c copy -avoid_negative_ts make_zero` | `-progress pipe:1 -nostats <temp_output>` |
| Accurate, mp4/mov/m4v/mkv | `-c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k` (+ `-movflags +faststart` for mp4/mov/m4v) | same |
| Accurate, webm | `-c:v libvpx-vp9 -crf 32 -b:v 0 -row-mt 1 -c:a libopus -b:a 160k` | same |
| Accurate, avi | `-c:v libx264 -preset medium -crf 18 -c:a libmp3lame -b:a 192k` | same |

- Stream selection keeps FFmpeg's defaults (one video and one audio stream), as today. An "all streams" (`-map 0`) option is deferred.
- With input seeking, Accurate mode is frame-accurate. Fast mode starts at the keyframe at or before the in-point; the timeline shows this as the "effective start" (Phase 3).
- **Progress:** read `out_time_us` first, then `out_time_ms`. Both are microseconds, and `N/A` is ignored. `progress=end` → 1.0. Output is decoded as UTF-8 with `errors="replace"`, and partial lines are buffered across chunks.

### 5.3 New in this rebuild (by phase)
Accurate mode, the mini player with frame stepping, the visual timeline with thumbnails and keyframe ticks, single-instance forwarding, Explorer "Open in Clipper Pro" and "Open with", PL/EN, light/dark/system themes, portable ZIP + installer, and the Linux AppImage.

**Keyboard shortcuts (Phase 2):**

| Key | Action |
|---|---|
| Space | Play/pause |
| ← / → | ±1 frame |
| Shift+← / → | ±1 s |
| I / O | Set in/out at the playhead |
| Home / End | Jump to in/out |
| Ctrl+O | Open |
| Ctrl+Enter | Cut |
| Esc | Cancel the cut |

---

## 6. Development phases

Each phase ends with a working, tested app on `master`. The work happens on feature branches merged by PR, and CI must be green. Exit criteria are hard gates.

### Phase 0: Foundation (S)
- Install `uv` and run `uv lock`. `pyproject.toml` and the acceptance test suite (`tests/`, specified in `TEST_PLAN.md`) already exist. The suite is gated by phase: raise `clipper_phase` in `pyproject.toml` as each phase completes.
- Write `scripts/fetch_ffmpeg.py`. It pins the BtbN release URL and SHA-256, unpacks to `vendor/ffmpeg/`, and keeps the `LICENSE`/`README`. Add `vendor/` to `.gitignore`.
- Create the `src/clipper` skeleton, `python -m clipper` opening an empty `QMainWindow`, and the import-rule test.
- Write `.github/workflows/ci.yml` with a matrix of `windows-latest` and `ubuntu-latest` that runs ruff, pyright and pytest (Linux with `QT_QPA_PLATFORM=offscreen`) and fetches FFmpeg for the integration tests.
- Write `GLOSSARY.md` (Appendix C) and ADRs 0001–0008.
- **Exit:**
  - `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest` passes locally and in CI on both OSes.
  - `uv run python -m clipper` opens a window.

### Phase 1: Core and bug fixes (M) (§7.7 step 1)
- `timecode.py`, `session.py`, `jobs.py`, `progress.py`, and probe JSON parsing, all pure and table-tested.
- `locate.py`: lookup order is `CLIPPER_FFMPEG_DIR` → `<app_dir>/ffmpeg/` → `vendor/ffmpeg/bin` (dev only) → PATH. Executable names come from the platform (`.exe` only on Windows). `ffmpeg -version` must report major ≥ 6.
- `process.py`: a QProcess wrapper with UTF-8 decoding, `kill()` to cancel, and a "failed to start" error. It relies on Qt's default no-console behaviour for GUI processes on Windows, which gets verified in the frozen build in Phase 4. If a window flashes, the fallback is `setCreateProcessArgumentsModifier` with `CREATE_NO_WINDOW`.
- `probe.py` (async), `runner.py` (temp file + atomic replace, CANCELLED path, stderr ring buffer).
- A headless `--self-test` CLI flag that locates ffmpeg, generates a 2-second lavfi clip in a temp folder, probes it, cuts it in both modes and exits 0 or 1. CI and packaging use it.
- **Exit:**
  - Every Appendix A regression test passes.
  - `core/` line coverage is ≥ 90%.
  - `uv run python -m clipper --self-test` exits 0 on both OSes.

### Phase 2: Main window and parity (M) (§7.7 step 2) **→ legacy retired**
- `MainWindow` with:
  - a drop zone plus Ctrl+O,
  - the `QtPlayer` video area with transport (play/pause, ±frame, position readout),
  - **timeline v0** (a range bar with in/out handles and a playhead, with no thumbnails yet), which replaces the two sliders instead of building throwaway ones,
  - start/end `TimeEdit`s,
  - the output panel with a Fast/Accurate selector,
  - Cut/Cancel, a progress bar and a status line,
  - an error dialog with the stderr tail in "Show details".
- Every string goes through `tr()`. `clipper_pl.ts` is seeded from the legacy Polish wording, with the label typo fixed. The app loads `pl` or `en` from the system locale, and the Polish `qtbase` translations are loaded for standard dialogs.
- Logging: a rotating log in the log dir that records ffmpeg argv, exit codes and probe failures. A `sys.excepthook` writes to the log and shows a dialog, because the windowed app has no console.
- Delete `video_cutter_gui.py` and `VideoCutter.spec`, and rewrite `README.md`.
- **Exit:**
  - The manual parity checklist (Appendix B) passes.
  - The UI tests pass: cancel shows no error dialog, an inverted range disables Cut, a drop loads the file, and Enter or focus-out commits a time.
  - `grep -r "tkinter" src/` finds nothing.

### Phase 3: Visual timeline (M–L) (§7.7 step 3)
- `ThumbnailService`:
  - one `ffmpeg -ss T -i src -frames:v 1 -vf scale=-2:H -f image2pipe -c:v png pipe:1` per tile,
  - at most 3 processes at once, cancelled when a new file loads,
  - an in-memory LRU cache plus a disk cache in the cache dir, keyed by (path, size, mtime, t, height).
- Keyframes: `ffprobe -select_streams v:0 -show_entries packet=pts_time,flags -of csv=p=0`, filtered to `K`. This reads packets without decoding, runs in the background and is cached the same way.
- Timeline features:
  - Ctrl+wheel zoom and horizontal scrolling,
  - click to seek,
  - keyframe ticks,
  - the out-of-range area shaded,
  - in Fast mode, a ghost marker at the **effective start** (the previous keyframe) and an optional "snap in-point to keyframe" toggle,
  - HiDPI-correct painting.
- **Exit:**
  - UI tests cover handle drag → `Session` updates and zoom keeping the playhead in view.
  - A 2-hour 1080p file stays responsive while thumbnails stream in.
  - The effective start shown matches the start of the actual copy-cut output to within one frame, checked by an integration test against a fixture with a GOP of 50.

### Phase 4: Desktop integration and Windows distribution (M) (§7.7 step 4)
- `single_instance.py`:
  - a per-user server name (`ClipperPro-<hash(user)>`) with `UserAccessOption`,
  - a second launch sends `{"open": path}` as JSON and exits,
  - stale sockets are removed on Linux,
  - the receiver loads the file when idle and shows a status message (without loading) while a cut is running,
  - when several files arrive (multi-select), the right-clicked one wins: Explorer launches it first, so the earliest process start time in a burst decides, not the order of arrival.
- `shell_integration_win.py`: per-user keys from §7.5 for each supported extension, plus the "Open with" registration, then `SHChangeNotify(SHCNE_ASSOCCHANGED)`. It offers register/unregister/status from Settings using the current exe path, so the portable build works too.
- `scripts/build_windows.py`:
  - Nuitka `--standalone --enable-plugin=pyside6 --include-qt-plugins=multimedia --windows-console-mode=disable` with a version and icon,
  - copies `vendor/ffmpeg` to `dist/ClipperPro/ffmpeg/`, plus the `.qm` files and `packaging/licenses/`,
  - zips the portable build with an empty `settings.ini`.
- `packaging/windows/clipper.iss`: a per-user install (`PrivilegesRequired=lowest`), a Start menu entry, an optional "Open in Clipper Pro" task, and registry entries removed on uninstall.
- `release.yml`: a `v*` tag builds, runs `ClipperPro.exe --self-test` on the **built** artifact, and uploads the ZIP and the installer. Code signing is wired in but skipped while no certificate secret exists.
- **Exit:**
  - The built exe passes `--self-test`.
  - No console window flashes during probe, thumbnails or cut (manual check, recorded in the release checklist).
  - Right-clicking 3 files opens exactly one window.
  - The installer installs and uninstalls without admin rights and leaves no `ClipperPro` keys under `HKCU\Software\Classes`.

### Phase 5: Settings, language and themes (S–M) (§7.7 step 5)
- `settings_dialog.py`:
  - Language: system / Polski / English, applied on restart, with a prompt offering to restart.
  - Theme: system / light / dark, live, using Fusion with `QStyleHints.colorScheme()` and `colorSchemeChanged`. Timeline colours come from palette roles plus a small `ThemeTokens` table.
  - Default cut mode and the Explorer integration toggle (Windows).
- `platform/paths.py` finalised. A `settings.ini` next to the exe means portable, and then the cache and logs sit next to the exe too. Otherwise the app uses `QSettings(IniFormat, UserScope)`: `%APPDATA%\ClipperPro` on Windows, `~/.config/ClipperPro` on Linux.
- **Exit:**
  - A test fails if `clipper_pl.ts` or `clipper_en.ts` has `type="unfinished"` entries.
  - The theme switch repaints the timeline (UI test).
  - Portable detection is covered by unit tests in tmp dirs.

### Phase 6: Linux (M) (§7.7 step 6) (target: 1.2.0)
Status: built by plans 025–028 (issue #7); released with 1.2.0.
- Linux paths in `locate.py` and `paths.py`, which should already work from Phase 1. Socket cleanup in `single_instance.py`.
- An AppImage built in CI on the oldest supported Ubuntu LTS runner, bundling BtbN `linux64-gpl-shared` FFmpeg and `clipper.desktop` with `MimeType=video/mp4;video/x-matroska;video/quicktime;video/x-msvideo;video/webm;`.
- `release.yml` adds the Linux job, which also runs `--self-test` on the AppImage.
- **Exit:** the AppImage passes `--self-test` in CI and plays and cuts an MKV on a clean Ubuntu VM (manual).

---

## 7. Testing strategy

The suite is implemented in `tests/` and specified in **`TEST_PLAN.md`**. That file holds the requirement catalogue, the phase gating, the interfaces the tests pin down and the oracles. This section is a summary.

| Layer | Scope | Tooling | Runs |
|---|---|---|---|
| **Unit** (no Qt, no ffmpeg) | timecode, session, jobs (golden argv per mode/container, unicode paths), progress parser (chunk splits, `N/A`, `_us` vs `_ms`, `end`), probe JSON (fixtures captured from real ffprobe, missing duration), locate (fake exes in tmp dirs, env override, PATH), paths/portable, shell integration (fake `Registry`) | pytest, table-driven | every push, both OSes |
| **Integration** (real ffmpeg, `@pytest.mark.ffmpeg`) | probe each container; copy and accurate cuts with output duration checked by ffprobe (accurate ±1 frame; copy starts at a keyframe); cancel mid-run → CANCELLED, no temp or final file, **source SHA-256 unchanged**; corrupt input → FAILED with stderr tail; output == source rejected; existing output replaced only on success; non-ASCII + spaces path (`zażółć gęślą jaźń 1.mp4`); keyframe list vs `-skip_frame nokey` | pytest; fixtures generated once per session with `lavfi` `testsrc2`+`sine` (10 s, GOP 50) as mp4/h264, mkv/hevc, webm/vp9, avi/mpeg4 | every push, both OSes |
| **UI** (`pytest-qt`, offscreen) | MainWindow with `FakePlayer` + fake runner: drop/open, field commit on Enter/focus-out, inverted range disables Cut, cancel shows no dialog, progress/status, error details dialog; timeline drag/zoom/seek; single-instance forwarding (two instances in one process); theme repaint | pytest-qt | every push |
| **Packaging smoke** | `--self-test` on the built Nuitka folder / AppImage | release workflow | on tags (and nightly) |
| **Manual release checklist** | Appendix B + HiDPI 150%, Win11 "Show more options" menu, network-share file, 4K HEVC playback, dark-mode follow, AV scan of artifacts | checklist in `docs/release-checklist.md` | per release |

**Gates:**
- `core/` line coverage ≥ 90%. The overall figure is reported but not gated.
- Zero pyright errors.
- Every Appendix A item has a test whose name or docstring references it.

---

## 8. Tooling, CI/CD and distribution

### 8.1 Commands

| Purpose | Command |
|---|---|
| Set up | `uv sync` · `uv run python scripts/fetch_ffmpeg.py` |
| Run | `uv run python -m clipper [file]` |
| Lint and format | `uv run ruff check .` · `uv run ruff format .` |
| Types | `uv run pyright` |
| Tests | `uv run pytest` (`-m "not ffmpeg"` for unit + UI only) |
| Translations | `uv run pyside6-lupdate …` → edit in Qt Linguist → `pyside6-lrelease` (at build time) |
| Build (Windows) | `uv run python scripts/build_windows.py` |

### 8.2 CI
`ci.yml` runs on push and PR across Windows and Ubuntu: lint → types → unit → integration (cached FFmpeg download) → UI. `release.yml` runs on `v*` tags.

### 8.3 Versioning
The version is a single string in `pyproject.toml`, read through `importlib.metadata`, shown in About and stamped into the exe metadata.

### 8.4 Licensing in the release
`packaging/licenses/` contains:
- the GPLv3 text plus FFmpeg's `LICENSE`, with the exact BtbN build tag and a link to its source,
- a written source offer for FFmpeg,
- LGPLv3 plus the Qt/PySide6 notices,
- the Nuitka runtime notice.

The About dialog lists all of them. The folder build keeps the Qt DLLs replaceable (§7.4). *Have someone qualified review this before the first public release.*

### 8.5 DLL isolation
Qt Multimedia ships its own LGPL FFmpeg DLLs next to the Qt libraries. Our GPL FFmpeg stays in `ffmpeg/` with its own DLLs and is only ever launched as a separate process, so the two never load into the same process. A Phase 4 self-test check confirms this.

---

## 9. Risks and mitigations

| Risk | Likelihood / impact | Mitigation |
|---|---|---|
| Qt Multimedia's seeking or frame stepping is imprecise for some codecs | Med / Med | The `Player` seam is in place. Measure in Phase 2 with the integration fixtures, and swap in a libmpv adapter (`python-mpv`) if the error is above 1 frame. |
| Nuitka + PySide6 Multimedia plugin packaging issues | Med / Med | `--self-test` on the built artifact in CI. ADR 0007 fallback: PyInstaller `--onedir`. |
| Console window flashes from QProcess in the frozen app | Low / Low | Verify in Phase 4. Fall back to `CREATE_NO_WINDOW` via the args modifier. |
| Copy-mode output fails for codec/container mismatches | Med / Low | Default output keeps the source extension. On failure in Fast mode, the error dialog suggests Accurate mode. A pre-flight warning comes from probed codecs. |
| AV false positives / SmartScreen | Med / Med | Nuitka, a folder build and code signing (once a certificate is available). |
| GPL compliance gaps | Low / High | Licence bundle in §8.4, release checklist item, pinned build tag. |
| Scope creep from §7.6 "next features" | Med / Med | They're explicitly out of scope (§1). The architecture keeps them additive. |

---

## 10. Open questions (non-blocking; defaults in brackets)

1. What licence covers Clipper Pro's own code? **Answered (2026-10-24): GPL-3.0-or-later** (`LICENSE`), with the name and logo reserved for this project (`packaging/licenses/ClipperPro-NOTICE.txt`). FFmpeg still runs as a separate program.
2. Is a code-signing certificate available (Azure Trusted Signing or OV)? [Phase 4 skips signing until it is]
3. Should the minimum Windows version be 10 1809+ (Qt 6.8's floor)? [yes]
4. What should Accurate mode's quality default be? [CRF 18 / `medium`; exposed in Settings later as presets]

---

## Appendix A: Defect → fix → regression test

| # | Defect (§4) | Fix | Test |
|---|---|---|---|
| A1 | Cancel shows "Błąd ffmpeg" | `CutRunner` sets `cancelled` before `kill()` → `CANCELLED`; UI shows only a status message | `test_cancel_reports_cancelled_not_failed`, `ui/test_cancel_no_error_dialog` |
| A2 | Partial output left on cancel/error | Temp file + delete on non-success; atomic `os.replace` on success | `test_cancel_leaves_no_files`, `test_failure_leaves_no_files` |
| A3 | Typing both times → wrong range | No cross-clamping; inverted range is `Problem.EMPTY_RANGE`, Cut disabled | `test_typed_start_beyond_old_end_is_kept`, `ui/test_inverted_range_disables_cut` |
| A4 | Parse error doesn't stop cut | Cut commits both fields first and aborts on any `TimecodeError` | `ui/test_invalid_time_blocks_cut` |
| A5 | Output can equal input | `Problem.OUTPUT_IS_SOURCE` (samefile/normcase) + temp-file writes | `test_output_equal_to_source_rejected` (incl. case-variant path on Windows), `test_source_unchanged_after_cut` |
| A6 | `00:00:60.000` rounding | Round to integer ms before splitting; ffmpeg gets `%.3f` seconds | `test_format_time_rounds_carry` (59.9996, 3599.9996) |
| A7 | cp1250 decoding → reader crash → hang | Bytes from QProcess decoded UTF-8 `errors="replace"`; no reader threads | `test_progress_parser_invalid_utf8`, `test_cut_non_ascii_path` |
| A8 | Console windows flash | QProcess no-console default (fallback `CREATE_NO_WINDOW`) | Release checklist + `process.py` unit test asserting flags when fallback is active |
| A9 | ffprobe blocks UI; errors lack stderr | Async probe; `ProbeError` carries stderr tail | `test_probe_error_includes_stderr`, `ui/test_ui_responsive_during_probe` |
| A10 | Windows-only `.exe` names; misleading PATH warning | `locate.py` platform names + reports the locations searched | `test_locate_order`, `test_locate_reports_searched_paths` |
| A11 | Keyframe-snapping undocumented; container-unsafe copy | Effective-start marker (Phase 3), source extension default, Accurate mode | `test_effective_start_matches_output` |
| A12 | One-file exe unpacks ~200 MB each launch | Folder build | Packaging smoke |
| A13 | Cosmetic (unused imports, label typo) | Gone with rewrite; ruff `F401`/`F841` enforced | ruff in CI |

## Appendix B: Parity checklist (end of Phase 2)

1. Open via dialog and via drop, using a path with spaces and Polish characters.
2. The duration shows and the range is [0, duration].
3. The default output is `clip_<name>` in the source folder.
4. The handles and both time formats with a comma decimal work.
5. Typing start=20 and end=30 on a 0–10 file gives the correct (clamped) range.
6. Save-as works.
7. The overwrite prompt appears.
8. The Fast cut completes with progress and a success message naming the path.
9. Cancel mid-cut leaves no file and shows no error.
10. A corrupt input shows the stderr tail.
11. Missing ffmpeg gives a non-blocking banner.
12. The UI is in Polish on a Polish system.

## Appendix C: Glossary seed (`GLOSSARY.md`)

- **Source:** the video file being trimmed.
- **Session:** the in-memory state for one Source: media info, Range, Output, Cut mode.
- **Range:** in-point (start) and out-point (end) in seconds, where 0 ≤ start < end ≤ duration.
- **Effective start:** where a Fast cut actually begins: the keyframe at or before the in-point.
- **Cut mode:** *Fast* (stream copy, lossless, keyframe-aligned) or *Accurate* (re-encode, frame-exact).
- **Cut job:** one planned FFmpeg invocation producing one Output.
- **Output:** the destination clip file. It's written via a temp file and committed only on success.
- **Portable mode:** settings, cache and logs live next to the executable because `settings.ini` exists there.

## How this plan was produced
- `BLUEPRINT.md` was read in full, and every §3 behaviour and §4 defect was checked against `video_cutter_gui.py`.
- The environment was inspected: Python 3.11.3 is present and `uv` is absent; the bundled FFmpeg is a GPL static build, 8.1.2.
- Skills applied:
  - **codebase-design:** deep modules with small interfaces, seams only where two adapters exist (`Player`, `CutRunner`, `Registry`), and testing through the interface.
  - **domain-modeling:** glossary terms and ADRs limited to decisions that are hard to reverse.
  - **improve** (plan template): every phase ends in checkable exit criteria, with explicit out-of-scope items and risks.
