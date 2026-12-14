# Clipper Pro: acceptance test suite

> **Companion to:** `REBUILD_PLAN.md` (architecture and phases) and `BLUEPRINT.md` (requirements).
> **Status:** the suite exists ahead of the code. Each phase of the rebuild is done when its tests pass.

## 1. Purpose

These tests are the executable definition of "Clipper Pro meets its requirements":

- **Requirements:** every requirement in `BLUEPRINT.md` §3 and §5 and every planned feature in §7.
- **Defects:** every defect in `REBUILD_PLAN.md` Appendix A.
- **Architecture:** every architecture rule in `REBUILD_PLAN.md` §3.2.

Each requirement has an ID (§6), and each test declares the IDs it verifies with `@pytest.mark.req(...)`. `tests/test_traceability.py` fails if an automated requirement has no test, or if a test cites an unknown ID.

The tests were written before the application, so they also fix the **interfaces** the application must expose (§5). These come from `REBUILD_PLAN.md` §3.3, made precise enough to test.

## 2. Running the suite

| Purpose | Command |
|---|---|
| Install | `uv sync` |
| Fetch FFmpeg for the integration tests | `uv run python scripts/fetch_ffmpeg.py` (or set `CLIPPER_FFMPEG_DIR`) |
| Everything up to the configured phase | `uv run pytest` |
| Only fast tests (no FFmpeg) | `uv run pytest -m "not ffmpeg"` |
| Preview a later phase (expect failures) | `uv run pytest --phase 3` / `--phase all` |
| Coverage gate for `core/` | `uv run pytest --cov=clipper.core --cov-fail-under=90` (from Phase 1) |
| Packaging smoke on a build | `CLIPPER_BUILT_APP=dist/ClipperPro/ClipperPro.exe uv run pytest -m packaging` |

**Environment variables**

| Variable | Effect |
|---|---|
| `CLIPPER_PHASE` | Phase to enforce. `--phase` overrides it, and it overrides `clipper_phase` in `pyproject.toml`. |
| `CLIPPER_FFMPEG_DIR` | Folder (or folder with `bin/`) holding `ffmpeg` and `ffprobe`. The tests and the app both honour it. |
| `CLIPPER_REQUIRE_FFMPEG=1` | A missing FFmpeg fails the run instead of skipping the integration tests. CI sets it. |
| `CLIPPER_BUILT_APP` | Path to a built executable for `tests/integration/test_packaging.py`. |
| `QT_QPA_PLATFORM` | Defaults to `offscreen` in `tests/conftest.py`, so no display is needed. |

**Without a configured `CLIPPER_FFMPEG_DIR`,** the tests look for FFmpeg in this order: `vendor/ffmpeg/bin`, then the repo root (where the legacy `ffmpeg.exe` sits today), then `PATH`.

## 3. Phase gating

The rebuild ships in phases 0–6 (`REBUILD_PLAN.md` §6). Every test belongs to one phase:

- **Module-level phase:** set by `tests.support.phase.require("clipper.x.y", phase=N)`, which imports the code under test.
- **Individual tests:** `@pytest.mark.phase(N)`, which overrides the module's phase.

The rules:

- **Earlier or current phase:** if the phase is ≤ the configured phase, the test **must pass**. A missing module is a collection **error**, not a skip.
- **Later phase:** the test is **skipped**, and the reason names its phase.
- **Advancing:** a phase is finished when `uv run pytest` passes with `clipper_phase` set to that phase in `pyproject.toml`. The PR that completes a phase also raises the number.

The suite is committed at **phase 0**. At phase 0 only the traceability and architecture tests run, and the rest are skipped.

## 4. Layers and layout

```
tests/
  conftest.py              phase gating, offscreen Qt
  test_traceability.py     requirement ↔ test cross-check (phase 0)
  support/
    phase.py               require(), phase parsing
    media.py               FFmpeg discovery, fixture recipes, oracles (independent of the app)
    fakes.py               FakePlayer, FakeRunner, FakeProber, FakeKeyframer, FakeThumbnails,
                           FakeDialogs, MemoryRegistry
    builders.py            media_info(): a MediaInfo for unit and UI tests
  data/probe/              real ffprobe 8.1 output for the synthetic fixtures
  unit/                    pure logic; no FFmpeg, no window          → milliseconds
  integration/             real FFmpeg/ffprobe, QProcess, QLocalSocket, winreg
  ui/                      MainWindow, timeline, i18n, theme, settings dialog (pytest-qt, fakes)
```

| Layer | Needs | What it proves |
|---|---|---|
| **Unit** | Python only (Qt only for the settings store) | Time parsing, session invariants, exact FFmpeg command lines, progress and stderr parsing, probe parsing, binary location, paths, registry layout |
| **Integration** | FFmpeg + Qt event loop | The clips really have the right frames and lengths. Cancel and failure leave nothing behind. UTF-8 paths work. Probing is asynchronous. Single-instance forwarding works. The real registry adapter works. `--self-test` passes. |
| **UI** | Qt (offscreen) + fakes | The user workflow end to end: open, drop, type times, cut, cancel, errors, shortcuts, timeline, translations, themes |
| **Packaging** | A built app | The folder build runs `--self-test`. FFmpeg and the licence files are bundled. |

### 4.1 Fixture videos

`tests/support/media.py` generates them with FFmpeg's `lavfi` sources: `testsrc2` changes every frame, and a 440 Hz sine supplies the audio.

- **Common to all:** 25 fps, a keyframe every 50 frames (2 s), 10 s long, 320×240.
- **Containers:** MP4/H.264+AAC, MKV/HEVC+AAC, WebM/VP9+Opus and AVI/MPEG-4+MP3.
- **Long fixture:** 60 s at 720p, so a cancel test always catches a cut while it is still running.
- **Cache:** videos are kept in `.pytest_cache/d/clipper-media`, keyed by a hash of the recipe.
- **Missing encoder:** if the FFmpeg build lacks one, that container's tests are skipped.

### 4.2 Oracles

**The integration tests never trust the app to grade itself.**

- **Which frame a clip starts on:** `matching_source_time()` decodes the clip's first frame and finds the source frame it matches.
  - The match is by mean squared error on 64×48 grayscale.
  - Against FFmpeg 8.1, the correct frame scored 0–0.2 and its neighbours about 100.
- **Keyframes:** `keyframes_by_decoding()` decodes every frame and reads the decoder's `key_frame` flag. The app scans packet flags instead, so the two methods check each other. (`-skip_frame nokey` is not usable here: the VP9 decoder ignores it.)

Measured behaviour that the tests lock in:

- **Fast (`-c copy`) cut** from 3.0 s starts on the source frame at **2.0 s**, the previous keyframe. This holds in all four containers; in AVI it's 2.04 s, because that's where its keyframe is.
- **Accurate cut** from 3.0 s starts on the frame at **3.0 s**.
- **FFmpeg's stderr is UTF-8** on Windows, with code page 1250 active. The legacy app's cp1250 decoding garbled it.

## 5. Interfaces the tests rely on

These are the parts of the application the tests rely on. Names and behaviour must match. Internals are free.

### 5.1 `clipper.core.timecode` (pure)
- `TimecodeError(ValueError)`.
- **`parse_time(text) -> float`.** The input is stripped and both `,` and `.` work as the decimal separator.
  - Accepted forms are `S`, `M:SS` and `H:MM:SS`. Each part is an integer, and only the last part may have a fraction.
  - Once a part has a part to its left, it must be < 60. The leftmost part is unbounded, so `90` and `125:00` are valid.
  - It rejects empty input, signs, exponents, `inf`/`nan` and non-ASCII digits.
- **`format_time(s) -> "H…H:MM:SS.mmm"`.** The value is rounded to whole milliseconds first, so 59.9996 becomes `00:01:00.000`. Negative values become 0, and hours don't wrap.
- **`ffmpeg_seconds(s) -> "%.3f"`.** Negative values become 0.

### 5.2 `clipper.core.session` (pure)
- **Constants and types:**
  - `VIDEO_EXTENSIONS` = .mp4 .mov .mkv .avi .webm .m4v.
  - `MIN_CLIP_SECONDS = 0.001`.
  - `CutMode.{FAST_COPY, ACCURATE}`.
  - `Problem.{NO_SOURCE, EMPTY_RANGE, NO_OUTPUT, OUTPUT_IS_FOLDER, OUTPUT_HAS_NO_EXTENSION, OUTPUT_IS_SOURCE}`.
- **`StreamInfo(kind, codec, width=None, height=None, fps=None, duration=None)`.**
- **`MediaInfo(duration, container, streams=(), keyframes=None)`.** Its `.video` property returns the first video stream, or `None`.
- **`default_output_path(src) = src.with_name("clip_" + src.name)`.**
- **`temp_path_for(p)`** (moved here from `jobs`, still re-exported there).
- **`is_same_file(a, b)`.** Compares paths after `resolve()` + `normcase`, and uses `samefile` when both exist, so hard links count as the same file.
- **`Session()`:**
  - **Read-only properties:** `source`, `media`, `duration`, `start`, `end`, `output`, `mode`. A new session has mode `FAST_COPY`.
  - **`load(src, media)`:** sets the range to [0, duration] and the output to the default. The mode is kept. A duration ≤ 0 raises `ValueError`.
  - **`set_start`, `set_end`, `set_range`:** clamp to [0, duration] only, **never to the other bound**. `set_range` sends one notification.
  - **`set_output(Path | None)`, `set_mode`.**
  - **`problems()`:** returns `[NO_SOURCE]` alone when nothing is loaded. Otherwise it returns `EMPTY_RANGE` (end − start < 1 ms) if it applies, then at most one of `NO_OUTPUT`, `OUTPUT_IS_FOLDER`, `OUTPUT_HAS_NO_EXTENSION` (any non-empty extension is allowed) and `OUTPUT_IS_SOURCE`, checked in that order. `OUTPUT_IS_SOURCE` also covers an output whose temp file (`temp_path_for(output)`) would be the source.
  - **`subscribe(cb) -> unsubscribe`:** `cb()` runs once per call that changes the state and never for a no-op. Unsubscribing is idempotent.
  - **`effective_start`** (Phase 3): in Fast mode, the largest keyframe ≤ start (with 1e-6 tolerance). Otherwise, or while keyframes are unknown, it's `start`.
  - **`set_keyframes(source, keyframes)`** (Phase 3): attaches keyframes found in the background to `media`, with one notification. The range is untouched. It's ignored when `source` isn't the loaded file.
  - **`clear()`** (Phase 6): back to no Source with a zero range and no output; the mode is kept. One notification, none on an empty Session.
- **`opening.SourceOpener(session, prober, keyframer=None, *, report)`** (pure): `open(path)` probes and loads into the Session. It calls `report(event)` with `Reading(path)`, then with `Loaded(path)` (after `Session.load`) or `Failed(path, error)`. `reading` is true while the latest open waits for its probe. Only the latest open's probe answer counts, and Keyframes go to `Session.set_keyframes`, which drops them for a Source that is no longer loaded. A failed keyframe scan is only logged.
  - **`SourceOpener.close()`** (Phase 6): forgets the latest open (a probe answer still on its way is dropped, `reading` becomes false) and calls `keyframer.cancel()`.
- **`updates`** (Phase 6, pure): `parse_version`, `Version`, `Release.page_url`, `parse_latest_release`, `is_due`, `newer_release`.

### 5.3 `clipper.core.cache` and `clipper.core.ffmpeg.*`
- **`cache`** (Phase 3):
  - **`digest(*parts) -> str`:** 32 hex characters, stable, safe as a file name.
  - **`file_identity(path) -> FileIdentity | None`:** `FileIdentity(path, size, mtime_ns)` is a NamedTuple. `path` is resolved and case-normalised, so two paths to one file give one identity.
  - **`derived_key(kind, identity, *parts) -> str`:** the cache key for data derived from one version of a file (keyframes, thumbnails). Callers build keys only through it.
  - **`DiskCache(directory)`:** `read(key, suffix) -> bytes | None`, `write(key, suffix, data)` (atomic) and `prune(max_bytes) -> deleted`, which removes the oldest entries first. Every I/O error is silent.
- **`jobs`** (pure):
  - **`CutOptions(x264_crf=18, x264_preset="medium")`.**
  - **`CutJob(argv: tuple[str, ...], source, final_output, temp_output, clip_duration, mode)`.**
  - **`temp_path_for(p) = p.with_name(f"{p.stem}.clipper-part{p.suffix}")`.**
  - **`plan_cut(session, ffmpeg, options=None) -> CutJob | list[Problem]`.** It never touches the disk. In Fast mode `clip_duration` is `end − effective_start` (the copy includes the preroll from the keyframe), so progress reaches 100% at the real end; `-t` is still `end − start`. `argv` follows `REBUILD_PLAN.md` §5.2: `-ss` comes before `-i`, then `-t`; the codec arguments come after `-i`; the last argument is `temp_output`.
- **`progress`** (pure):
  - **`ProgressParser(clip_duration > 0).feed(bytes) -> list[float]`:**
    - It emits one value per block, when it reads `progress=`.
    - The time comes from `out_time_us`, then `out_time_ms` (also µs), then `out_time`.
    - `N/A` is ignored, `progress=end` gives 1.0, and values are clamped to [0, 1].
    - It tolerates CRLF, chunks split anywhere and invalid UTF-8.
  - **`StderrTail(max_lines=20)`:** has `.feed(bytes)` and `.text()`. The text includes a final line with no newline.
- **`probe`:**
  - **`ProbeError(msg, stderr="")`.**
  - **`probe_argv`:** `-v error -print_format json -show_format -show_streams`.
  - **`parse_probe_json`:** uses the format duration, falls back to the longest stream, and raises if neither works.
  - **`probe_sync(ffprobe, src, timeout_s=30)`.**
  - **`probe_result(outcome, parse) -> T | ProbeError`:** turns a finished ffprobe `Outcome` into `parse(stdout)`, or a `ProbeError`: "ffprobe timed out" on `TIMED_OUT`, "ffprobe failed" for any other run that didn't succeed, or the parser's own message. Every error carries `outcome.stderr`.
  - **`Prober(ffprobe | None, *, timeout_s=30)`** (Phase 2): the `prober(path, on_success, on_failure)` callable that `MainWindow` takes. It answers asynchronously, and with no ffprobe it fails with a `ProbeError`. It answers exactly once. A probe that runs longer than `timeout_s` is killed and reported as `ProbeError("ffprobe timed out")`.
  - **Phase 3:** `keyframes_argv` (a packet scan), `parse_keyframes_csv -> tuple` (sorted, unique) and `probe_keyframes_sync`.
  - **`KeyframeProber(ffprobe | None, cache_dir=None, *, timeout_s=120)`** (Phase 3): the `keyframer(path, on_success, on_failure)` callable that `MainWindow` takes. It answers asynchronously. A new request cancels the previous one, whose callbacks never run. Results are cached in `cache_dir` by path, size and mtime; `scans_started` counts real scans. `cancel()` kills a running scan; its callbacks never run.
- **`locate`:**
  - **`ENV_VAR = "CLIPPER_FFMPEG_DIR"`, `FfmpegTools(ffmpeg, ffprobe)`, `Located(tools | None, searched: tuple[str, ...])`.**
  - **`executable_name(tool, platform)`.**
  - **`candidate_dirs(app_dir, env)`:** returns env, env/bin, app/ffmpeg, app/ffmpeg/bin, app/vendor/ffmpeg/bin.
  - **`locate(dirs, path_env, platform)`:**
    - Both binaries must come from the same folder.
    - It falls back to `PATH`, listing `"PATH"` in `searched`.
    - **It never searches the current directory.**
  - **`parse_ffmpeg_version`:** returns `(major, minor)`, or `None` for git builds.
  - **`is_supported_version`:** requires major ≥ 6, and `None` passes.
- **`process`:**
  - **`FfmpegProcess(argv, parent=None, *, timeout_s=None, keep_stdout=True)`** has the signals `stdout(bytes)` and `finished(Outcome)`, and the methods `start()` and `cancel()`. With `keep_stdout=False`, `Outcome.stdout` is empty and the output arrives only through `stdout`.
  - **`Outcome(ending, exit_code, stdout, stderr)`:** `Ending` is `EXITED`, `FAILED_TO_START`, `CANCELLED` or `TIMED_OUT`. `exit_code` is set only for `EXITED`. `stderr` is the last 20 lines, decoded as UTF-8.
  - **`finished` fires exactly once, always from the event loop**, never inside `start()` or `cancel()`. `cancel()` works before, during and after a run. `start()` twice raises `RuntimeError`.
  - **After its outcome the object deletes itself**; its parent can go away at any moment.
  - **`run_sync(argv, timeout_s=30) -> Completed`** blocks, and is for the CLI and start-up checks only.
- **`runner`:**
  - **`CutStatus.{SUCCEEDED, FAILED, CANCELLED}`.**
  - **`CutResult(status, output, exit_code, stderr_tail)`.**
  - **`CutRunner(QObject)`:**
    - It has `progress(float)` and `finished(CutResult)` signals and the methods `start(job)`, `cancel()` and `is_running()`.
    - It creates the output folder.
    - On success it replaces the target with `os.replace`. Otherwise it deletes the temp file. It never deletes a temp path that is the job's source.
    - `finished` fires **exactly once**. A failed start gives `FAILED` with `exit_code=None`.
    - `finished` is never emitted from inside `start()`; even a failed start or an immediate cancel is reported from the event loop.
    - Calling `start` while busy raises `RuntimeError`, and calling `cancel` while idle does nothing.
- **`thumbnails`** (Phase 3):
  - **`thumbnail_argv(ffmpeg, src, t, height)`.**
  - **`cache_key(identity, t, height)`:** `derived_key("thumbnail", …)` with `t` compared to the millisecond.
  - **`ThumbnailService(ffmpeg, cache_dir, max_processes=3)`:**
    - It has a `thumbnail_ready(t, QImage)` signal and the methods `request(src, t, height)`, `cancel_pending()` (drops the queue, lets running ones finish) and `cancel_all()` (also stops the running ones; nothing more is delivered).
    - Every answer, cache hits included, arrives from the event loop. `cache_dir=None` keeps the cache in memory only.
    - A request that fails (for example a time past the last frame) is remembered and not retried.
    - The properties `processes_started`, `max_concurrent_seen` and `idle` exist for diagnostics.
- **`waveform`** (Phase 6):
  - **`waveform_argv(ffmpeg, src)`:** no `-map`; mono s16le at 4000 Hz on stdout.
  - **`cache_key(identity)`.**
  - **`Waveform(peaks, loudest, complete)`:** 100 peaks per second from t = 0.
  - **`PeakBuilder`:** `feed` and `finish`.
  - **`WaveformService(ffmpeg, cache_dir)`:**
    - It has a `waveform_changed(source, Waveform)` signal and the methods `request(src)` (one file at a time; a new request cancels the previous one) and `cancel_all()`.
    - Partial waveforms arrive while it decodes, then one `complete` one. Failures are remembered and not retried.
    - The properties `processes_started` and `idle` exist for diagnostics.

### 5.4 `clipper.platform.*`
- **`paths`:**
  - **`resolve_app_dir(frozen, executable, package_dir)`.**
  - **Portable mode (Phase 5):** `PORTABLE_MARKER = "settings.ini"`, `is_portable`, `data_dirs(app_dir, platform, env, home) -> DataDirs(settings_file, cache_dir, log_dir)`.
- **`settings.AppSettings(path)`** (Phase 5):
  - `language` is `system`, `pl` or `en`; `theme` is `system`, `light` or `dark`; `default_mode` is a `CutMode`.
  - Bad stored values fall back to the defaults, and assigning a bad value raises `ValueError`.
  - Call `sync()` to write the file.
  - `update_check` (default on), `last_update_check` (seconds, or `None`) and `skipped_version` (`""` for none) belong to the update check (ADR 0010).
- **`release_feed.ReleaseFeed(parent=None, *, url, timeout_ms=5000)`** (Phase 6): `fetch(on_done)` calls `on_done(Release | None)` exactly once, from the event loop; concurrent fetches share one request; it sends only `User-Agent: ClipperPro` and `Accept: application/vnd.github+json`. `use_system_tls()`, called before the first request, makes Windows use schannel.
- **`shell_integration_win`** (Phase 4; importable on every OS):
  - **Keys:** `SUPPORTED_EXTENSIONS`, `context_menu_key(ext)`, `APP_KEY`.
  - **Functions:** `register(registry, exe, label)`, `unregister(registry)`, `status(...) -> IntegrationStatus.{NOT_REGISTERED, REGISTERED, STALE}`.
  - **Registry protocol:** `get_value(key, name)`, `set_value(key, name, value)`, `delete_tree(key)`. Keys are relative to HKCU, and the name `""` is the default value.
  - **Real adapter:** `WinRegistry(prefix="")`.
  - **`register` rewrites everything** for the given exe (so it repairs a moved exe), and `unregister` removes only Clipper Pro's keys. `notify_shell()` tells Explorer that associations changed.
  - `IntegrationStatus` lives in `platform/integration.py` (importable from `shell_integration_win` too).
- **`desktop_entry_linux`** (Phase 6; importable on every OS): `MIME_TYPES`, `data_home(env, home)`, `entry_file(data_home)`, `icon_file(data_home)`, `exec_value(program)`, `entry_text(program)` (the AppImage's own `.desktop` file is `entry_text("ClipperPro")`), `install(data_home, program, icon)`, `uninstall(data_home)`, `status(data_home, program) -> IntegrationStatus` and `refresh_menus(data_home)`.
- **`single_instance`** (Phase 4):
  - **`server_name(user)`:** returns `ClipperPro-<hash>`.
  - **`SingleInstance(name)`:** has a `files_received(list)` signal and the methods `try_become_primary()`, `send_to_primary(paths, timeout_ms=2000) -> bool` and `close()`.
  - **Arbitration:** a lock file in the temp folder decides the primary, because Windows lets two servers listen on one pipe name. A lock left by a dead process is taken over.
  - **Protocol:** one JSON line `{"open": [paths], "launched": t}`, answered with one byte. `t` is the sender's process start time (`process_start_time()`, from the OS), and the primary emits `launch_received(paths, t)` next to `files_received(paths)`.
  - **`LaunchChooser(burst_seconds=1.0).accept(t) -> bool`:** whether a launch replaces the file on screen. Explorer starts one launch per selected file, the right-clicked one first, and they reach the window in any order. Within a burst the earliest launch wins; a launch more than `burst_seconds` after the shown one starts a new burst. The window uses it for its own file and for every forwarded launch. `send_to_primary` retries the connection until the deadline and returns `True` only after the answer.
  - **`forward_or_become_primary(paths, timeout_ms)`** is what a launch uses: like `send_to_primary`, but while it waits it keeps trying the lock. A primary that is closing (still locked, no longer listening) is taken over: it returns `False` with `is_primary` set. The app waits up to 20 s, because the primary only answers once its start-up has finished.
- **`reveal`** (Phase 5–6): `reveal_command(path, platform)` is Explorer's `/select,` on Windows and `None` elsewhere. On Linux `reveal_in_file_manager(path, on_failure, call=None)` sends `org.freedesktop.FileManager1.ShowItems([file URI], "")` on the session bus; `on_failure` runs once when there's no bus or the call fails, and the window then opens the folder.
- **`trash`** (Phase 6): `move_to_trash(path) -> bool` moves a file to the Recycle Bin (Linux: the freedesktop trash) through `QFile.moveToTrash`, never deleting it; `False` leaves the file where it was.

### 5.5 `clipper.ui.*`
- **`main_window.MainWindow(*, session, player, runner, prober, dialogs, tools)`.** It takes no other dependencies, and every modal or slow collaborator is injected:
  - **`prober(path, on_success, on_failure)`:** asynchronous.
  - **`dialogs`:** has `error(title, text, details="")`, `info(title, text)`, `confirm_overwrite(path) -> bool`, `confirm_quit_during_cut() -> bool`, `choose_source() -> Path | None` and `choose_output(suggested) -> Path | None`.
  - **`player`:** implements the `Player` protocol (`widget`, `load`, `play`, `pause`, `seek`, `step_frame` plus their signals).
  - **`Player.unload()`** (Phase 6): stops playback and releases the file, so it can be moved or deleted.
  - **`tools`:** `FfmpegTools | None`.
  - **`keyframer`** (Phase 3, optional): `keyframer(path, on_success, on_failure)`, asynchronous. It's called after a successful probe whose `MediaInfo` has no keyframes; `MainWindow` hands it, with `prober`, to a `SourceOpener`, which attaches the answer to the Session. A failure is only logged.
  - **`thumbnails`** (Phase 3, optional): a `ThumbnailService`-like object, handed to the timeline.
  - **`waveform`** (Phase 6, optional): a `WaveformService`-like object, handed to the timeline.
- **Methods:** `open_file(path)`, and `open_external(paths)` from Phase 4.
- **Child `objectName`s:** `openButton`, `startEdit`, `endEdit`, `outputEdit`, `saveAsButton`, `modeCombo` (with `CutMode` item data), `cutButton`, `cancelButton`, `progressBar`, `statusLabel`, `timeline`, `ffmpegMissingBanner`.
  - Phase 3: `effectiveStartLabel` (names the keyframe a Fast cut will start at, when that's before the start; otherwise empty) and `snapCheck` (enabled in Fast mode once keyframes are known, and not during a cut).
- **Field state:** time fields carry an `invalid` bool property. A relative output path is resolved against the source folder.
- **Shortcuts:** Space, ←/→, I/O, Home/End and Esc (as in `REBUILD_PLAN.md` §5.3). They act on the window, but not while a text field has focus.
  - Each one is a menu action (File, Playback, Clip, Help), so the menus, the button hints and the F1 window (`shortcutsDialog`, not modal) all name the same keys. The README table lists the same set.
- **Closing:** closing the window during a cut asks first; on Yes the cut is cancelled and the window closes after `finished`.
- **`timeline` widget:** has `range()`, `playhead()`, `x_for_time(t)` and `time_for_x(x)`. It reads the in/out handles and the playhead from the session.
  - Dragging a handle can't cross the other one.
  - Clicking the track seeks the player.
  - Phase 3 adds `zoom()`, `set_zoom(z)`, `visible_range()` (Ctrl+wheel zooms around the playhead and the plain wheel scrolls), `keyframes()` and `effective_start()`, which is `None` in Accurate mode and while keyframes are unknown.
  - When zoomed, the view pages to keep the playhead visible during playback and seeks. Opening another file resets the zoom and calls the thumbnail source's `cancel_all()`.
  - `set_snap_to_keyframes(on)` / `snap_to_keyframes()`: while on, a dragged start handle snaps to a keyframe within 8 px, but only when `effective_start()` isn't `None`.
  - Phase 6: with a `waveform` source (optional, `WaveformSource`), the widget is 28 px taller; it requests the waveform once per source whose `MediaInfo.audio` exists, calls `cancel_all()` when the source changes, and draws the peaks in a strip under the thumbnails.
  - Thumbnails: it requests tiles only for the visible part, at times `i · duration / 2^k` (so they're shared between zoom levels), and calls `cancel_pending()` when the visible set changes.
- **`i18n`:** has `load_translator(language, directory=None) -> QTranslator | None` and `language_for_locale(name)`. Polish locales map to `pl` and every other locale to `en`. The catalogues are `src/clipper/i18n/clipper_{pl,en}.ts`.
- **`theme`** (Phase 5): has `ThemeMode.{SYSTEM, LIGHT, DARK}`, `apply_theme(app, mode)`, which always draws with Fusion (Fusion itself, or a `QProxyStyle` whose `baseStyle()` is Fusion), and `timeline_colors(palette)`, whose keys are `track`, `selection`, `handle`, `playhead`, `keyframe` and `waveform`.
- **`settings_dialog.SettingsDialog(settings, *, menu)`** (Phase 5): has `languageCombo`, `themeCombo`, `modeCombo`, `waveformCheck` and `menuIntegrationCheck`, which is hidden when `menu` is `None` (`ExplorerMenu(registry, exe)` on Windows, `ApplicationsMenu(data_home, program, icon)` on Linux; the app passes one only in the built app). After `accept()`, `restart_required` is set.
- **`update_notice.UpdateNotice`** (Phase 6; `updateNotice`, buttons `updateDownloadButton`, `updateSkipButton`, `updateLaterButton`; hidden until `show_release(version)`) and **`updates.UpdateChecker(settings, feed, notice, *, running, dialogs, open_url, clock)`** with `check_if_due()` and `check_now()`. MainWindow has the `update_check_requested` signal and the `checkUpdatesAction` in Help. SettingsDialog has `updateCheck`.
- **`clipper.main`:** `python -m clipper --self-test` runs headless. It locates FFmpeg, makes a short clip in a temp folder, probes it and cuts it in both modes. It exits 0 on success and cleans up after itself.
  - **Phase 4:** the self-test also loads Qt Multimedia's backend and fails if any library from the bundled FFmpeg folder is loaded into the process ("library isolation: OK"). `selftest.loaded_libraries()` lists them.
  - **Phase 6 (update check):** the self-test reports `TLS: OK (<backend>)` and fails without a TLS backend, because the update check needs HTTPS. It picks the backend the app uses, so on Windows it reports `schannel`.
  - **Phase 4:** `parse_args` takes any number of `files` (the last one is opened), and `--register-explorer` / `--unregister-explorer` change the Explorer entries headlessly and exit. Registering from a source tree (not the built exe) exits 2 without touching the registry. A second launch forwards its files to the primary instance and exits 0.
  - **Phase 6:** `launcher_path()` is the `APPIMAGE` file when the executable runs inside that AppImage's `APPDIR`, else the executable. Restarts and the applications-menu entry use it; `app_dir()` keeps using the executable.

## 6. Requirement catalogue

The **Verified by** column is either `auto` (a test must cite the ID) or `manual` (checked by the release checklist).

| ID | Requirement | Source | Phase | Verified by |
|---|---|---|---|---|
| F1 | Open a video with a file dialog filtered to mp4/mov/mkv/avi/webm/m4v | BP §3.1 | 2 | auto |
| F2 | Drag and drop: first file only; paths with spaces and non-ASCII characters work | BP §3.1 | 2 | auto |
| F3 | The opened path is resolved and checked for existence | BP §3.1 | 2 | auto |
| F4 | Duration and stream info are probed with ffprobe | BP §3.2 | 1 | auto |
| F5 | On load the range is [0, duration] and the output defaults to `clip_<name>` in the source folder | BP §3.3 | 1 | auto |
| F6 | Range editing: handles and fields are linked to one state; typed times commit on Enter or focus-out and clamp to the video | BP §3.4, §5 | 1 | auto |
| F7 | Time formats `SS(.ms)`, `MM:SS(.ms)`, `HH:MM:SS(.ms)` with a comma or a dot; display `HH:MM:SS.mmm` | BP §3.4 | 1 | auto |
| F8 | Output via Save as or typed; folder created; overwriting asks first; mode choice | BP §3.5–3.6 | 1 | auto |
| F9 | Fast cut is a lossless stream copy (`-c copy`, input seeking, plain seconds) | BP §3.6, §5 | 1 | auto |
| F10 | Real progress from `-progress pipe:1` | BP §3.7 | 1 | auto |
| F11 | Cancel stops the cut | BP §3.8 | 1 | auto |
| F12 | Failure shows the last 20 lines of stderr | BP §3.8 | 1 | auto |
| F13 | Missing FFmpeg gives a non-blocking warning that names the places searched | BP §3.9, §4 | 1 | auto |
| F14 | FFmpeg is located via `CLIPPER_FFMPEG_DIR`, then the bundled folder, then `PATH`; version ≥ 6 | BP §3, §7.4 | 1 | auto |
| F15 | Accurate (re-encode) mode is frame-exact | BP §5, §7.6 | 1 | auto |
| F16 | Output keeps the source extension by default | BP §5 | 1 | auto |
| F17 | Mini player: play/pause, seek, frame step, keyboard shortcuts | BP §7.1 | 2 | auto |
| F18 | Timeline: handles, playhead, zoom/scroll, keyframe ticks, effective start, thumbnails | BP §7.1, §7.3 | 2–3 | auto |
| F19 | Single instance: a second launch forwards its files to the open window | BP §7.3, §7.5 | 4 | auto |
| F20 | Explorer "Open in Clipper Pro" and "Open with" registration, per user, reversible | BP §7.5 | 4 | auto |
| F21 | Polish and English UI from translation catalogues; language follows the system or a setting | BP §7.1, §7.3 | 2–5 | auto |
| F22 | Light, dark and system themes, including the timeline colours | BP §7.3 | 5 | auto |
| F23 | Settings persisted in an INI file; portable mode when `settings.ini` sits next to the exe | BP §7.3 | 5 | auto |
| F24 | Folder build with bundled FFmpeg and licences; `--self-test` passes on the built app | BP §7.4 | 1–4 | auto |
| F25 | Linux: XDG paths and a `.desktop` file with video MIME types | BP §7.4 | 6 | auto |
| F26 | Linux: "Show in folder" selects the clip through the freedesktop FileManager1 D-Bus interface, else opens the folder | BP §7.4 | 6 | auto |
| F27 | Linux: an applications-menu entry ("Open with" for video types) from Settings, per user, reversible, naming the .AppImage file | BP §7.4, §7.5 | 6 | auto |
| F28 | Linux: an AppImage built on the glibc 2.35 baseline with bundled FFmpeg and licences; `--self-test` passes on it, also on Debian 12 and Arch, and it opens a window | BP §7.4 | 6 | auto |
| F29 | Update check: once a day (on by default, off in Settings) the app asks GitHub for the latest release and shows a non-modal notice when it is newer; Help → Check for updates always asks; nothing is downloaded; `--self-test` checks that HTTPS works | issue #47, ADR 0010 | 6 | auto |
| F30 | File → Close video (Ctrl+W) releases the video (player, probe, keyframe scan, thumbnails) and returns to the "no file" state | issue #17 | 6 | auto |
| F31 | Optional: after a successful cut, the source goes to the Recycle Bin (Linux: the trash), never deleted; off by default (Settings), decided when the cut starts, retried, reported when it fails | issue #17, ADR 0011 | 6 | auto |
| F32 | Timeline audio waveform: one FFmpeg decode per file of the audio stream the cut keeps, shown as a strip under the thumbnails that fills in while decoding, follows zoom and scroll, cached on disk; off by default, on in Settings | issue #2 | 6 | auto |
| F33 | Cut queue: Add to queue snapshots the Range as a Queued cut named clip_NN_<source name>; Cut all cuts the pending ones one after another into one folder (optionally a new subfolder), checks names and existing files once before it starts, goes on after a failure, and Cancel skips the rest; the source goes to the Recycle Bin only after a run in which every clip was saved; entries not yet cut are confirmed before they are discarded | issue #1, ADR 0012 | 6 | auto |
| A1 | Cancel shows no false "ffmpeg error" | RP App. A | 1 | auto |
| A2 | No partial output after cancel or failure; an existing output is replaced only on success | RP App. A | 1 | auto |
| A3 | Typing both times can't produce a silently wrong range | RP App. A | 1 | auto |
| A4 | A time that fails to parse stops the cut | RP App. A | 2 | auto |
| A5 | Output can't be the source file, under any spelling | RP App. A | 1 | auto |
| A6 | Timestamps never show `60` in a field; FFmpeg gets plain seconds | RP App. A | 1 | auto |
| A7 | FFmpeg output decoded as UTF-8; no reader threads that can die and stall the pipe | RP App. A | 1 | auto |
| A8 | No console window flashes from FFmpeg or ffprobe in the windowed build | RP App. A | 4 | manual (scripted) |
| A9 | Probe never blocks the UI; probe errors include stderr | RP App. A | 1 | auto |
| A10 | Platform-correct executable names; the warning lists the real search locations | RP App. A | 1 | auto |
| A11 | Keyframe snapping in Fast mode is predicted and shown before cutting | RP App. A | 3 | auto |
| A12 | Folder build, not a one-file exe that unpacks on every launch | RP App. A | 4 | auto |
| A13 | Legacy cosmetic defects gone (unused imports, label typo) | RP App. A | 2 | auto |
| N1 | Architecture rules: pure core, QProcess only, no Tk, no threads, layering | RP §3.2 | 0 | auto |
| N2 | One state model: every view reflects `Session` changes | BP §7.6 | 1 | auto |
| N3 | HiDPI (150%) rendering, Windows 11 "Show more options" entry, network-share files, 4K HEVC playback, antivirus scan | RP §7 | 4 | manual |
| N4 | Unhandled exceptions are logged; at most one error dialog is open at a time | RP §5 | 2 | auto |

Sources: BP = `BLUEPRINT.md`, RP = `REBUILD_PLAN.md`.

## 7. What the suite does **not** automate

- **A8 (console windows):** the flash is visible only in the frozen, windowed build on a real desktop. It's scripted, and run by hand on every release candidate: `scripts/check_console_flash.py` watches for new console windows while a control run (which must be caught), the built app's `--self-test` and its GUI opening a video with thumbnails on run. It needs a real desktop session, so it isn't part of CI. If a flash ever appears, the fix is `CREATE_NO_WINDOW` through `QProcess.setCreateProcessArgumentsModifier`. At that point, add a unit test that asserts the flag is set.
- **N3:** visual and environment checks from `REBUILD_PLAN.md` §7, run with `docs/release-checklist.md`.
- **Linux desktop checks:** the menu entry in a real desktop, the Dolphin selection and Wayland versus X11 are manual, in `docs/release-checklist.md` "Linux".
- **Playback quality of `QtPlayer`:** UI tests use `FakePlayer`. The real adapter's seek and frame-step accuracy is measured in Phase 2 (`REBUILD_PLAN.md` §9). If it misses by more than one frame, a libmpv adapter replaces it behind the same protocol.

## 8. Rules for changing the suite

- **New behaviour:** add the requirement to §6, then add a test that cites it with `@pytest.mark.req`.
- **Interface changes:** if implementation shows that an interface in §5 is wrong, change §5 and the tests **in the same PR**, and say why in the PR description. Don't weaken an assertion to make code pass.
- **Test independence:** tests never import from each other. Shared code lives in `tests/support/`. Oracles in `media.py` must not import `clipper`.
- **Determinism:** no network access, no real dialogs and no fixed sleeps longer than needed to catch late signals. Wait for signals with `qtbot.waitSignal`/`waitUntil`.
