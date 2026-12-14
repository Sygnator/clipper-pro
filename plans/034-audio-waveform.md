# Plan 034: The timeline shows the audio waveform under the thumbnails

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. A reviewer dispatched you and maintains
> `plans/README.md`: do not edit it.
>
> **Do not commit or push.** The repository owner makes GPG-signed commits personally.
>
> **Drift check (run first)**: `git diff --stat 6c1729c..HEAD -- src/clipper/core/ffmpeg/process.py src/clipper/core/session.py src/clipper/ui/timeline.py src/clipper/ui/theme.py src/clipper/ui/main_window.py src/clipper/ui/settings_dialog.py src/clipper/ui/apply_settings.py src/clipper/platform/settings.py src/clipper/main.py tests/support tests/ui/conftest.py`
> It must print nothing. If it prints anything, compare the "Current state"
> excerpts against the live code; on a mismatch, treat it as a STOP condition.

## Status

- **Priority**: P2
- **Effort**: M
- **Risk**: LOW–MED (new code beside the existing paths; the timeline's paint code changes)
- **Depends on**: none
- **Category**: direction
- **Planned at**: commit `6c1729c`, 2026-12-14
- **Issue**: #2

## Why this matters

Finding a cut point by ear is slow. A waveform shows at a glance where speech starts, where the silence is, where a clap or a bang happens, so the handles can be dropped there directly. The design always planned for it: "An audio waveform is a second track in `TimelineWidget`, fed by a `WaveformService` that mirrors `ThumbnailService`" (REBUILD_PLAN.md:188).

After this plan:
1. With a video open, the timeline has a 28 px strip under the thumbnail track that fills in with the audio waveform while FFmpeg decodes the soundtrack (once per file; later opens are instant from a disk cache).
2. The waveform follows zoom and scroll, and the range shading dims it outside the range, exactly like the thumbnails.
3. **File → Settings… → "Show the audio waveform on the timeline"**, **off by default** (the owner's decision, the same as thumbnails), changes after a restart (like thumbnails).

## Design (decided while planning — do not change)

- **One FFmpeg run per file**, started when the Session gets a source whose `MediaInfo` has an audio stream. It decodes to mono 16-bit PCM at 4000 Hz on stdout:
  ```
  ffmpeg -hide_banner -nostdin -v error -i <src> -vn -sn -dn
         -af aresample=async=1:first_pts=0 -ac 1 -ar 4000 -f s16le pipe:1
  ```
  - **No `-map`.** FFmpeg then picks the audio stream itself, exactly as it does for the cut (`plan_cut` in `src/clipper/core/ffmpeg/jobs.py` passes no `-map` either). So the waveform always shows the sound the clip will contain.
  - `aresample=async=1:first_pts=0` pads silence where the audio starts later than the video, or has gaps, so peak *i* is at time *i*/100 s on the same clock as the player.
  - Verified while planning with the pinned FFmpeg (`n8.1.3`): 10 s fixtures give 40 000–40 128 samples for mp4/webm/avi; a 6 s file with sound at 0–2 s and 4–6 s and silence at 2–4 s gives 601 peaks, loud (≥ 183) at 0.2–1.8 s and 4.2–5.8 s, exactly 0 at 2.2–3.8 s, and the edges land on peak 200/400 ±1. A file with no audio stream makes FFmpeg exit non-zero ("Output file does not contain any stream").
- **Peaks, not samples.** Every 40 samples (1/100 s) become one byte: the loudest absolute sample, `min(255, peak >> 7)` (note: `-(-32768) >> 7 == 256`, hence the `min`). A 2-hour file is 720 000 bytes.
  - 4000 Hz, not 8000: the reduction runs in pure Python on the UI thread (ADR 0004: no threads). Measured while planning: 10 minutes of audio costs 0.47 s of CPU at 4000 Hz and 0.83 s at 8000 Hz, spread over the stdout chunks as they arrive (a few ms each). A visual envelope loses nothing that matters at 2 kHz bandwidth.
- **Fixed resolution.** 100 peaks per second are computed once. The timeline resamples them to its zoom at paint time (the max over the peaks under each pixel column). Zoom never re-runs FFmpeg. The deepest zoom shows 1 s (`MIN_VISIBLE_SECONDS`), so a pixel column never needs more than 1 peak.
- **No timeout.** A soundtrack decode takes as long as the file is big. The run is cancelled when another file is opened, when the file is closed (Session source changes), and dies with the app.
- **Memory:** `FfmpegProcess` keeps all of stdout today. The waveform run would keep up to ~58 MB for a 2-hour file, so `FfmpegProcess` gets `keep_stdout: bool = True`; the waveform passes `False` and works from the `stdout` chunks only.
- **Progressive display:** while decoding, the service emits what it has at most every 250 ms (a child `QTimer`), then a final `complete=True` waveform. Only complete waveforms are cached.
- **Cache:** `DiskCache(cache_dir / "waveforms")`, key `derived_key("waveform", identity, SAMPLE_RATE, PEAKS_PER_SECOND)`, suffix `.peaks`, the raw peak bytes. Pruned at start-up with its own budget (50 MB ≈ 70 two-hour files). With `cache_dir=None` (tests) a small in-memory cache (8 files) is kept, like `ThumbnailService`.
- **Failures** (no audio stream, unreadable file) are remembered per cache key and not retried; any peaks already decoded stay on screen (a final emit with `complete=False`), nothing is cached, the failure is logged with the stderr tail. No dialog: the waveform is decoration.
- **Scaling at paint time:** height = `peak / max(loudest, 32)` × half the strip height, mirrored around the strip's centre line. Normalising to the file's loudest peak makes quiet recordings readable; the floor of 32 (≈ −18 dBFS) keeps near-silent files flat instead of amplifying noise.
- **Layout:** with a waveform source, the widget is 28 px taller (`76 → 104`). The track rectangle (`TRACK_TOP` to `height − TRACK_TOP`) is split: the **video track** keeps exactly the old 56 px height (so thumbnail tile heights — and their cache keys — don't change), the **audio strip** is the bottom 28 px. Range shading, the selection, the handles, the effective-start hatch and the playhead cover the whole track. Keyframe ticks stay at the bottom of the video track. Without a waveform source (setting off, or FFmpeg missing) the widget is exactly as today.
- **Colour:** a new `timeline_colors` key `"waveform"`: the palette's `Text` colour at alpha 150 (neutral, readable in both themes, doesn't compete with the accent-coloured selection).

## Current state (excerpts at `6c1729c`)

Files and roles:
- `src/clipper/core/ffmpeg/thumbnails.py` — `ThumbnailService`; **the pattern to mirror** (generation counter, `cancel_all`, `_deliver_later`, `DiskCache`, in-memory LRU). Read the whole file (181 lines) before Step 3.
- `src/clipper/core/ffmpeg/process.py` — `FfmpegProcess(argv, parent=None, *, timeout_s=None)`, signals `stdout(bytes)` and `finished(Outcome)`.
- `src/clipper/core/cache.py` — `DiskCache`, `FileIdentity`, `file_identity`, `derived_key`.
- `src/clipper/core/session.py` — `StreamInfo`, `MediaInfo` (pure module, no Qt).
- `src/clipper/ui/timeline.py` — `TimelineWidget` (411 lines), `ThumbnailSource` protocol.
- `src/clipper/ui/theme.py` — `timeline_colors(palette)`.
- `src/clipper/ui/main_window.py` — builds the timeline at line 272.
- `src/clipper/platform/settings.py` — `AppSettings`.
- `src/clipper/ui/settings_dialog.py` — `SettingsDialog`, `SettingsChanges`.
- `src/clipper/main.py` — wires services, prunes caches.

`src/clipper/core/ffmpeg/process.py:61-76, 118-123`:
```python
    def __init__(
        self, argv: Sequence[str], parent: QObject | None = None, *, timeout_s: float | None = None
    ) -> None:
        super().__init__(parent)
        self._argv = list(argv)
        self._timeout_ms = None if timeout_s is None else max(1, round(timeout_s * 1000))
        self._scheduled = False
        self._ending: Ending | None = None  # set by cancel() or the timeout, before the kill
        self._done = False
        self._stdout = bytearray()
...
    def _read_stdout(self) -> None:
        if data := self._process.readAllStandardOutput().data():
            chunk = bytes(data)
            self._stdout.extend(chunk)
            self.stdout.emit(chunk)
```
`_on_finished` calls `self._read_stdout()` before `_finish`, so every chunk is emitted **before** `finished`.

`src/clipper/core/session.py:48-58`:
```python
@dataclass(frozen=True)
class MediaInfo:
    duration: float
    container: str
    streams: tuple[StreamInfo, ...] = ()
    keyframes: tuple[float, ...] | None = None

    @property
    def video(self) -> StreamInfo | None:
        return next((s for s in self.streams if s.kind == "video"), None)
```
`StreamInfo.kind` is ffprobe's `codec_type` (`"video"`, `"audio"`, …).

`src/clipper/ui/timeline.py` (key parts):
```python
TRACK_TOP = 10  # px above and below the track, where the handles stick out
...
class ThumbnailSource(Protocol):
    """What the timeline needs from ``ThumbnailService``."""

    thumbnail_ready: SignalAttr  # (t: float, image: QImage)

    def request(self, source: Path, t: float, height: int) -> None: ...
    def cancel_pending(self) -> None: ...
    def cancel_all(self) -> None: ...
...
    def __init__(self, session, player, parent=None, *, thumbnails: ThumbnailSource | None = None):
        ...
        session.subscribe(self._on_session_changed)
        player.position_changed.connect(self._on_position)
        if thumbnails is not None:
            thumbnails.thumbnail_ready.connect(self._on_thumbnail)

    def sizeHint(self) -> QSize:
        return QSize(600, 76)

    def minimumSizeHint(self) -> QSize:
        return QSize(200, 76)
...
    def _on_session_changed(self) -> None:
        if self._session.source != self._source:
            self._source = self._session.source
            self._zoom, self._view_start = 1.0, 0.0
            self._tiles.clear()
            self._wanted = ()
            if self._thumbnails is not None:
                self._thumbnails.cancel_all()
        self.update()
...
    def paintEvent(self, event: QPaintEvent) -> None:
        colors = timeline_colors(self.palette())
        ...
        height = self.height()
        track = QRectF(MARGIN, TRACK_TOP, self._usable_width(), height - 2 * TRACK_TOP)
        path = QPainterPath()
        path.addRoundedRect(track, 4, 4)
        painter.fillPath(path, colors["track"])
        if self._session.duration <= 0:
            painter.end()
            return
        has_thumbnails = self._paint_thumbnails(painter, track)
        x0 = self.x_for_time(self._session.start)
        ...  # shade, selection or frame lines, then:
        self._paint_keyframes(painter, track, colors["keyframe"])
        self._paint_effective_start(painter, track, x0, colors["handle"])
        ...  # handles, playhead
```
`_paint_thumbnails(painter, track)` and `_tile_layout(track)` use `track.height()` for the tile height; `_paint_keyframes` draws ticks from `track.bottom() - 6` to `track.bottom()`.

`src/clipper/ui/theme.py:202-216`:
```python
def timeline_colors(palette: QPalette) -> dict[str, QColor]:
    ...
    return {
        "track": palette.color(QPalette.ColorRole.Base).darker(115 if dark else 108),
        "selection": selection,
        "handle": highlight,
        "playhead": QColor("#ff5252") if dark else QColor("#d32f2f"),
        "keyframe": palette.color(QPalette.ColorRole.PlaceholderText),
        "shade": QColor(0, 0, 0, 140 if dark else 100),  # over the part that isn't cut
    }
```

`src/clipper/platform/settings.py` — boolean settings are stored as `"true"`/`"false"`. The **off-by-default** pattern to copy is `thumbnails`:
```python
    @property
    def thumbnails(self) -> bool:
        """Timeline thumbnails; off by default because they load slowly on 4K videos."""
        value = self._qs.value("thumbnails")
        if isinstance(value, bool):
            return value
        return isinstance(value, str) and value.lower() == "true"

    @thumbnails.setter
    def thumbnails(self, value: bool) -> None:
        self._qs.setValue("thumbnails", "true" if value else "false")
```

`src/clipper/ui/settings_dialog.py` — the thumbnails checkbox (the pattern for the new one) and `accept()`:
```python
        self.thumbnails_check = QCheckBox(self.tr("Show thumbnails on the timeline"))
        self.thumbnails_check.setObjectName("thumbnailsCheck")
        self.thumbnails_check.setToolTip(self.tr("They can take a long time to load on 4K videos."))
        self.thumbnails_check.setChecked(settings.thumbnails)
...
        form.addRow(self.thumbnails_check)
        form.addRow(self.trash_source_check)
...
        note = QLabel(self.tr("Language and thumbnails change after a restart."))
...
    def accept(self) -> None:
        s = self.settings
        language, theme = self.language_combo.currentData(), self.theme_combo.currentData()
        mode, thumbnails = self.mode_combo.currentData(), self.thumbnails_check.isChecked()
        restart = language != s.language or thumbnails != s.thumbnails
        theme_changed, mode_changed = theme != s.theme, mode is not s.default_mode
        s.language, s.theme, s.default_mode, s.thumbnails = language, theme, mode, thumbnails
```

`src/clipper/main.py:24-25, 223-239, 318-320`:
```python
THUMBNAIL_CACHE_BYTES = 300 * 1024 * 1024
KEYFRAME_CACHE_BYTES = 20 * 1024 * 1024  # an entry is about 65 kB for a two-hour video
...
    thumbnail_dir = dirs.cache_dir / "thumbnails"
    keyframe_dir = dirs.cache_dir / "keyframes"
    ...
        thumbnails=ThumbnailService(tools.ffmpeg, thumbnail_dir, parent=app)
        if tools and settings.thumbnails
        else None,
        trash_source=settings.trash_source,
    )
...
    def prune_caches() -> None:
        DiskCache(thumbnail_dir).prune(THUMBNAIL_CACHE_BYTES)
        DiskCache(keyframe_dir).prune(KEYFRAME_CACHE_BYTES)
```
Imports inside `run_gui` are local (`from clipper.core.ffmpeg.thumbnails import ThumbnailService` at line 156); add the new one next to it.

`src/clipper/ui/main_window.py:149-170, 272`: `MainWindow.__init__(*, session, player, runner, prober, dialogs, ffmpeg, keyframer=None, thumbnails: ThumbnailSource | None = None, trash=move_to_trash, trash_source=False)`, stores `self.thumbnails = thumbnails`, and builds `self.timeline = TimelineWidget(self.session, self.player, thumbnails=self.thumbnails)`. `_release_source()` (File → Close, and before moving the source to the Recycle Bin) calls `self.session.clear()`; the timeline sees the source change and cancels its jobs. The new waveform run must be cancelled the same way (it is, by Step 4), or the Recycle Bin move needs its retries every time.

Conventions to match:
- Module docstrings explain *why*, in plain English; comments are rare and say why. Line length 100. Argv lists use `# fmt: skip` (see `thumbnail_argv`).
- `QTimer.singleShot(0, …)` gets `# pyright: ignore[reportUnknownMemberType]`, as in `thumbnails.py:138`.
- Tests: every test carries `@pytest.mark.req("<ID>")`; new modules are imported with `require("clipper.…", phase=6)` from `tests.support.phase`; new tests get `@pytest.mark.phase(6)` (the suite runs at `clipper_phase = "6"`). Integration tests that need real FFmpeg have `pytestmark = [pytest.mark.ffmpeg]` and use the `tools` and `video` fixtures from `tests/integration/conftest.py`. Patterns: `tests/integration/test_thumbnails.py`, `tests/unit/test_thumbnails_pure.py`, `tests/ui/test_timeline.py`.
- Architecture rules (`tests/unit/test_architecture.py`): `clipper/core/**` may import only `PySide6`/`PySide6.QtCore` from Qt, never `clipper.ui`/`clipper.player`/`clipper.platform`; nothing may import `threading`, `subprocess`, `concurrent`, `multiprocessing`.

## Commands you will need

```
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m clipper --self-test
.venv\Scripts\python.exe scripts\translations.py update
.venv\Scripts\python.exe scripts\translations.py build
```
In Git Bash use forward slashes: `.venv/Scripts/python.exe -m pytest -q`. `uv` is not installed. The `.qm` files are gitignored; run `translations.py build` before the UI tests. Run `ruff format .` (without `--check`) on the files you touched if the format check fails.

Baseline before you start: `pytest -q` → 640 passed, 6 skipped (numbers may differ slightly; record them).

## Scope

In scope (the only files you should modify or create):
- `src/clipper/core/ffmpeg/waveform.py` (new), `src/clipper/core/ffmpeg/process.py`, `src/clipper/core/session.py`
- `src/clipper/ui/timeline.py`, `src/clipper/ui/theme.py`, `src/clipper/ui/main_window.py`, `src/clipper/ui/settings_dialog.py`, `src/clipper/ui/apply_settings.py` (docstring only)
- `src/clipper/platform/settings.py`, `src/clipper/main.py`
- `src/clipper/i18n/clipper_pl.ts`, `src/clipper/i18n/clipper_en.ts`
- `tests/support/media.py`, `tests/support/fakes.py`, `tests/support/builders.py`, `tests/ui/conftest.py`
- `tests/unit/test_waveform_pure.py` (new), `tests/integration/test_waveform.py` (new), `tests/integration/test_process.py`, `tests/unit/test_session.py`, `tests/unit/test_settings_store.py`, `tests/ui/test_timeline.py`, `tests/ui/test_settings_dialog.py`, `tests/ui/test_theme.py`
- `TEST_PLAN.md`, `README.md`

Out of scope (do not touch):
- `src/clipper/core/ffmpeg/thumbnails.py` — the pattern, not a target. Don't refactor a shared base class out of it.
- `src/clipper/core/ffmpeg/jobs.py` — the cut stays as it is (no `-map`).
- `site/`, `plans/`, `.github/`, `packaging/`, `docs/adr/`.
- `selftest.py` — the self-test doesn't need the waveform.

## Git workflow

- Branch: `feature/2-audio-waveform` (from an up-to-date `master`).
- Do not commit or push; the owner commits (GPG-signed) from commands the reviewer hands over. Repo commit style: a short imperative subject, e.g. `Close the video, and optionally move the source to the Recycle Bin (#17)`.

## Steps

### Step 1: `MediaInfo.audio`

In `src/clipper/core/session.py`, next to `video`:
```python
    @property
    def audio(self) -> StreamInfo | None:
        return next((s for s in self.streams if s.kind == "audio"), None)
```
In `tests/unit/test_session.py`, add a test (`@pytest.mark.req("F32")`, `@pytest.mark.phase(6)`) building `MediaInfo` with a video and an audio `StreamInfo` → `.audio.kind == "audio"`; with only video → `.audio is None`.

In `tests/support/builders.py`, give `media_info` a keyword `audio: bool = False`; when true, append `session.StreamInfo(kind="audio", codec="aac", duration=duration)` to `streams`. Keep the default `False` so no existing test changes.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_session.py` → all pass.

### Step 2: `FfmpegProcess(keep_stdout=...)`

In `src/clipper/core/ffmpeg/process.py`:
- `__init__` gains a keyword `keep_stdout: bool = True` after `timeout_s`; store `self._keep_stdout`.
- `_read_stdout`: extend `self._stdout` only when `self._keep_stdout`; always emit the chunk.
- Add one sentence to the class or module docstring: "With ``keep_stdout=False`` the output arrives only through ``stdout`` and ``Outcome.stdout`` is empty, for runs whose output is too big to keep."

In `tests/integration/test_process.py`, add (`@pytest.mark.req("F32")`, `@pytest.mark.phase(6)`) a test modelled on `test_a_run_delivers_its_exit_code_and_stdout`: `FfmpegProcess([str(tools.ffmpeg), "-hide_banner", "-version"], keep_stdout=False)` → chunks joined start with `b"ffmpeg version"`, `outcome.succeeded`, `outcome.stdout == b""`.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/integration/test_process.py` → all pass.

### Step 3: `src/clipper/core/ffmpeg/waveform.py`

Create the module. Target shape (load-bearing; names are used by the tests and the timeline):

```python
"""Timeline waveform: one FFmpeg run per file decodes the audio to peaks, cached on disk.

FFmpeg picks the audio stream itself, as it does for the cut (neither passes -map), so the
waveform shows the sound the clip will have. The audio is mixed to mono at SAMPLE_RATE and
reduced to PEAKS_PER_SECOND peaks per second: the loudest sample of each bucket, scaled
to 0-255. The timeline resamples those peaks to its zoom, so zooming never decodes again.
The reduction runs on the UI thread as the chunks arrive (ADR 0004), which is why the
rate is low: a visual envelope needs no more.
"""

SAMPLE_RATE = 4000
PEAKS_PER_SECOND = 100
SAMPLES_PER_PEAK = SAMPLE_RATE // PEAKS_PER_SECOND
UPDATE_INTERVAL_MS = 250  # how often a decode in progress is shown
MEMORY_ITEMS = 8  # whole files; a two-hour one is about 720 kB


def waveform_argv(ffmpeg: Path, source: Path) -> list[str]:
    return [
        str(ffmpeg), "-hide_banner", "-nostdin", "-v", "error", "-i", str(source),
        "-vn", "-sn", "-dn", "-af", "aresample=async=1:first_pts=0",
        "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1",
    ]  # fmt: skip


def cache_key(identity: FileIdentity) -> str:
    """Identifies the peaks of one version of a file at this module's resolution."""
    return derived_key("waveform", identity, SAMPLE_RATE, PEAKS_PER_SECOND)


@dataclass(frozen=True)
class Waveform:
    peaks: bytes  # one per 1/PEAKS_PER_SECOND s from t = 0; 0 is silence, 255 full scale
    loudest: int  # max(peaks), or 0 when empty
    complete: bool  # False while FFmpeg is still decoding, or when it stopped early


class PeakBuilder:
    """Turns little-endian s16 mono chunks, split anywhere, into peaks."""

    def __init__(self) -> None:
        self.peaks = bytearray()
        self.loudest = 0
        self._carry = b""

    def feed(self, data: bytes) -> None:
        data = self._carry + data
        whole = len(data) - len(data) % (2 * SAMPLES_PER_PEAK)
        self._carry = data[whole:]
        self._add(data[:whole])

    def finish(self) -> None:
        """Turn the last, shorter bucket into a peak too (a trailing odd byte is dropped)."""
        tail = self._carry[: len(self._carry) // 2 * 2]
        self._carry = b""
        self._add(tail)

    def _add(self, data: bytes) -> None:
        samples = array("h")
        samples.frombytes(data)
        if sys.byteorder == "big":
            samples.byteswap()
        for i in range(0, len(samples), SAMPLES_PER_PEAK):
            bucket = samples[i : i + SAMPLES_PER_PEAK]
            peak = min(255, max(max(bucket), -min(bucket)) >> 7)
            self.peaks.append(peak)
            self.loudest = max(self.loudest, peak)

    def waveform(self, complete: bool) -> Waveform:
        return Waveform(bytes(self.peaks), self.loudest, complete)
```

Then `WaveformService(QObject)`, mirroring `ThumbnailService` (read it first). Required behaviour and API:

- `waveform_changed = Signal(object, object)` — `(source: Path, waveform: Waveform)`; `source` is the exact `Path` object passed to `request`.
- `__init__(self, ffmpeg: Path, cache_dir: Path | None, parent: QObject | None = None)`: `self._disk = DiskCache(cache_dir) if cache_dir is not None else None`; `self._memory: OrderedDict[str, bytes]`; `self._failed: set[str]`; `self._process: FfmpegProcess | None = None`; `self._generation = 0`; `self.processes_started = 0`; a child timer `self._update_timer = QTimer(self)`, single-shot, interval `UPDATE_INTERVAL_MS`, whose `timeout` emits the partial waveform of the current run.
- `idle` property: `self._process is None`.
- `request(source)`: **one file at a time** — first call `self.cancel_all()`. Then `identity = file_identity(source)`; `None` → return. `key = cache_key(identity)`; in `_failed` → return. Cached (memory, then disk `.peaks`; a disk hit goes into memory) → deliver `Waveform(peaks, max(peaks, default=0), True)` **from the event loop** with the generation check (copy `_deliver_later` from `thumbnails.py`) and return. Otherwise start `FfmpegProcess(waveform_argv(...), self, keep_stdout=False)` (no timeout), count `processes_started`, keep a fresh `PeakBuilder` and `(key, source)` for this run, connect:
  - `stdout(chunk)`: if the run's generation is still current: `builder.feed(chunk)`, and start `_update_timer` if it isn't active.
  - `finished(outcome)`: if the generation is not current, return (a cancelled run). Otherwise set `self._process = None`, stop the timer, `builder.finish()`. If `outcome.succeeded` and `builder.peaks`: remember in memory (evict the oldest past `MEMORY_ITEMS`), write to disk, emit `builder.waveform(True)`. Otherwise: add `key` to `_failed`, `log.info("waveform failed for %s: %s", source, outcome.stderr)`, and if `builder.peaks` is non-empty emit `builder.waveform(False)` once.
  - Use closures that capture `generation = self._generation` at launch, as `KeyframeProber.__call__` does in `probe.py`.
- `cancel_all()`: `self._generation += 1`; stop the timer; if a process is running, `cancel()` it and set `self._process = None`; drop the current builder. Nothing more is delivered for earlier requests.
- Imports allowed: stdlib (`array`, `sys`, `logging`, `collections.OrderedDict`, `dataclasses`, `pathlib`), `PySide6.QtCore` (`QObject`, `QTimer`, `Signal`), `clipper.core.cache`, `clipper.core.ffmpeg.process`. **No `PySide6.QtGui`.**

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_architecture.py` → all pass; `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe src/clipper/core/ffmpeg/waveform.py` → `0 errors`.

### Step 4: The timeline draws it

In `src/clipper/ui/theme.py`, in `timeline_colors`, build the colour before the `return` the way `selection` is built:
```python
    waveform = QColor(palette.color(QPalette.ColorRole.Text))
    waveform.setAlpha(150)
```
and add `"waveform": waveform,` to the returned dict.

In `src/clipper/ui/timeline.py`:
1. Constant `WAVEFORM_HEIGHT = 28  # px, the audio strip under the thumbnails`. Import `Waveform` and `PEAKS_PER_SECOND` from `clipper.core.ffmpeg.waveform`, `QLineF` from `PySide6.QtCore`. Constant `MIN_LOUDEST = 32  # near-silent files stay flat instead of showing amplified noise`.
2. A protocol next to `ThumbnailSource`:
   ```python
   class WaveformSource(Protocol):
       """What the timeline needs from ``WaveformService``."""

       waveform_changed: SignalAttr  # (source: Path, waveform: Waveform)

       def request(self, source: Path) -> None: ...

       def cancel_all(self) -> None: ...
   ```
3. `__init__` gains keyword `waveform: WaveformSource | None = None`; store `self._waveform_source = waveform`, `self._waveform: Waveform | None = None`, `self._waveform_asked: Path | None = None`; connect `waveform.waveform_changed` to `self._on_waveform` when not `None`. Call `self._request_waveform()` at the end of `__init__` too (a Session may already hold a file).
4. `sizeHint`/`minimumSizeHint`: height `76 + (WAVEFORM_HEIGHT if self._waveform_source is not None else 0)`. Put `76` in a constant `BASE_HEIGHT = 76`.
5. `_on_session_changed`: in the source-changed branch also set `self._waveform = None`, `self._waveform_asked = None`, and call `self._waveform_source.cancel_all()` when it isn't `None`. After the branch (before `self.update()`), call `self._request_waveform()`.
6. `_request_waveform()`: if there is a source, `media` is not `None`, `media.audio` is not `None`, a waveform source exists and `self._waveform_asked != source` → `request(source)` and set `_waveform_asked = source`. (Keyframes arriving later replace `media` and notify again; `_waveform_asked` prevents a second request.)
7. `_on_waveform(source, waveform)`: if `source == self._session.source`, store it and `self.update()`; else ignore.
8. `paintEvent`: compute `track` as today. Then:
   ```python
   audio = self._waveform_source is not None
   video_track = track.adjusted(0, 0, 0, -WAVEFORM_HEIGHT) if audio else track
   audio_track = QRectF(track.left(), track.bottom() - WAVEFORM_HEIGHT, track.width(), WAVEFORM_HEIGHT)
   ```
   Pass `video_track` (not `track`) to `_paint_thumbnails` and `_paint_keyframes`. Right after `_paint_thumbnails`, if `audio`, call `self._paint_waveform(painter, audio_track, colors["waveform"])`. Everything else (shade, selection/frame lines, effective start, handles, playhead) keeps using `track`, so it covers both. The order matters: the waveform is drawn **before** the shade so the shade dims it outside the range.
9. `_paint_waveform(painter, strip, color)`:
   ```python
   waveform = self._waveform
   if waveform is None or not waveform.peaks:
       return
   peaks = waveform.peaks
   scale = (strip.height() / 2 - 1) / max(waveform.loudest, MIN_LOUDEST)
   mid = strip.center().y()
   lines: list[QLineF] = []
   for px in range(math.floor(strip.left()), math.ceil(strip.right())):
       i0 = int(self.time_for_x(px) * PEAKS_PER_SECOND)
       if i0 >= len(peaks):
           break
       i1 = max(i0 + 1, math.ceil(self.time_for_x(px + 1) * PEAKS_PER_SECOND))
       half = max(peaks[i0:i1]) * scale
       if half >= 0.5:
           lines.append(QLineF(px + 0.5, mid - half, px + 0.5, mid + half))
   painter.save()
   painter.setClipRect(strip)
   painter.setPen(QPen(color, 1))
   painter.drawLines(lines)
   painter.restore()
   ```
10. Update the module docstring: it now also draws an audio waveform from an optional `WaveformSource`, requested once per file.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/ui/test_timeline.py tests/ui/test_theme.py` → all pass (no test uses a waveform yet; nothing may change for them).

### Step 5: MainWindow, settings, wiring

- `src/clipper/ui/main_window.py`: `__init__` gains keyword `waveform: WaveformSource | None = None` (after `thumbnails`), stores `self.waveform = waveform`, and passes `waveform=self.waveform` to `TimelineWidget`. Import `WaveformSource` from `clipper.ui.timeline` next to `ThumbnailSource`.
- `src/clipper/platform/settings.py`: property `waveform` copied from `thumbnails` (off by default; key `"waveform"`), docstring `"""The audio waveform under the timeline; off by default, like thumbnails."""`. Place it right after `thumbnails`.
- `src/clipper/ui/settings_dialog.py`:
  - `self.waveform_check = QCheckBox(self.tr("Show the audio waveform on the timeline"))`, objectName `waveformCheck`, tooltip `self.tr("The first time a video is opened, its soundtrack is read once; after that the waveform comes from the cache.")`, checked from `settings.waveform`. Add `form.addRow(self.waveform_check)` right after the thumbnails row.
  - `accept()`: `waveform = self.waveform_check.isChecked()`; `restart = language != s.language or thumbnails != s.thumbnails or waveform != s.waveform`; save `s.waveform = waveform` with the others.
  - The note becomes `self.tr("Language, thumbnails and the waveform change after a restart.")`.
  - Module docstring: add "the waveform" to the list.
- `src/clipper/ui/apply_settings.py`: docstring line "language and thumbnails need a restart" → "language, thumbnails and the waveform need a restart". No code change.
- `src/clipper/main.py`:
  - Constant `WAVEFORM_CACHE_BYTES = 50 * 1024 * 1024  # an entry is about 720 kB for a two-hour video` next to the others.
  - `from clipper.core.ffmpeg.waveform import WaveformService` next to the `ThumbnailService` import.
  - `waveform_dir = dirs.cache_dir / "waveforms"` next to `thumbnail_dir`.
  - `MainWindow(..., waveform=WaveformService(tools.ffmpeg, waveform_dir, parent=app) if tools and settings.waveform else None, ...)` after `thumbnails=`.
  - `prune_caches()` also runs `DiskCache(waveform_dir).prune(WAVEFORM_CACHE_BYTES)`.

**Verify**: `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → `0 errors`; `.venv/Scripts/python.exe -m pytest -q tests/ui tests/unit` → all pass.

### Step 6: Test support

- `tests/support/fakes.py`: `FakeWaveform(QObject)` next to `FakeThumbnails`: `waveform_changed = Signal(object, object)`, records `requests: list[Path]` and `cancel_all_calls: int`, plus a helper `deliver(source, peaks: bytes, complete=True)` that emits `Waveform(peaks, max(peaks, default=0), complete)` (import `Waveform` late inside the method, as `builders.py` does, so the module imports before phase gating).
- `tests/ui/conftest.py`: `Harness` gains `waveform: FakeWaveform`; `build()` gains a keyword `waveform: bool = True`; it creates `FakeWaveform()` and passes it to `MainWindow` as `waveform=` only when `waveform` is true (else `None`, the fake still goes into the Harness). `Harness.load(...)` gains `audio: bool = False`, passed to `media_info(..., audio=audio)`.
- `tests/support/media.py`:
  - `SINE = "sine=frequency=440:sample_rate=48000"`; `Recipe` gains a field `audio: str = SINE` (after `size`); `argv` uses `"-f", "lavfi", "-i", self.audio`; `key` appends `self.audio` to the JSON list **only when it differs from `SINE`**, so every cached fixture keeps its key. Update the class docstring ("…+ sine tone, or the recipe's own audio").
  - New recipes:
    ```python
    # Sound at 0-2 s and 4-6 s, silence at 2-4 s: where the waveform must be flat.
    "gaps": Recipe(
        "gaps", "mp4", "h264",
        ("-c:v", "libx264", "-preset", "ultrafast", *_KEYINT, "-pix_fmt", "yuv420p", "-c:a", "aac"),
        ("libx264", "aac"),
        duration=6.0,
        audio="aevalsrc=exprs='if(between(t,2,4),0,0.8*sin(2*PI*440*t))':sample_rate=48000",
    ),
    "noaudio": Recipe(
        "noaudio", "mp4", "h264",
        ("-c:v", "libx264", "-preset", "ultrafast", *_KEYINT, "-pix_fmt", "yuv420p", "-an"),
        ("libx264",),
        duration=2.0,
    ),
    ```

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/ui` → all pass. If an existing timeline test fails only because the widget is now 28 px taller, see STOP conditions.

### Step 7: Tests

All new tests: `@pytest.mark.phase(6)` and `@pytest.mark.req("F32")` (add `"F18"` where the timeline is involved, `"F23"` for settings, `"F22"` for theme).

`tests/unit/test_waveform_pure.py` (model: `tests/unit/test_thumbnails_pure.py`; `waveform = require("clipper.core.ffmpeg.waveform", phase=6)`):
- `waveform_argv`: `argv[0] == str(ffmpeg)`; `argv[argv.index("-i") + 1] == str(src)` for a path with Polish letters and a space; contains `-nostdin`, `-vn`; `"-map" not in argv`; `-ar` is followed by `"4000"`, `-ac` by `"1"`, `-f` by `"s16le"`; `argv[-1] == "pipe:1"`; `"-ss" not in argv`.
- `cache_key`: stable; changes with path, size, mtime (copy the identity pattern from the thumbnails test); alphanumeric.
- `PeakBuilder`: (a) 100 buckets of silence → 100 zero peaks; (b) one bucket whose loudest sample is `12800` → peak `100`; (c) a bucket containing `-32768` → `255`; (d) the same bytes fed in one chunk and fed in 7-byte chunks give identical `peaks` (exercise the odd-byte carry); (e) 50 samples → `feed` gives 1 peak, `finish()` adds the 2nd from the remaining 10 samples; (f) `loudest` equals `max(peaks)`. Build input with `array("h", [...]).tobytes()` (little-endian on all CI runners; add `if sys.byteorder == "big": byteswap()` for symmetry).

`tests/integration/test_waveform.py` (model: `tests/integration/test_thumbnails.py`; `pytestmark = [pytest.mark.ffmpeg]`; collect emits with `service.waveform_changed.connect(lambda s, w: got.append((s, w)))`; wait for a complete one with `qtbot.waitUntil(lambda: any(w.complete for _, w in got), timeout=30_000)`):
- **gaps**: `video("gaps")` → final waveform `complete`, `len(peaks)` within 600 ± 5, `min(peaks[20:180]) >= 100`, `max(peaks[220:380]) <= 5`, `min(peaks[420:580]) >= 100`, `loudest >= 150`.
- **length follows the duration**: `video("mp4")` (10 s) → `len(peaks)` within 1000 ± 5.
- **disk cache**: a first service with `tmp_path / "cache"` completes; a second service with the same dir → `got` is still empty right after `request` returns (delivery is from the event loop), then one complete waveform arrives, `processes_started == 0`, equal peaks.
- **no audio stream**: `video("noaudio")` → wait `qtbot.waitUntil(lambda: service.idle, timeout=30_000)`; no complete waveform was emitted; `processes_started == 1`; a second `request` of the same file → `processes_started` still 1 (not retried).
- **cancel**: `request(video("long"))` then `cancel_all()` at once → `qtbot.wait(1_500)` → nothing emitted, `service.idle`.
- **a new request replaces the old one**: `request(long)`, then `request(mp4)` → wait for a complete one → every emitted source is the mp4 path.

`tests/integration/test_process.py`: the test from Step 2.

`tests/unit/test_session.py`: the test from Step 1.

`tests/unit/test_settings_store.py`: `waveform` is `False` by default, `True` survives a restart (`sync()`, new `AppSettings`), and an unreadable value (`waveform=maybe`) reads as `False` (mirror `test_thumbnails_are_off_by_default_and_persist` and `test_unreadable_thumbnails_value_means_off`).

`tests/ui/test_settings_dialog.py`: `waveformCheck` starts unticked; ticking it and accepting → `settings.waveform is True` and `dialog.changes.restart_required is True` (model: `test_thumbnails_choice_is_saved_and_needs_a_restart`).

`tests/ui/test_theme.py`: in `test_timeline_colours_come_from_the_theme`, add `"waveform"` to the required key set.

`tests/ui/test_timeline.py`:
- **requests**: `h = harness(); h.load(100, audio=True)` → `h.waveform.requests == [h.session.source]`. Then `h.keyframer.succeed((0.0, 2.0, 4.0))` (the background keyframe scan answers, which replaces the Session's `media` and notifies; pattern: `test_keyframes_arrive_in_the_background_and_predict_the_fast_start` in `tests/ui/test_main_window.py`) and `timeline.grab()` → `timeline.keyframes() == (0.0, 2.0, 4.0)` and still exactly one request.
- **no audio, no request**: `h.load(100)` (audio False) → `h.waveform.requests == []`.
- **another file**: `h.load(100, audio=True)`, then `h.load(50, name="drugi film.mp4", audio=True)` → `h.waveform.cancel_all_calls` grew by at least 1 and `requests[-1]` is the new source.
- **height**: with the default harness `timeline.sizeHint().height() == 104`; with `harness(waveform=False)` it is `76`.
- **drawn**: `h.load(100, audio=True)`, `timeline.resize(800, timeline.height())`, sample `before = timeline.grab().toImage()`; deliver `bytes([0] * 5000 + [255] * 5000)` (silence for 0–50 s, full for 50–100 s). Take `y = round(timeline.height() - 10 - WAVEFORM_HEIGHT / 2)` (the strip's centre; import `WAVEFORM_HEIGHT` from the timeline module) and `x_loud = round(timeline.x_for_time(75))`, `x_quiet = round(timeline.x_for_time(25))`. After `image = timeline.grab().toImage()`: `image.pixelColor(x_loud, y) != before.pixelColor(x_loud, y)` and `image.pixelColor(x_quiet, y) == before.pixelColor(x_quiet, y)`.
- **a waveform for another file is ignored**: deliver for `h.tmp / "other.mp4"` → the image at `x_loud, y` is unchanged.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_waveform_pure.py tests/integration/test_waveform.py tests/ui/test_timeline.py tests/ui/test_settings_dialog.py tests/unit/test_settings_store.py tests/ui/test_theme.py` → all pass.

### Step 8: Translations, requirements, docs

- `.venv/Scripts/python.exe scripts/translations.py update`, then translate every new entry in `src/clipper/i18n/clipper_pl.ts` (no `type="unfinished"` left), then `build`. Polish:
  - "Show the audio waveform on the timeline" → "Pokazuj falę dźwiękową na osi czasu"
  - "The first time a video is opened, its soundtrack is read once; after that the waveform comes from the cache." → "Przy pierwszym otwarciu wideo ścieżka dźwiękowa jest raz odczytywana; potem fala pochodzi z pamięci podręcznej."
  - "Language, thumbnails and the waveform change after a restart." → "Język, miniatury i fala dźwiękowa zmienią się po ponownym uruchomieniu."
  - `clipper_en.ts`: leave the English entries as the tool leaves them (as for existing entries).
  - The old "Language and thumbnails change after a restart." entry becomes obsolete; leave whatever `update` does with it.
- `TEST_PLAN.md`:
  - §6 table, after F31: `| F32 | Timeline audio waveform: one FFmpeg decode per file of the audio stream the cut keeps, shown as a strip under the thumbnails that fills in while decoding, follows zoom and scroll, cached on disk; off by default, on in Settings | issue #2 | 6 | auto |`
  - §5.3 `process`: add `keep_stdout=True` to the `FfmpegProcess` signature line and one sentence: with `keep_stdout=False`, `Outcome.stdout` is empty and the output arrives only through `stdout`.
  - §5.3, after `thumbnails`, a `waveform` (Phase 6) entry in the same style: `waveform_argv(ffmpeg, src)` (no `-map`, mono s16le at 4000 Hz on stdout), `cache_key(identity)`, `Waveform(peaks, loudest, complete)` with 100 peaks per second from t = 0, `PeakBuilder` (`feed`, `finish`), and `WaveformService(ffmpeg, cache_dir)`: `waveform_changed(source, Waveform)`, `request(src)` (one file at a time; a new request cancels the previous), `cancel_all()`, partial waveforms while decoding then one `complete` one, failures remembered and not retried, `processes_started` and `idle` for diagnostics.
  - §5.5 timeline: one bullet — "Phase 6: with a `waveform` source (optional, `WaveformSource`), the widget is 28 px taller; it requests the waveform once per source whose `MediaInfo.audio` exists, calls `cancel_all()` when the source changes, and draws the peaks in a strip under the thumbnails." §5.5 theme: add `waveform` to the key list. §5.5 `MainWindow`: add `waveform` (Phase 6, optional) next to `thumbnails`. §5.5 settings dialog: add `waveformCheck`.
- `README.md`: in the timeline bullet (line 28), add a sentence after the thumbnails one: "An audio waveform under them shows where the sound is; it is off by default too, and turned on in the same place." In the Settings paragraph (line 65): "…timeline thumbnails, the audio waveform and, …" and "Language, thumbnails and the waveform change after a restart…".

**Verify**: `grep -c 'type="unfinished"' src/clipper/i18n/clipper_pl.ts` → `0`; `.venv/Scripts/python.exe -m pytest -q tests/test_traceability.py` → all pass.

### Step 9: The full gate

Run `translations.py build`, then all five commands from "Commands you will need". Expected: ruff "All checks passed!", format clean, pyright `0 errors`, pytest all passed (more than the baseline), self-test ends with `self-test OK`.

## Test plan

Unit: argv, cache key, `PeakBuilder` (silence, scaling, clamp, chunk splits, the last bucket), `MediaInfo.audio`, the setting. Integration (real FFmpeg): the gaps fixture lands silence and sound at the right peaks, the peak count follows the duration, the disk cache, no audio stream, cancel, a newer request wins, `keep_stdout=False`. UI: one request per file with audio, none without, cancel on a file change, the widget height with and without a source, the strip is drawn where the peaks are loud and not where they are silent, a waveform for another file is ignored, the Settings checkbox. Manual (owner, in the PR checklist): tick the setting and restart, then a real 1–2 h file — the UI stays responsive while the strip fills in, reopening is instant; light and dark themes; 150% scaling.

## Done criteria

- [ ] The full gate passes as in Step 9.
- [ ] `grep -n "QtGui" src/clipper/core/ffmpeg/waveform.py` prints nothing.
- [ ] `grep -n "\-map" src/clipper/core/ffmpeg/waveform.py` prints nothing.
- [ ] `grep -c 'type="unfinished"' src/clipper/i18n/clipper_pl.ts` prints `0`.
- [ ] `git status` shows only files listed in Scope.

## STOP conditions

Stop and report back (do not improvise) if:
- The drift check prints anything and an excerpt above no longer matches the code.
- The pinned FFmpeg rejects `aresample=async=1:first_pts=0` or the gaps test's silence lands more than 5 peaks away from 200–400 (the clock alignment assumption is wrong).
- An existing timeline or main-window test fails because the widget is taller and the fix is anything other than passing `waveform=False` to that test's harness. Do not change pixel coordinates in existing tests.
- Thumbnail requests in `test_visible_tiles_are_requested_and_drawn` ask for a different tile height than before (the video track must keep its 56 px).
- `tests/unit/test_architecture.py` fails because of an import this plan asks for.
- The UI visibly stalls (pytest-qt timeouts) while a waveform decodes — the per-chunk Python cost is higher than measured; report the chunk sizes instead of adding a thread.

## Maintenance notes

- **The cut and the waveform must pick the same audio stream.** Both rely on FFmpeg's automatic selection today. If the cut ever gains `-map` (deferred by design, REBUILD_PLAN.md:228), give `waveform_argv` the same audio map.
- Changing `SAMPLE_RATE` or `PEAKS_PER_SECOND` changes the cache key, so old entries are simply never read again and get pruned.
- The cut queue (#1) and a cut list will want several ranges on one timeline; the waveform is per file, so it needs no change, but the range shading code that now covers the strip will be generalised there.
- A live on/off toggle (no restart) would need `TimelineWidget` to accept a source after construction and change its height; left out to match thumbnails.
- In review, scrutinise: generation checks in every callback of `WaveformService` (a stale chunk must never feed the new file's builder), the `min(255, …)` clamp, and that `_release_source()` still leaves no FFmpeg holding the source (the timeline's `cancel_all()` on the source change).
