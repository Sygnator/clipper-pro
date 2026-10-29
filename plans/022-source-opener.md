# Plan 022: One module, `SourceOpener`, drives opening a Source and drops stale answers

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat a88bfd1..HEAD -- src/clipper/core/opening.py src/clipper/ui/main_window.py tests/support/fakes.py tests/ui/conftest.py tests/ui/test_main_window.py tests/unit/test_opening.py tests/unit/test_architecture.py TEST_PLAN.md REBUILD_PLAN.md`
> If an in-scope file changed since this plan was written, compare the
> "Current state" excerpts with the live code. A mismatch is a STOP condition.

## Status

- **Priority**: P2
- **Effort**: M
- **Risk**: MED (the UI tests' fake prober becomes asynchronous, so every UI test that opens a file now waits for the event loop)
- **Depends on**: plan 021 (DONE, merged in `a88bfd1`)
- **Category**: tech-debt (architecture)
- **Planned at**: commit `a88bfd1`, 2026-10-29
- **Issue**: #27

## Why this matters

Opening a Source takes three steps: probe the file, load it into the Session, then scan for Keyframes in the background. An answer that arrives for a file that is no longer current must be dropped. Today `MainWindow` does all of this in closures. It keeps a `_probe_token` and a `_probing` flag, compares tokens, and drives `session.load`, the player, the preview page, the status text and the keyframe scan from inside the probe callback. No test covers "a late probe answer for the previous file is ignored". The UI tests' `FakeProber` can even answer inside the call, which the real `Prober` never does.

After this plan, a new module `clipper/core/opening.py` (no Qt, no widgets) owns the flow and its stale-answer rule. It reports its state as a typed value (`Reading`, `Loaded` or `Failed`). `MainWindow` calls `opener.open(path)` and renders that state. The fake prober answers from the event loop, like the real one. New unit tests cover a late probe answer and late Keyframes for the previous file.

## Decisions (made by the owner and the planner; implement exactly this)

1. **The owner decided where the module lives:** `src/clipper/core/opening.py`. It imports no Qt, and it is added to the `PURE` set in `tests/unit/test_architecture.py`. User-facing texts (`self.tr(...)`) stay in `MainWindow`.
2. **The owner decided the scope: domain side only.** The module owns the probe, `Session.load` and the Keyframes. `MainWindow` reacts to `Loaded` by calling `player.load`, switching the preview page and setting the status text.
3. **The owner decided where the refusals stay.** The "a cut is running" refusals stay in `MainWindow`, in `_choose_source`, `open_external` and `dropEvent`, unchanged.
4. **The planner decided on two counters, each with one clear rule.**
   - `_opening` is bumped by every `open()`. Only the latest open's probe answer counts.
   - `_loaded` is the open whose Source the Session holds. Only its Keyframes count.

   **This is one deliberate behaviour change.**
   - **Today:** the window compares Keyframes against the *open* token. If the user opens file A and then tries a broken file B, A's Keyframes are dropped when they arrive, even though A is still loaded, so A's timeline never gets ticks. The same happens while B is still being read.
   - **After this plan:** A's Keyframes are attached as long as A is loaded.

   This is a fix, and the PR must say so.
5. **The planner decided which guards stay outside the module, as defence in depth.**
   - **`KeyframeProber._generation`** (`src/clipper/core/ffmpeg/probe.py`) stays. It is that prober's own contract: a new request cancels the previous scan and kills its process, and `tests/integration/test_prober.py` tests it.
   - **The source check in `Session.set_keyframes`** stays. It is part of the Session's interface (`TEST_PLAN.md` §5.2, `tests/unit/test_session.py::test_keyframes_for_another_file_are_ignored`).
   - **`TimelineWidget._on_session_changed` → `cancel_all`** stays. It is about thumbnails, not probe answers.

   **None of these three files changes.**
6. **The planner decided `MainWindow`'s constructor doesn't change.** It still takes `prober=` and `keyframer=`, and builds the `SourceOpener` itself, so `src/clipper/main.py` and the test harness's constructor call stay as they are. The `Prober` and `Keyframer` type aliases move from `main_window.py` into `opening.py`.

## Current state

### `src/clipper/ui/main_window.py` (938 lines)

The seam aliases, at lines 96–99:

```python
Prober = Callable[[Path, Callable[[MediaInfo], None], Callable[[ProbeError], None]], None]
Keyframer = Callable[
    [Path, Callable[[tuple[float, ...]], None], Callable[[ProbeError], None]], None
]
```

The constructor state, at lines 141–151. Lines 164–170 then subscribe:

```python
        self.session = session
        self.player = player
        self.runner = runner
        self.prober = prober
        self.dialogs = dialogs
        self.tools = tools
        self.keyframer = keyframer
        self.thumbnails = thumbnails
        self._probe_token = 0
        self._probing = False
        ...
        session.subscribe(self._refresh)
        player.position_changed.connect(self._on_player_position)
```

The open flow, at lines 535–590:

```python
    def open_file(self, path: Path) -> None:
        """Probe ``path`` asynchronously and load it into the Session on success."""
        path = Path(path).expanduser().resolve()
        if not path.is_file():
            self.dialogs.error(
                self.tr("Cannot open the video"), self.tr("The file does not exist."), str(path)
            )
            return
        self._probe_token += 1
        token = self._probe_token
        self._probing = True
        self.status.setText(self.tr("Reading {name}…").format(name=path.name))
        self._refresh()

        def succeeded(media: MediaInfo) -> None:
            if token != self._probe_token:
                return
            self._probing = False
            self.session.load(path, media)
            self._set_saved_output(None)
            self.player.load(path)
            self.preview.setCurrentIndex(1)
            self.status.setText(self.tr("Loaded {name}.").format(name=path.name))
            self._refresh()
            if media.keyframes is None:
                self._find_keyframes(path, token)

        def failed(error: ProbeError) -> None:
            if token != self._probe_token:
                return
            self._probing = False
            self.status.setText(self.tr("Could not read {name}.").format(name=path.name))
            self.dialogs.error(
                self.tr("Cannot open the video"),
                self.tr(
                    "FFprobe could not read “{name}”. It may be damaged or not a video."
                ).format(name=path.name),
                error.stderr or str(error),
            )
            self._refresh()

        self.prober(path, succeeded, failed)

    def _find_keyframes(self, path: Path, token: int) -> None:
        """Scan for keyframes in the background; the timeline shows them when they arrive."""
        if self.keyframer is None:
            return

        def succeeded(keyframes: tuple[float, ...]) -> None:
            if token == self._probe_token:
                self.session.set_keyframes(path, keyframes)

        def failed(error: ProbeError) -> None:
            log.warning("keyframe scan failed for %s: %s\n%s", path, error, error.stderr)

        self.keyframer(path, succeeded, failed)
```

`_probing` is also read at line 732 (`start_cut`):

```python
        if self.runner.is_running() or self.tools is None or self._probing:
            return
```

and at lines 893–894 (`_blocking_reason`):

```python
        if self._probing:
            return self.tr("Reading the video…")
```

`git grep -n "window\.prober\|window\.keyframer\|main_window.Prober\|import Prober" -- src tests` is empty. Nothing outside the window reads `self.prober`, `self.keyframer` or the aliases.

### `src/clipper/core/session.py`: the listener convention to copy

```python
Listener = Callable[[], None]          # line 85
...
    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Call ``listener()`` after every change; returns an idempotent unsubscribe."""
        self._listeners.append(listener)

        def unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe
```

`Session.load(source, media)` notifies its listeners once. In the window, that runs `MainWindow._refresh`, which calls `_blocking_reason`. `Session.set_keyframes(source, keyframes)` ignores keyframes for a source that isn't loaded.

### `tests/support/fakes.py`, lines 92–123

```python
class FakeProber:
    """Callable with the prober signature ``(path, on_success, on_failure) -> None``.

    With ``auto`` set it answers immediately; otherwise the test answers later with
    ``succeed()`` or ``fail()``, which models the asynchronous probe.
    """

    def __init__(self, auto: Any = None) -> None:
        self.auto = auto
        self.calls: list[Path] = []
        self._pending: list[tuple[Callable[[Any], None], Callable[[Any], None]]] = []

    def __call__(
        self, path: Path, on_success: Callable[[Any], None], on_failure: Callable[[Any], None]
    ) -> None:
        self.calls.append(Path(path))
        if self.auto is not None:
            on_success(self.auto)
        else:
            self._pending.append((on_success, on_failure))

    def succeed(self, media: Any) -> None:
        on_success, _ = self._pending.pop(0)
        on_success(media)

    def fail(self, error: Any) -> None:
        _, on_failure = self._pending.pop(0)
        on_failure(error)


class FakeKeyframer(FakeProber):
    """The ``keyframer(path, on_success, on_failure)`` seam. Answer with ``succeed(keyframes)``."""
```

The imports, at line 14: `from PySide6.QtCore import QObject, Signal`.

### `tests/ui/conftest.py`

- `Harness` is a dataclass. Its fields are `window, session, player, runner, prober, dialogs, keyframer, thumbnails, tmp`, then `session_mod: Any = field(repr=False)`.
- `Harness.load` (lines 56–64) sets `self.prober.auto = self.media(...)`, calls `self.window.open_file(path)` and returns `path`. It relies on the answer arriving inside the call.
- The `harness(qtbot, tmp_path)` fixture defines `build(tools_found=True) -> Harness`, which constructs `Harness(window, session, ..., tmp_path, session_mod)` positionally, and ends with `return build`.

### `tests/ui/test_main_window.py`: tests that assume an instant answer

Each of these sets `h.prober.auto` and then asserts on the Session at once:

- `test_open_button_uses_the_file_dialog` (line 94);
- `test_relative_paths_are_resolved` (line 160);
- `test_external_open_loads_the_last_file_when_idle` (line 609, phase 4).

`test_drop_opens_only_the_first_file` (line 171) also sets `auto`, but it only asserts `h.prober.calls`. Tests that go through `h.load(...)` are fixed in one place, in the harness.

### Conventions

- **File format.** CRLF line endings and `from __future__ import annotations`. Line length is 100 (ruff).
- **Type aliases and annotations.** Use PEP 695 `type X = ...` aliases and generics. `src/clipper/core` is checked by pyright **strict**.
- **Docstrings.** One-line or short docstrings in the present tense, describing what the thing *is* or *does* (see `session.py`, `probe.py`). Comments are rare and explain why.
- **Tests.** They carry `@pytest.mark.req("<ID>", ...)` with IDs from `TEST_PLAN.md`: F4 is the probe, A9 is "probe never blocks the UI; probe errors include stderr", F18 is the timeline and keyframes. Keyframe tests also carry `@pytest.mark.phase(3)`.
- **Importing the module under test.** Unit tests import it with `require("<module>", phase=N)` from `tests.support.phase` (see the top of `tests/unit/test_session.py`).
- **Vocabulary** (`GLOSSARY.md`): **Source** is the video file being trimmed, **Session** is the in-memory state for one Source, and **Keyframe** keeps its capital in prose.

## Commands you will need

Run every command from the repo root (or the worktree root). `uv` is not available, so use the venv:

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `.venv/Scripts/python.exe -m ruff check .` | `All checks passed!` |
| Format | `.venv/Scripts/python.exe -m ruff format --check .` | `N files already formatted` |
| Types | `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | `0 errors` |
| Tests | `.venv/Scripts/python.exe -m pytest -q` | all pass (baseline: 481 passed, 5 skipped) |
| Self-test | `.venv/Scripts/python.exe -m clipper --self-test` | exit 0 |

If you see a `UnicodeEncodeError` (cp1250) in tool output, set `PYTHONIOENCODING=utf-8` for that command. Do not set `CLIPPER_FFMPEG_DIR`, because the default FFmpeg discovery works.

## Scope

**In scope** (the only files you may modify):
- `src/clipper/core/opening.py` (create)
- `src/clipper/ui/main_window.py`
- `tests/unit/test_opening.py` (create)
- `tests/unit/test_architecture.py` (only the `PURE` set)
- `tests/support/fakes.py` (only `FakeProber` and its import line)
- `tests/ui/conftest.py`
- `tests/ui/test_main_window.py`
- `TEST_PLAN.md` (§5.2 and §5.5 bullets, see Step 6)
- `REBUILD_PLAN.md` (one line in the module layout, see Step 6)
- `plans/README.md` (status row only)

**Out of scope** (do NOT touch, even though they look related):
- `src/clipper/core/ffmpeg/probe.py`: `KeyframeProber._generation` stays (Decision 5).
- `src/clipper/core/session.py`: `set_keyframes` keeps its source check (Decision 5).
- `src/clipper/ui/timeline.py`: `cancel_all` on a source change stays.
- `src/clipper/main.py`: the `MainWindow(...)` call doesn't change (Decision 6).
- The refusals in `_choose_source`, `open_external` and `dropEvent` (Decision 3).
- Any user-facing text or translation (`*.ts` / `.qm`). Every `self.tr(...)` string keeps its exact wording.

## Git workflow

- Branch: `chore/27-source-opener`.
- Do **not** commit, push or open a PR. The owner commits (GPG-signed) from commands the reviewer hands over. Leave the changes in the working tree.

## Steps

### Step 1: Create `src/clipper/core/opening.py`

Write the module in this shape. The names, the state types and the counter rules are load-bearing; small wording changes in docstrings are fine.

```python
"""Opening a Source: probe it, load it into the Session, then find its Keyframes.

Only the latest open counts. A probe answer for an earlier open, and Keyframes for a
Source that is no longer loaded, are dropped here. The probe and the scan answer later,
from the event loop.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from clipper.core.ffmpeg.probe import ProbeError
from clipper.core.session import Listener, MediaInfo, Session

log = logging.getLogger(__name__)

type Prober = Callable[[Path, Callable[[MediaInfo], None], Callable[[ProbeError], None]], None]
type Keyframer = Callable[
    [Path, Callable[[tuple[float, ...]], None], Callable[[ProbeError], None]], None
]


@dataclass(frozen=True)
class Reading:
    """``path`` is being probed. The Session still holds the previous Source, if any."""

    path: Path


@dataclass(frozen=True)
class Loaded:
    """``path`` is the Session's Source. Its Keyframes may still be on their way."""

    path: Path


@dataclass(frozen=True)
class Failed:
    """``path`` could not be probed. The Session still holds the previous Source, if any."""

    path: Path
    error: ProbeError


type OpenState = Reading | Loaded | Failed


class SourceOpener:
    """Opens Sources into ``session``. ``state`` is None until the first ``open``."""

    def __init__(
        self, session: Session, prober: Prober, keyframer: Keyframer | None = None
    ) -> None:
        self._session = session
        self._prober = prober
        self._keyframer = keyframer
        self._state: OpenState | None = None
        self._opening = 0  # bumped by every open(); only the latest probe answer counts
        self._loaded = 0  # the open whose Source the Session holds; only its Keyframes count
        self._listeners: list[Listener] = []

    @property
    def state(self) -> OpenState | None:
        return self._state

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Call ``listener()`` after every state change; returns an idempotent unsubscribe."""
        # same body as Session.subscribe

    def open(self, path: Path) -> None:
        """Probe ``path`` (already resolved) and load it into the Session if that works."""
        self._opening += 1
        ticket = self._opening

        def succeeded(media: MediaInfo) -> None:
            if ticket == self._opening:
                self._load(ticket, path, media)

        def failed(error: ProbeError) -> None:
            if ticket == self._opening:
                self._set_state(Failed(path, error))

        self._set_state(Reading(path))
        self._prober(path, succeeded, failed)

    def _load(self, ticket: int, path: Path, media: MediaInfo) -> None:
        self._loaded = ticket
        self._state = Loaded(path)  # set first: Session listeners must not see Reading
        self._session.load(path, media)
        self._notify()
        if media.keyframes is None and self._keyframer is not None:
            self._find_keyframes(self._keyframer, ticket, path)

    def _find_keyframes(self, keyframer: Keyframer, ticket: int, path: Path) -> None:
        def succeeded(keyframes: tuple[float, ...]) -> None:
            if ticket == self._loaded:
                self._session.set_keyframes(path, keyframes)

        def failed(error: ProbeError) -> None:
            log.warning("keyframe scan failed for %s: %s\n%s", path, error, error.stderr)

        keyframer(path, succeeded, failed)

    def _set_state(self, state: OpenState) -> None:
        self._state = state
        self._notify()

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()
```

**Why the order in `_load` matters.** `Session.load` notifies `MainWindow._refresh`, which asks whether a file is being read. The state must already be `Loaded`. The opener's own listeners are notified after the Session is loaded, so the window's `Loaded` handler sees the new Source. The keyframe scan starts last, which is also the order today.

`ProbeError` is imported at runtime from `clipper.core.ffmpeg.probe`. That module imports QtCore, but `opening.py` itself imports no Qt, and that is what the `PURE` rule checks.

**Verify**:
- `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe src/clipper/core/opening.py` → `0 errors`.
- `.venv/Scripts/python.exe -m ruff check src/clipper/core/opening.py` → `All checks passed!`

### Step 2: Write `tests/unit/test_opening.py`

Pure unit tests: a real `Session`, plus `FakeProber` / `FakeKeyframer` from `tests.support.fakes`, answered by hand with `succeed()` / `fail()` (manual mode, `auto` left `None`). They need no window and no event loop.

- Import the module with `opening = require("clipper.core.opening", phase=2)`, following the top of `tests/unit/test_session.py`.
- Copy that file's `media(duration, keyframes=None)` helper.
- Build `ProbeError` from `require("clipper.core.ffmpeg.probe", phase=2).ProbeError`.
- Use `tmp_path / "a.mp4"` style paths. The opener never touches the filesystem, so the files need not exist.

`FakeProber.succeed()` / `fail()` answer the **oldest** pending call first, which is what "a late answer for the previous file" needs.

Write these tests:

1. **`test_open_reads_then_loads`** (`req("F4", "A9")`).
   - Call `open(a)`. Then: `state == Reading(a)`, the listener ran once, `prober.calls == [a]`, `session.source is None`.
   - Call `prober.succeed(media(10))`. Then: `state == Loaded(a)`, `session.source == a`, `session.duration == 10`, the listener has run twice in total, and `keyframer.calls == [a]`.
2. **`test_the_session_sees_loaded_when_it_notifies`** (`req("A9")`). Subscribe to the Session a listener that records `opener.state`. After `open(a)` and `succeed`, the recorded value is `Loaded(a)`, never `Reading(a)`.
3. **`test_a_failed_probe_keeps_the_previous_source`** (`req("A9", "F12")`).
   - Load `a`, then call `open(b)` and `prober.fail(ProbeError("ffprobe failed", stderr="moov atom not found"))`.
   - Then: `state == Failed(b, error)` (compare `state.path` and `state.error is error`), and `session.source == a`.
4. **`test_a_late_probe_answer_for_a_previous_open_is_ignored`** (`req("A9")`).
   - Call `open(a)`, then `open(b)`, then `prober.succeed(media(10))`, which is a's answer.
   - Then: `state == Reading(b)`, `session.source is None`, and the listener didn't run for that answer.
   - Then `prober.succeed(media(20))`, which is b's answer. Now `state == Loaded(b)` and `session.duration == 20`.
5. **`test_a_late_probe_failure_for_a_previous_open_is_ignored`** (`req("A9")`). Call `open(a)`, `open(b)`, then `prober.fail(error)` for a. Then `state == Reading(b)`.
6. **`test_late_keyframes_for_a_previous_source_are_ignored`** (`phase(3)`, `req("F18", "A9")`).
   - Load `a`, then load `b`, so `keyframer.calls == [a, b]`.
   - Call `keyframer.succeed((0.0, 1.0))`, which is a's answer. Then `session.media.keyframes is None`.
   - Call `keyframer.succeed((0.0, 5.0))`. Then `session.media.keyframes == (0.0, 5.0)`.
7. **`test_keyframes_still_count_while_another_file_is_read_or_fails`** (`phase(3)`, `req("F18")`). This is Decision 4's fix.
   - Load `a`, then call `open(b)`, still Reading.
   - Call `keyframer.succeed((0.0, 2.0))`. Then `session.media.keyframes == (0.0, 2.0)` and `session.source == a`.
   - Call `prober.fail(error)` for b. The keyframes are still there.
8. **`test_no_scan_when_the_probe_has_keyframes`** (`phase(3)`, `req("F18")`). Answer with `media(10, keyframes=(0.0, 5.0))`. Then `keyframer.calls == []`.
9. **`test_without_a_keyframer_a_source_still_loads`** (`req("F4")`). `SourceOpener(session, prober)` without a keyframer still reaches `Loaded`.
10. **`test_a_failed_keyframe_scan_is_only_logged`** (`phase(3)`, `req("F18", "A9")`).
    - Use `caplog.at_level(logging.WARNING, logger="clipper.core.opening")`.
    - After `keyframer.fail(ProbeError("ffprobe failed", stderr="boom"))`: the state is still `Loaded(a)`, the listener didn't run again, and `"boom"` is in `caplog.text`.
11. **`test_unsubscribe_is_idempotent`** (`req("A9")`). After `unsubscribe()` twice, `open` doesn't call the listener.

Use a small helper `def loaded(opener, prober, path, duration=10.0)` that opens and answers, to keep the tests short.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_opening.py` → `11 passed`.

### Step 3: Add `opening.py` to the `PURE` set

In `tests/unit/test_architecture.py`, add `"clipper/core/opening.py",` to the `PURE` set, keeping the entries in the same style.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/unit/test_architecture.py` → all pass.

### Step 4: Switch `MainWindow` to the opener

In `src/clipper/ui/main_window.py`:

1. **Imports.** Add `from clipper.core.opening import Failed, Keyframer, Loaded, Prober, Reading, SourceOpener`, in ruff's import order (`ruff check --fix` may sort it, but sorting is the only autofix you may accept). Delete the `Prober = ...` and `Keyframer = ...` aliases at lines 96–99.
2. **Constructor.**
   - Delete `self.prober = prober`, `self.keyframer = keyframer`, `self._probe_token = 0` and `self._probing = False`.
   - Add `self.opener = SourceOpener(session, prober, keyframer)` where `self.prober` was.
   - Next to `session.subscribe(self._refresh)` (line 164), add `self.opener.subscribe(self._on_open_changed)`.
   - The keyword parameters `prober: Prober` and `keyframer: Keyframer | None = None` stay as they are. They now refer to the imported aliases.
3. **`open_file`.** Keep the docstring, the `resolve()` and the "file does not exist" check exactly as they are. Replace everything after the check with `self.opener.open(path)`. Delete `_find_keyframes` entirely.
4. **New `_on_open_changed`.** Add this method right after `open_file`. The texts are byte-for-byte today's texts:

   ```python
       def _on_open_changed(self) -> None:
           match self.opener.state:
               case Reading(path):
                   self.status.setText(self.tr("Reading {name}…").format(name=path.name))
               case Loaded(path):
                   self._set_saved_output(None)
                   self.player.load(path)
                   self.preview.setCurrentIndex(1)
                   self.status.setText(self.tr("Loaded {name}.").format(name=path.name))
               case Failed(path, error):
                   self.status.setText(self.tr("Could not read {name}.").format(name=path.name))
                   self.dialogs.error(
                       self.tr("Cannot open the video"),
                       self.tr(
                           "FFprobe could not read “{name}”. It may be damaged or not a video."
                       ).format(name=path.name),
                       error.stderr or str(error),
                   )
               case None:
                   return
           self._refresh()
   ```

5. **`start_cut` (line 732).** Replace `or self._probing` with `or isinstance(self.opener.state, Reading)`.
6. **`_blocking_reason` (line 893).** Replace `if self._probing:` with `if isinstance(self.opener.state, Reading):`.
7. **Unused imports.** Remove any imports that ruff now reports as unused (`F401`). This is likely `MediaInfo` or `ProbeError`; check each one with grep before deleting it.

The translation sources don't change, because every `self.tr` string keeps its exact text and stays in `MainWindow`. pyside6-lupdate keys strings by context and text, and the context is still `MainWindow`.

**Verify**:
- `git grep -n "_probe_token\|_probing\|_find_keyframes\|self\.prober\|self\.keyframer" -- src` → no output.
- `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → `0 errors`.

At this point the UI tests still pass, because `FakeProber` still answers inside the call:

- `.venv/Scripts/python.exe -m pytest -q tests/ui` → all pass.

If they don't, STOP: the window's behaviour changed.

### Step 5: Make `FakeProber` answer from the event loop, and let the harness wait

**5a. `tests/support/fakes.py`.**
- Change the import to `from PySide6.QtCore import QObject, QTimer, Signal`.
- Rewrite `FakeProber`. The manual mode is unchanged. `auto` now answers later, from the event loop, never inside the call:

```python
class FakeProber:
    """Callable with the prober signature ``(path, on_success, on_failure) -> None``.

    Like the real prober it never answers inside the call. With ``auto`` set it answers
    from the event loop; otherwise the test answers later with ``succeed()`` or ``fail()``.
    """

    def __init__(self, auto: Any = None) -> None:
        self.auto = auto
        self.calls: list[Path] = []
        self._pending: list[tuple[Callable[[Any], None], Callable[[Any], None]]] = []
        self._scheduled = 0

    def __call__(
        self, path: Path, on_success: Callable[[Any], None], on_failure: Callable[[Any], None]
    ) -> None:
        self.calls.append(Path(path))
        if self.auto is None:
            self._pending.append((on_success, on_failure))
            return
        answer = self.auto
        self._scheduled += 1

        def deliver() -> None:
            self._scheduled -= 1
            on_success(answer)

        QTimer.singleShot(0, deliver)

    @property
    def answering(self) -> bool:
        """An automatic answer is scheduled and has not been delivered yet."""
        return self._scheduled > 0

    def succeed(self, media: Any) -> None:
        on_success, _ = self._pending.pop(0)
        on_success(media)

    def fail(self, error: Any) -> None:
        _, on_failure = self._pending.pop(0)
        on_failure(error)
```

`FakeKeyframer` stays a subclass with its docstring. UI tests never set its `auto`.

**5b. `tests/ui/conftest.py`.**
- Add a last field to `Harness`: `qtbot: Any = field(default=None, repr=False)`.
- Add a method to `Harness`:

  ```python
      def settle(self) -> None:
          """Wait until every automatic probe answer has been delivered."""
          self.qtbot.waitUntil(lambda: not self.prober.answering)
  ```

- In `Harness.load`, call `self.settle()` after `self.window.open_file(path)` and before `return path`. Update its docstring to "Open a file through the window and wait for the probe's answer."
- In the `harness` fixture:
  - keep a list `built: list[Harness] = []`;
  - construct the harness with `qtbot=qtbot` as a keyword (the other arguments stay positional) and append it to `built`;
  - replace `return build` with:

  ```python
      yield build
      for h in built:  # deliver answers still scheduled while the window is alive
          h.settle()
  ```

**5c. `tests/ui/test_main_window.py`.** Each of the three tests named in "Current state" needs one wait:

- **`test_open_button_uses_the_file_dialog`.** After `click(...)`, add `assert h.session.source is None  # the answer comes from the event loop`, then `h.settle()`, before the existing asserts.
- **`test_relative_paths_are_resolved`.** Add `h.settle()` after `h.window.open_file(Path("rel.mp4"))`.
- **`test_external_open_loads_the_last_file_when_idle`.** Add `h.settle()` after `open_external(...)`.

**Verify**: `.venv/Scripts/python.exe -m pytest -q tests/ui` → all pass.

If some other UI test fails, look at the cause first:

- **An assert that ran before the answer arrived.** Add `h.settle()` after that test's open, and record the test name in your report.
- **Anything else.** STOP.

### Step 6: A UI test for a late probe answer, then the docs

**6a.** Add a test to `tests/ui/test_main_window.py`, after `test_probe_failure_shows_stderr_and_keeps_previous_file`:

```python
@pytest.mark.req("A9")
def test_a_late_probe_answer_for_a_previous_file_is_ignored(harness) -> None:
    h = harness()
    first, second = h.make_source("first.mp4"), h.make_source("second.mp4")
    h.window.open_file(first)
    h.window.open_file(second)
    h.prober.succeed(h.media(10))  # first's answer, after second was opened
    assert h.session.source is None
    assert h.player.loaded == []
    assert not h.child("cutButton").isEnabled()  # still reading second
    h.prober.succeed(h.media(20))
    assert h.session.source == second
    assert h.player.loaded == [second]
```

**6b. `TEST_PLAN.md`.**
- **§5.2.** After the `set_keyframes` bullet (the last bullet of §5.2, just before `### 5.3`), add one top-level bullet:

  `- **`opening.SourceOpener(session, prober, keyframer=None)`** (pure): `open(path)` probes and loads into the Session; `state` is `Reading(path)`, `Loaded(path)` or `Failed(path, error)` (None before the first open), and `subscribe(cb) -> unsubscribe` reports each change. Only the latest open's probe answer counts, and only the loaded Source's Keyframes are attached; a failed keyframe scan is only logged.`

- **§5.5**, in the `keyframer` bullet. Replace "the answer goes to `Session.set_keyframes`" with "`MainWindow` hands it, with `prober`, to a `SourceOpener`, which attaches the answer to the Session".

**6c. `REBUILD_PLAN.md`.** In the module layout block (around line 75), add this line right after the `session.py` line, aligned with its neighbours:

`    opening.py            SourceOpener: probe → Session.load → keyframes; drops stale answers (pure)`

**Verify**:
- `.venv/Scripts/python.exe -m pytest -q tests/ui/test_main_window.py tests/test_traceability.py` → all pass.
- `git grep -n "_probe_token" -- src` → no output.

### Step 7: The full gate

Run all five commands from "Commands you will need".

**Verify**:
- ruff: clean.
- format: clean. If not, run `.venv/Scripts/python.exe -m ruff format <only the in-scope files>` and re-check.
- pyright: `0 errors`.
- pytest: all pass, with 12 more passed tests than the baseline (481 → 493): 11 in `test_opening.py` and 1 in `test_main_window.py`. The skipped count is unchanged (5).
- self-test: exit 0.

Then run the UI and opener tests five times in a row, to catch timing flakes from the asynchronous fake:

`for i in 1 2 3 4 5; do .venv/Scripts/python.exe -m pytest -q tests/ui tests/unit/test_opening.py || break; done`

**Verify**: every run passes.

## Test plan

- **New `tests/unit/test_opening.py`** (11 tests, Step 2). It covers:
  - the state sequence;
  - the order seen by Session listeners;
  - failure keeping the previous Source;
  - a late probe success and a late probe failure for an earlier open, both ignored;
  - late Keyframes for a previous Source, ignored;
  - Keyframes for the still-loaded Source while another file is read or fails (Decision 4);
  - no scan when the probe already has Keyframes;
  - no keyframer;
  - a failed scan is only logged;
  - unsubscribe.

  Use `tests/unit/test_session.py` as the structural pattern.
- **New UI test `test_a_late_probe_answer_for_a_previous_file_is_ignored`** (Step 6a). Model it on `test_probe_is_asynchronous_and_status_says_so`.
- **Existing tests.** `test_late_keyframes_of_a_previous_file_are_ignored` and every other keyframe UI test must pass unchanged. `tests/integration/test_prober.py` and `tests/unit/test_session.py` are not touched.

## Done criteria

ALL must hold:

- [ ] `.venv/Scripts/python.exe -m ruff check .` → `All checks passed!`
- [ ] `.venv/Scripts/python.exe -m ruff format --check .` → no file would be reformatted
- [ ] `.venv/Scripts/python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → `0 errors`
- [ ] `.venv/Scripts/python.exe -m pytest -q` → 493 passed, 5 skipped (or baseline + 12 if the baseline differs)
- [ ] `.venv/Scripts/python.exe -m clipper --self-test` → exit 0
- [ ] `git grep -n "_probe_token\|_probing\|_find_keyframes" -- src` → no output
- [ ] `git grep -n "PySide6" -- src/clipper/core/opening.py` → no output
- [ ] `git diff --stat -- src/clipper/core/ffmpeg src/clipper/core/session.py src/clipper/ui/timeline.py src/clipper/main.py` → no output
- [ ] `git diff -- src/clipper/ui/main_window.py | grep '^[-+].*self.tr("'` → every `self.tr("...")` string that appears on a `-` line appears identically on a `+` line (moved, not changed)
- [ ] `git status` lists only in-scope files
- [ ] the five-run loop of Step 7 passed every time

## STOP conditions

Stop and report back (do not improvise) if:

- The excerpts in "Current state" don't match the live code. In particular, check `open_file`, `_find_keyframes`, the two `_probing` reads and `FakeProber`.
- **The UI tests fail after Step 4**, while `FakeProber` is still synchronous. That means the window's behaviour changed.
- **More than three further UI tests need `h.settle()` in Step 5.** That would mean the async fake changes more than this plan expects.
- **A UI test fails with `RuntimeError: Internal C++ object ... already deleted`, or with an exception raised from a `QTimer` callback.** That means an automatic answer was delivered after a window was destroyed.
- **Pyright strict rejects the `match` on `OpenState`, or the `type` aliases used as annotations in `main_window.py`,** in a way that needs a cast or `# type: ignore`.
- Any out-of-scope file needs a change, including `main.py`, `probe.py`, `session.py` or `timeline.py`.
- A step's verification fails twice after a reasonable fix attempt.

## Maintenance notes

- **The opener is now the only place that decides whether an answer is stale.** The two guards that remain outside it each belong to their own module's contract:
  - `KeyframeProber._generation`: a new request cancels the previous scan;
  - `Session.set_keyframes`: keyframes only for the loaded Source.

  If a future change removes either one, the opener's tests still cover the open flow. But `KeyframeProber` would then run two scans at once, and `Session` would accept keyframes from any caller.
- **The opener doesn't cancel a running keyframe scan when a new open starts.** The next `keyframer(...)` call cancels it, and that is the real `KeyframeProber`'s contract. If a future keyframer can't cancel, add a `cancel` to the `Keyframer` seam rather than a second guard.
- **New open-time behaviour belongs in `SourceOpener` (domain) or `_on_open_changed` (rendering),** not in `open_file`. Examples are a recent-files list, or reopening a Source after it changed on disk.
- **In review, check that the opener's own listeners are notified after `Session.load` and before the keyframe scan.** Also check that `_on_open_changed` renders exactly what the old closures did.
- **Deferred:** the `open_external` / `dropEvent` / `_choose_source` refusals each have their own message (owner decision). Unifying them is a separate, user-visible change.
