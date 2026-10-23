# Plan 007: Unhandled exceptions show at most one dialog at a time

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ede318b..HEAD -- src/clipper/main.py src/clipper/platform/logs.py TEST_PLAN.md`
> If an in-scope file changed, compare the excerpts below with the live code.
> A mismatch is a STOP condition.

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: bug (robustness)
- **Planned at**: commit `ede318b`, 2026-10-23

## Why this matters

The GUI installs a `sys.excepthook` that logs the traceback and then runs a **modal** `QMessageBox.exec()`. That call starts a nested event loop. If the bug is in a slot that fires often, every new exception opens another modal on top of the previous one:
- `positionChanged` fires about every 50 ms during playback;
- `paintEvent` fires on every repaint.

The user ends up with a stack of identical dialogs they can't get out of, and the app is effectively frozen.

After this plan:
- every exception is still logged;
- only one dialog is shown at a time;
- exceptions raised while that dialog is open are only logged and counted.

## Current state

- **`src/clipper/main.py`**, inside `run_gui` (lines 127–137):
  ```python
  def excepthook(
      kind: type[BaseException], value: BaseException, tb: TracebackType | None
  ) -> None:
      details = "".join(traceback.format_exception(kind, value, tb))
      log.error("unhandled exception\n%s", details)
      box = QMessageBox(QMessageBox.Icon.Critical, APP_NAME, str(value) or kind.__name__)
      box.setInformativeText(f"Details were written to {log_file}." if log_file else "")
      box.setDetailedText(details)
      box.exec()

  sys.excepthook = excepthook
  ```
  `log = logging.getLogger("clipper")` is defined at module level in main.py. `run_gui` is a closure-heavy wiring function with no tests, which is why the logic moves into a testable class.
- **`src/clipper/platform/logs.py`:** pure (no Qt), 26 lines. It holds `setup_logging(log_dir) -> Path | None`. This is where the new pure class goes.
- **Architecture rule:** `tests/unit/test_architecture.py` enforces "pure core, QProcess only, no threads, layering". `platform/logs.py` must stay Qt-free, so the dialog is injected as a callable.
- **TEST_PLAN.md:**
  - §6 is the requirement catalogue; each row is `| ID | Requirement | Source | Phase | auto/manual |`. The last N row is `N3`.
  - §8 says: "New behaviour: add the requirement to §6, then add a test that cites it with `@pytest.mark.req`."
  - `tests/test_traceability.py` checks that every `auto` row has a test and that every cited ID exists.
- **Unit test exemplar:** any file in `tests/unit/`, e.g. `tests/unit/test_paths.py`. It imports the module under test via `require("clipper.platform.<module>", phase=N)` from `tests.support.phase`.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Lint | `uv run ruff check . && uv run ruff format --check .` | exit 0 |
| Types | `uv run pyright` | `0 errors` |
| New tests | `uv run pytest tests/unit/test_logs.py -q` | all pass |
| Traceability | `uv run pytest tests/test_traceability.py -q` | all pass |
| Full | `uv run pytest -q` | all pass |

## Scope

**In scope:**
- `src/clipper/platform/logs.py`
- `src/clipper/main.py` (only the `excepthook` block)
- `tests/unit/test_logs.py` (create)
- `TEST_PLAN.md` (§6 new row)

**Out of scope:**
- Translating the dialog text: main.py strings are not scanned by `scripts/translations.py`, and this plan keeps the current English-only wording.
- Crash reporting or telemetry.
- Changing the log format.

## Git workflow

- Current branch. **Do NOT commit or push.** The owner commits (GPG-signed).

## Steps

### Step 1: A pure, re-entrancy-safe reporter

Add the following to `src/clipper/platform/logs.py`, with imports `traceback`, `from collections.abc import Callable` and `from types import TracebackType`:
```python
log = logging.getLogger("clipper")

ShowError = Callable[[str, str], None]  # (message, details) -> shows a modal dialog


class ErrorReporter:
    """A ``sys.excepthook``: logs every unhandled exception and shows one dialog at a time.

    Exceptions raised while the dialog is open (its nested event loop keeps slots
    running) are logged and counted, never stacked into more dialogs.
    """

    def __init__(self, show: ShowError) -> None:
        self._show = show
        self._showing = False
        self.suppressed = 0

    def __call__(
        self, kind: type[BaseException], value: BaseException, tb: TracebackType | None
    ) -> None:
        details = "".join(traceback.format_exception(kind, value, tb))
        log.error("unhandled exception\n%s", details)
        if self._showing:
            self.suppressed += 1
            return
        self._showing = True
        try:
            self._show(str(value) or kind.__name__, details)
        finally:
            self._showing = False
```

**Verify**: `uv run pyright` → `0 errors`.

### Step 2: Use it in `run_gui`

1. Replace the `excepthook` closure in `main.py` with:
   ```python
   def show_error(message: str, details: str) -> None:
       box = QMessageBox(QMessageBox.Icon.Critical, APP_NAME, message)
       box.setInformativeText(f"Details were written to {log_file}." if log_file else "")
       box.setDetailedText(details)
       box.exec()

   sys.excepthook = ErrorReporter(show_error)
   ```
2. Import `ErrorReporter` next to the existing `from clipper.platform.logs import setup_logging`.
3. Remove the imports that are now unused (`traceback`, `TracebackType`), unless ruff says they are still used.

**Verify**: `uv run ruff check .` → exit 0; `uv run python -m clipper --self-test` → `self-test OK`.

### Step 3: Requirement and tests

1. Add a row to the TEST_PLAN §6 table, right after `N3`:

   `| N4 | Unhandled exceptions are logged; at most one error dialog is open at a time | RP §5 | 2 | auto |`

2. Create `tests/unit/test_logs.py` with `pytestmark = [pytest.mark.phase(2)]` and `logs = require("clipper.platform.logs", phase=2)`. Add these tests, each `@pytest.mark.req("N4")`:
   - **`test_reporter_logs_and_shows`:**
     - The fake `show` appends `(message, details)` to a list.
     - Call `reporter(ValueError, ValueError("boom"), None)`.
     - One show call, with message `"boom"`.
     - `"ValueError: boom"` is in `caplog.text`. Use pytest's `caplog` fixture at level ERROR.
   - **`test_exceptions_during_the_dialog_are_not_stacked`:**
     - The fake `show` calls the reporter again with `RuntimeError("again")` before returning, to simulate the nested event loop.
     - Exactly one show call; `reporter.suppressed == 1`.
     - Both messages appear in `caplog.text`.
   - **`test_reporter_shows_again_after_the_dialog_closes`:**
     - Two sequential calls → two show calls; `suppressed == 0`.
   - **`test_empty_message_falls_back_to_the_type_name`:**
     - `KeyError()` → the message is `"KeyError"`.

**Verify**: `uv run pytest tests/unit/test_logs.py tests/test_traceability.py -q` → all pass.

## Done criteria

- [ ] ruff (check and format) exits 0; `uv run pyright` reports `0 errors`
- [ ] `uv run pytest -q` exits 0, with 4 new tests passing and traceability passing
- [ ] `grep -n "def excepthook" src/clipper/main.py` returns nothing
- [ ] `uv run python -m clipper --self-test` ends with `self-test OK`
- [ ] Only in-scope files changed, plus `plans/README.md`

## STOP conditions

- `tests/unit/test_architecture.py` fails because `platform/logs.py` imports something forbidden. It must stay Qt-free.
- The traceability test rejects the new `N4` row format. Compare it with the `N3` row and report it; don't edit the traceability test.

## Maintenance notes

- If Phase 5 adds a "report a problem" action, it should read the log file. The dialog stays minimal.
- Reviewer: check that `_showing` is reset in `finally`, so an exception inside `show` itself can't disable future dialogs.
