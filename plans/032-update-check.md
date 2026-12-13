# Plan 032: The app tells the user when a newer version is out, and Help → Check for updates asks on demand

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Do not commit or push.** The repository owner makes GPG-signed commits personally.
>
> **Drift check (run first)**: `git diff --stat 1912bec..HEAD -- src/clipper/__init__.py src/clipper/main.py src/clipper/selftest.py src/clipper/platform/settings.py src/clipper/ui/main_window.py src/clipper/ui/settings_dialog.py src/clipper/i18n tests/unit/test_architecture.py tests/unit/test_settings_store.py tests/ui/test_settings_dialog.py tests/ui/test_main_window.py tests/support/fakes.py TEST_PLAN.md docs/release-checklist.md .github/workflows/release.yml site/src/content/faq`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P2
- **Effort**: M
- **Risk**: MED (the first network access in the app; a public privacy statement changes)
- **Depends on**: none
- **Category**: direction
- **Planned at**: commit `1912bec`, 2026-12-13
- **Issue**: #47

## Why this matters

Clipper Pro has no way to tell an installed copy that a new version exists, so users stay on old versions unless they visit the website. After this plan, once a day at start-up the app asks GitHub for the number of the latest release. If it is newer than the running version, a small non-modal bar at the top of the window says so and offers **Download**, **Skip this version** and **Later**. **Help → Check for updates…** asks on demand and always answers in a dialog. **Nothing is downloaded or installed**: Download opens the release page in the browser, and the user decides. The automatic check is **on by default** and can be turned off in Settings (the owner's decision, 2026-12-13). The manual check works even when the automatic one is off, because clicking it is consent.

## Owner's decisions (2026-12-13) — do not revisit

- Notify only. No automatic download or install, ever.
- The automatic check is **on by default**; Settings has a check box to turn it off. There is no first-run question.
- **Help → Check for updates…** always works, whatever the setting.
- The website FAQ says the app doesn't need the internet to work, except for this optional check.
- **Not in this plan:** an installer page or task for the setting (it would cover only the Windows installer, not the ZIP or the AppImage, and the installer would have to write the app's settings file). It can be a separate issue later.

## Design (decided while planning)

| Piece | File | Role |
|---|---|---|
| Version and release logic | `src/clipper/core/updates.py` (new, **pure**) | `Version`, `parse_version`, `Release`, `parse_latest_release`, `is_due`, `newer_release` and the URLs. No Qt, no I/O. |
| The one network request | `src/clipper/platform/release_feed.py` (new) | `ReleaseFeed(QObject)`: one `GET` to GitHub's `releases/latest` through `QNetworkAccessManager`; the answer is a `Release` or `None`. |
| Stored state | `src/clipper/platform/settings.py` | `update_check` (default `True`), `last_update_check`, `skipped_version`. |
| The bar | `src/clipper/ui/update_notice.py` (new) | `UpdateNotice(QFrame)`, hidden until `show_release(version)`. |
| The behaviour | `src/clipper/ui/updates.py` (new) | `UpdateChecker(QObject)` (automatic + manual check, Download, Skip) and `QtUpdateDialogs` (the manual check's message boxes). |
| Wiring | `src/clipper/main.py`, `src/clipper/ui/main_window.py`, `src/clipper/ui/settings_dialog.py` | The Help action, the bar's place in the window, the Settings check box, the timer. |

Rules that shaped it:
- **No threads (ADR 0004).** `urllib` would block the UI or need a thread, and `tests/unit/test_architecture.py` forbids `threading`, `concurrent` and `subprocess`. `QNetworkAccessManager` is asynchronous and reports through signals on the UI thread.
- **Layering (`test_architecture.py`).** `core/` may import only `PySide6.QtCore`, so the network code lives in `platform/` (which already imports `PySide6.QtNetwork` in `single_instance.py`). `platform/` must not import `clipper.ui`.
- **Translations are only extracted from `src/clipper/ui/`** (`scripts/translations.py` scans `ui/*.py`), so every user-facing string lives in `ui/`. Core and platform hold no user-facing text.
- **The URL the user is sent to is built by us**, never taken from GitHub's JSON: `https://github.com/Sygnator/clipper-pro/releases/tag/<tag>`, where `<tag>` has matched a strict version pattern.
- **Request contents:** `User-Agent: ClipperPro` (GitHub rejects requests without one; it carries no version or system details) and `Accept: application/vnd.github+json`. Nothing else is sent. GitHub sees the IP address.
- **When:** 5 s after the window is shown, and only if the last *successful* check was 24 h ago or more (or never, or the clock went back). A failed check isn't recorded, so the next start tries again. GitHub's anonymous limit is 60 requests per hour per IP, far above this.
- **Silent failures:** the automatic check never shows a dialog. Errors and the 5 s timeout are logged at INFO and ignored.
- **Skip this version** stores that version; the automatic check doesn't offer it again, but a newer one is offered. The manual check ignores the skip.
- **Pre-releases:** GitHub's `releases/latest` never returns a pre-release or draft; `parse_latest_release` also rejects `"prerelease": true` / `"draft": true` defensively. A user running a beta (`1.3.0b1`) is offered the final `1.3.0`.
- **Proxy:** `QNetworkProxyFactory.setUseSystemConfiguration(True)` in `main.py`, so the request uses the system proxy like a browser does.
- **TLS in the built app:** the Windows build already bundles Qt's `tls` plugins (`dist/ClipperPro/PySide6/qt-plugins/tls/qschannelbackend.dll` exists in the 1.1.0 build, because `single_instance.py` already pulls in QtNetwork). On Linux, Qt's OpenSSL backend loads the system `libssl.so.3` at run time. `--self-test` gets a TLS check so both release builds prove HTTPS works.

## Current state

- `src/clipper/__init__.py` — `__version__` comes from the installed metadata (`importlib.metadata.version("clipper-pro")`), then a `VERSION` file next to the package in the built app, else `"0+unknown"`. Versions follow PEP 440: `1.2.0`, `1.1.0b2`. Release tags are `v1.2.0`, `v1.1.0-beta.2`.
- `src/clipper/platform/settings.py` — `AppSettings`, a QSettings INI store. Booleans are stored as `"true"`/`"false"` strings; the `thumbnails` property is the exemplar (lines 61–71):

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

      def sync(self) -> None:
          """Write the file now. Raises OSError if it can't be written (a read-only folder)."""
  ```

- `src/clipper/ui/main_window.py`
  - lines 77–87, the window's stylesheet:
    ```python
    def window_style(tokens: ThemeTokens) -> str:
        t = tokens
        return f"""
    QLineEdit[invalid="true"] {{ border: 1px solid {t.error}; background: {t.error_bg}; }}
    #ffmpegMissingBanner {{ background: {t.banner_bg}; color: {t.banner_fg};
                           border: 1px solid {t.banner_border}; border-radius: 4px; padding: 8px; }}
    #dropHint {{ border: 2px dashed palette(mid); border-radius: 8px; color: palette(placeholder-text);
                font-size: 15px; }}
    #problemLabel {{ color: {t.error}; }}
    #mediaInfoLabel, #effectiveStartLabel {{ color: palette(placeholder-text); }}
    """
    ```
  - lines 133–138, the signals main.py listens to:
    ```python
    class MainWindow(QMainWindow):
        # Menu requests the window can't serve itself; main.py owns settings and the app.
        settings_requested = Signal()
        about_requested = Signal()
        log_folder_requested = Signal()
        show_in_folder_requested = Signal(object)  # (path: Path) the saved clip
    ```
  - lines 187–192, the FFmpeg banner at the top of `_build`:
    ```python
            self.banner = named(QLabel(), "ffmpegMissingBanner")
            self.banner.setWordWrap(True)
            self.banner.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.banner.setText(self._ffmpeg_problem())
            self.banner.setVisible(self.tools is None)
            root.addWidget(self.banner)
    ```
  - lines 458–464 and 486, the Help menu:
    ```python
            log_action = action(
                self.tr("Open the &log folder"), "logFolderAction", self.log_folder_requested.emit
            )
            about_action = action(
                self.tr("&About Clipper Pro"), "aboutAction", self.about_requested.emit
            )
    ...
                menu(self.tr("&Help"), self.shortcuts_action, None, log_action, about_action),
    ```
- `src/clipper/ui/settings_dialog.py` — lines 99–108 (the thumbnails check and the form) and 150–153 (`accept`):
  ```python
          self.thumbnails_check = QCheckBox(self.tr("Show thumbnails on the timeline"))
          self.thumbnails_check.setObjectName("thumbnailsCheck")
          self.thumbnails_check.setToolTip(self.tr("They can take a long time to load on 4K videos."))
          self.thumbnails_check.setChecked(settings.thumbnails)

          form = QFormLayout()
          form.addRow(self.tr("Language:"), self.language_combo)
          form.addRow(self.tr("Theme:"), self.theme_combo)
          form.addRow(self.tr("Default cut mode:"), self.mode_combo)
          form.addRow(self.thumbnails_check)
  ...
          mode, thumbnails = self.mode_combo.currentData(), self.thumbnails_check.isChecked()
          restart = language != s.language or thumbnails != s.thumbnails
          theme_changed, mode_changed = theme != s.theme, mode is not s.default_mode
          s.language, s.theme, s.default_mode, s.thumbnails = language, theme, mode, thumbnails
  ```
- `src/clipper/main.py` — `run_gui` wires everything. Line 278 `window.about_requested.connect(open_about)`; line 300 `QTimer.singleShot(10_000, prune_caches)  # pyright: ignore[reportUnknownMemberType]`. Imports inside `run_gui` are local (lines 140–170); module constants sit at the top (`THUMBNAIL_CACHE_BYTES`, `FORWARD_TIMEOUT_MS`).
- `src/clipper/selftest.py` — `run()` (lines 35–57) calls `_check(tools, work, report)` then `_check_library_isolation(tools, report)` (line 49) inside `try … except SelfTestFailure`. Each check reports a line such as `library isolation: OK, …`.
- `src/clipper/ui/apply_settings.py:41` — the exemplar for translated text outside a `QObject`: `QCoreApplication.translate("Settings", "Restart Clipper Pro now to apply the changes?")`. **lupdate only extracts string literals passed directly to `self.tr(...)` or `QCoreApplication.translate("<context>", "...")`.** A helper like `_tr(text)` would not be extracted.
- `tests/unit/test_architecture.py:15-21` — the `PURE` set (modules that may not import Qt).
- `tests/support/fakes.py` — fakes for every seam; each records what it was asked (`FakeProber`, `FakeDialogs`).
- `tests/ui/test_settings_dialog.py` — the `make` fixture and `child(widget, name)` helper are the pattern for dialog tests. `tests/unit/test_settings_store.py` is the pattern for the store.
- Tests import modules through `require("<module>", phase=N)` from `tests/support/phase.py`; the suite runs phase `"6"` (`pyproject.toml`). Use `phase=6` for every new module.
- Every test carries `@pytest.mark.req("<ID>")`, and `tests/test_traceability.py` fails if an `auto` requirement in `TEST_PLAN.md` §6 has no test, or a test names an ID that isn't in the catalogue.
- `pyproject.toml`: ruff line length 100; pyright is **strict for `src/clipper/core`**.
- Website FAQ, `site/src/content/faq/en/network.md` (and `pl/network.md`, the same in Polish):
  ```markdown
  ---
  question: "Does Clipper Pro need the internet to work?"
  order: 3
  open: false
  ---
  No. It works entirely on your computer and sends nothing: there is no telemetry, no account and no update check. The app reads your video and writes the clip to your disk, and FFmpeg runs on your computer. Links in the About window open in your browser only when you click them.
  ```
- ADRs live in `docs/adr/NNNN-slug.md` (last: `0009-linux-appimage.md`). Format, from `0008-portable-mode-marker.md`: a `#` title that states the decision, one paragraph of decision and reasons, then `## Considered options` with bullets.
- `.github/workflows/release.yml:144-150` — the AppImage is checked in `debian:12` and `archlinux:latest` containers with a fixed package list, then `scripts/check_appimage_libraries.sh` runs `--self-test` inside them.

## Commands you will need

`uv` isn't installed on the owner's machine; run everything through the venv (Windows paths):

| Purpose | Command | Expected on success |
|---|---|---|
| Lint | `.venv\Scripts\python.exe -m ruff check .` | `All checks passed!` |
| Format | `.venv\Scripts\python.exe -m ruff format --check .` | exit 0 |
| Types | `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | `0 errors` |
| Tests | `.venv\Scripts\python.exe -m pytest -q` | all pass (skips allowed) |
| One file | `.venv\Scripts\python.exe -m pytest -q tests/unit/test_updates.py` | all pass |
| Self-test | `.venv\Scripts\python.exe -m clipper --self-test` | last line `self-test OK` |
| Translations | `.venv\Scripts\python.exe scripts/translations.py update` then `… build` | exit 0 |
| Site | `cd site && npm ci && npm run check && npm run build && npm test` | exit 0 each |

Record the baseline first: `.venv\Scripts\python.exe -m pytest -q` → note the passed/skipped counts.

## Scope

**In scope** (the only files you should modify or create):
- `src/clipper/core/updates.py` (create)
- `src/clipper/platform/release_feed.py` (create)
- `src/clipper/platform/settings.py`
- `src/clipper/ui/update_notice.py` (create)
- `src/clipper/ui/updates.py` (create)
- `src/clipper/ui/main_window.py`
- `src/clipper/ui/settings_dialog.py`
- `src/clipper/main.py`
- `src/clipper/selftest.py`
- `src/clipper/i18n/clipper_pl.ts`, `src/clipper/i18n/clipper_en.ts` (through `scripts/translations.py update`, then filled in)
- `tests/unit/test_updates.py` (create), `tests/integration/test_release_feed.py` (create), `tests/ui/test_updates.py` (create)
- `tests/unit/test_architecture.py` (add one line to `PURE`)
- `tests/unit/test_settings_store.py`, `tests/ui/test_settings_dialog.py`, `tests/ui/test_main_window.py`, `tests/integration/test_self_test_cli.py` (add tests)
- `tests/support/fakes.py` (add `FakeReleaseFeed`, `FakeUpdateDialogs`)
- `TEST_PLAN.md` (§5 contracts, §6 row F29)
- `docs/adr/0010-update-check.md` (create)
- `docs/release-checklist.md`
- `.github/workflows/release.yml` (two package lists only)
- `site/src/content/faq/en/network.md`, `site/src/content/faq/pl/network.md`
- `plans/README.md` (status row)

**Out of scope** (do NOT touch, even though they look related):
- `packaging/` and the Inno Setup script — no installer option (owner's decision).
- `src/clipper/ui/about_dialog.py` — About doesn't get an update button; Help has the action.
- `README.md` — "no telemetry" stays true; an update check is not telemetry.
- `scripts/build_common.py`, `scripts/build_windows.py`, `scripts/build_linux.py` — the TLS plugins are already bundled. If the self-test's TLS check fails on a built app, that's a STOP, not a build-script fix.
- `scripts/check_appimage_libraries.sh` — unchanged; only the containers' package lists change.
- `AppSettings.thumbnails` and every other existing setting.
- `docs/releases/` — release notes are written at release time.

## Git workflow

- Branch: `feature/47-update-check` (already created from `master` at `1912bec`).
- Do NOT commit or push. The owner commits (GPG-signed). Commit messages in this repo are plain imperative sentences, e.g. `Ignore TypeScript major updates in Dependabot until Astro supports 7`.

## Steps

### Step 1: The pure version logic, `core/updates.py`

Create `src/clipper/core/updates.py`:

```python
"""Is there a newer Clipper Pro release? (issue #47, ADR 0010)

Pure: no Qt and no I/O. ``clipper.platform.release_feed`` fetches GitHub's answer, and
``clipper.ui.updates`` decides what the user sees.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import cast

RELEASES_URL = "https://github.com/Sygnator/clipper-pro/releases"
LATEST_RELEASE_API = "https://api.github.com/repos/Sygnator/clipper-pro/releases/latest"
CHECK_INTERVAL_S = 24 * 60 * 60

# "1.3.0", "v1.3.0", the app's PEP 440 "1.1.0b2" and the tags' "v1.1.0-beta.2".
_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-?(a|alpha|b|beta|rc)\.?(\d+))?", re.IGNORECASE)
_PRE_RANK = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "rc": 2}
_PRE_NAME = ("alpha", "beta", "rc")
FINAL = 3  # above every pre-release of the same number


@dataclass(frozen=True, order=True)
class Version:
    numbers: tuple[int, int, int]
    pre: tuple[int, int] = (FINAL, 0)  # (rank, n): alpha 0, beta 1, rc 2, final 3

    def __str__(self) -> str:
        text = ".".join(str(n) for n in self.numbers)
        rank, n = self.pre
        return text if rank == FINAL else f"{text}-{_PRE_NAME[rank]}.{n}"


def parse_version(text: str) -> Version | None:
    """A release number, or None for anything else (a source tree reports "0+unknown")."""
    match = _VERSION.fullmatch(text.strip())
    if match is None:
        return None
    major, minor, patch, pre, n = match.groups()
    numbers = (int(major), int(minor), int(patch))
    if pre is None:
        return Version(numbers)
    return Version(numbers, (_PRE_RANK[pre.lower()], int(n)))


@dataclass(frozen=True)
class Release:
    version: Version
    tag: str  # as GitHub names it, e.g. "v1.3.0"; it matched the version pattern

    @property
    def page_url(self) -> str:
        """The release page. Built here, never taken from GitHub's answer."""
        return f"{RELEASES_URL}/tag/{self.tag}"


def parse_latest_release(body: bytes) -> Release | None:
    """GitHub's ``releases/latest`` answer, or None when it isn't one we can use."""
    try:
        data: object = json.loads(body)
    except (ValueError, RecursionError):  # UnicodeDecodeError is a ValueError
        return None
    if not isinstance(data, dict):
        return None
    fields = cast(dict[str, object], data)
    tag = fields.get("tag_name")
    if not isinstance(tag, str) or fields.get("draft") is True or fields.get("prerelease") is True:
        return None
    version = parse_version(tag)
    if version is None:
        return None
    return Release(version, tag.strip())


def is_due(now: float, last_check: float | None, interval_s: float = CHECK_INTERVAL_S) -> bool:
    """Never checked, a day or more since the last answer, or the clock went back."""
    return last_check is None or not 0 <= now - last_check < interval_s


def newer_release(latest: Release, running: str) -> Release | None:
    """``latest`` when it is newer than the running version, else None.

    None too when the running version can't be read: a source tree must not nag.
    """
    current = parse_version(running)
    if current is None or latest.version <= current:
        return None
    return latest
```

Then add `"clipper/core/updates.py",` to the `PURE` set in `tests/unit/test_architecture.py` (keep the set's order: append it after `"clipper/core/opening.py",`).

**Verify**:
- `.venv\Scripts\python.exe -m pytest -q tests/unit/test_architecture.py` → all pass.
- `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe src/clipper/core/updates.py` → `0 errors`. If strict mode flags the `match.groups()` unpacking or the `cast`, fix the typing locally (for example `pre: str | None`); do not add a file-level `# pyright:` override.

### Step 2: Unit tests for `core/updates.py`

Create `tests/unit/test_updates.py`, following `tests/unit/test_timecode.py`'s style (module loaded through `require`, `@pytest.mark.req`, plain asserts). Every test carries `@pytest.mark.req("F29")`. Load the module with `updates = require("clipper.core.updates", phase=6)`.

Cases (use `pytest.mark.parametrize` for the tables):
1. `parse_version`: `"1.2.0"`, `"v1.2.0"`, `" v1.2.0 "` → `Version((1, 2, 0))`; `"1.1.0b2"` and `"v1.1.0-beta.2"` → equal, `str()` is `"1.1.0-beta.2"`; `"1.3.0rc1"` → rank 2; `"0+unknown"`, `""`, `"1.2"`, `"1.2.0.1"`, `"v1.2.0; rm -rf /"`, `"1.2.0-gamma.1"` → `None`.
2. Ordering: `1.1.0-alpha.1 < 1.1.0-beta.1 < 1.1.0-beta.2 < 1.1.0-rc.1 < 1.1.0 < 1.1.1 < 1.2.0 < 2.0.0`, and `1.10.0 > 1.9.0` (numbers, not strings).
3. `str(Version((1, 3, 0)))` → `"1.3.0"`.
4. `parse_latest_release`:
   - `b'{"tag_name": "v1.3.0", "draft": false, "prerelease": false, "html_url": "https://evil.example/"}'` → `Release(Version((1,3,0)), "v1.3.0")`, and `page_url == "https://github.com/Sygnator/clipper-pro/releases/tag/v1.3.0"` (the `html_url` is ignored).
   - `"prerelease": true` → `None`; `"draft": true` → `None`.
   - no `tag_name`; `tag_name` is a number; `tag_name` `"nightly"` → `None`.
   - `b"not json"`, `b"[1, 2]"`, `b"\xff\xfe"`, `b"[" * 100_000` (deep nesting) → `None`, no exception.
5. `is_due(now, None)` → True; `is_due(1000.0, 1000.0 - CHECK_INTERVAL_S + 1)` → False; `is_due(1000.0 + CHECK_INTERVAL_S, 1000.0)` → True; `is_due(1000.0, 5000.0)` (clock went back) → True.
6. `newer_release`: latest 1.3.0 vs running `"1.2.0"` → the release; vs `"1.3.0"` → None; vs `"1.4.0"` → None; vs `"1.3.0b1"` → the release (a beta gets the final); vs `"0+unknown"` → None.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/unit/test_updates.py` → all pass. `test_traceability.py` fails until Step 9 adds F29 — that is expected here.

### Step 3: Settings — `update_check`, `last_update_check`, `skipped_version`

In `src/clipper/platform/settings.py`, add three properties after the `thumbnails` setter and before `sync()`:

```python
    @property
    def update_check(self) -> bool:
        """Ask GitHub once a day whether a newer release exists (ADR 0010). On by default."""
        value = self._qs.value("update_check")
        if isinstance(value, bool):
            return value
        return not (isinstance(value, str) and value.lower() == "false")

    @update_check.setter
    def update_check(self, value: bool) -> None:
        self._qs.setValue("update_check", "true" if value else "false")

    @property
    def last_update_check(self) -> float | None:
        """When the last update check got an answer, in seconds since the epoch."""
        value = self._qs.value("last_update_check")
        if not isinstance(value, (str, int, float)):
            return None
        try:
            return float(value)
        except ValueError:
            return None

    @last_update_check.setter
    def last_update_check(self, value: float) -> None:
        self._qs.setValue("last_update_check", f"{value:.0f}")

    @property
    def skipped_version(self) -> str:
        """The release the user chose to skip, as the notice showed it ("1.3.0"); "" for none."""
        value = self._qs.value("skipped_version")
        return value if isinstance(value, str) else ""

    @skipped_version.setter
    def skipped_version(self, value: str) -> None:
        self._qs.setValue("skipped_version", value)
```

Add tests to `tests/unit/test_settings_store.py` (same style as the existing ones), each `@pytest.mark.req("F23", "F29")`:
- defaults: `update_check is True`, `last_update_check is None`, `skipped_version == ""`;
- the three values survive a restart (`sync()`, new `AppSettings` on the same path): `False`, `1765600000.0`, `"1.3.0"`;
- corrupt values: `update_check=maybe` → `True`; `last_update_check=yesterday` → `None`;
- `update_check=false` written by hand → `False`.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/unit/test_settings_store.py` → all pass.

### Step 4: The network request, `platform/release_feed.py`

Create `src/clipper/platform/release_feed.py`:

```python
"""Asks GitHub which Clipper Pro release is the latest (issue #47, ADR 0010).

The app's only network request. It runs on the event loop through QNetworkAccessManager
(ADR 0004: no threads) and never raises: every failure is answered with ``None``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from clipper.core.updates import LATEST_RELEASE_API, Release, parse_latest_release

log = logging.getLogger(__name__)

TIMEOUT_MS = 5_000
MAX_BODY_BYTES = 1_000_000
USER_AGENT = b"ClipperPro"  # GitHub requires one; it carries no version or system details

OnDone = Callable[[Release | None], None]


class ReleaseFeed(QObject):
    def __init__(
        self,
        parent: QObject | None = None,
        *,
        url: str = LATEST_RELEASE_API,
        timeout_ms: int = TIMEOUT_MS,
    ) -> None:
        super().__init__(parent)
        self._url = url
        self._timeout_ms = timeout_ms
        self._manager = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None
        self._waiting: list[OnDone] = []

    def fetch(self, on_done: OnDone) -> None:
        """Ask GitHub once. ``on_done`` gets the latest release, or None on any failure.

        It is called exactly once, later, from the event loop. A fetch while one is
        running shares that request's answer.
        """
        self._waiting.append(on_done)
        if self._reply is not None:
            return
        request = QNetworkRequest(QUrl(self._url))
        request.setRawHeader(b"User-Agent", USER_AGENT)
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setTransferTimeout(self._timeout_ms)
        reply = self._manager.get(request)
        reply.finished.connect(lambda: self._on_finished(reply))
        self._reply = reply

    def _on_finished(self, reply: QNetworkReply) -> None:
        self._reply = None
        release = self._read(reply)
        reply.deleteLater()
        waiting, self._waiting = self._waiting, []
        for on_done in waiting:
            on_done(release)

    def _read(self, reply: QNetworkReply) -> Release | None:
        if reply.error() != QNetworkReply.NetworkError.NoError:
            log.info("update check failed: %s", reply.errorString())
            return None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if status != 200:
            log.info("update check: HTTP status %s", status)
            return None
        body = reply.read(MAX_BODY_BYTES + 1).data()
        if len(body) > MAX_BODY_BYTES:
            log.info("update check: the answer is too large")
            return None
        release = parse_latest_release(body)
        if release is None:
            log.info("update check: GitHub's answer names no usable release")
        else:
            log.info("update check: the latest release is %s", release.tag)
        return release
```

Notes:
- If pyright reports PySide stub issues on `reply.read(...).data()` (it may type it as `bytes | bytearray | memoryview`), wrap it: `body = bytes(reply.read(MAX_BODY_BYTES + 1).data())`.
- Do not follow `html_url` or any other field from the answer.

Create `tests/integration/test_release_feed.py`. It must never touch the internet: it runs a tiny HTTP server on `127.0.0.1` with `QTcpServer` and points `ReleaseFeed(url=...)` at it.

```python
"""ReleaseFeed against a local HTTP server: never the real GitHub."""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import QObject
from PySide6.QtNetwork import QHostAddress, QTcpServer, QTcpSocket

from tests.support.phase import require

feed_mod = require("clipper.platform.release_feed", phase=6)
updates = require("clipper.core.updates", phase=6)


def http(status: str, body: bytes) -> bytes:
    head = (
        f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    )
    return head.encode() + body


class LocalServer(QObject):
    """Answers every request with ``response``; with None it never answers."""

    def __init__(self, response: bytes | None) -> None:
        super().__init__()
        self.response = response
        self.requests: list[bytes] = []
        self._sockets: list[QTcpSocket] = []
        self.server = QTcpServer(self)
        assert self.server.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), 0)
        self.server.newConnection.connect(self._accept)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.serverPort()}/repos/x/releases/latest"

    def _accept(self) -> None:
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            self._sockets.append(socket)
            buffer = bytearray()

            def read(socket: QTcpSocket = socket, buffer: bytearray = buffer) -> None:
                buffer.extend(socket.readAll().data())
                if b"\r\n\r\n" in buffer:
                    self.requests.append(bytes(buffer))
                    if self.response is not None:
                        socket.write(self.response)
                        socket.disconnectFromHost()

            socket.readyRead.connect(read)


def fetch(qtbot, feed) -> list:
    results: list = []
    feed.fetch(results.append)
    assert results == []  # never answered synchronously
    qtbot.waitUntil(lambda: results, timeout=5000)
    return results
```

Tests, each `@pytest.mark.req("F29")` and taking `qtbot`:
1. **A release:** server answers `http("200 OK", json.dumps({"tag_name": "v1.3.0"}).encode())` → `fetch` returns `[Release(Version((1, 3, 0)), "v1.3.0")]`.
2. **The request sends only what ADR 0010 says:** after test 1's exchange, the one recorded request starts with `b"GET /repos/x/releases/latest "`; its headers (lower-cased) contain `user-agent: clipperpro` and `accept: application/vnd.github+json`; and it contains no version number (assert `__version__` from `clipper` is not in the request text, unless it is `"0+unknown"`).
3. **HTTP 404** (`http("404 Not Found", b"{}")`) → `[None]`.
4. **Not JSON** (`http("200 OK", b"<html>")`) → `[None]`.
5. **No answer within the timeout:** `LocalServer(None)`, `ReleaseFeed(url=server.url, timeout_ms=300)` → `[None]` within 5 s.
6. **Nothing listening:** bind a `LocalServer`, remember its URL, then `server.server.close()` → `[None]`.
7. **Two fetches share one request:** call `feed.fetch(a.append)` and `feed.fetch(b.append)` back to back; wait until both have an answer; both hold the same `Release`, and `len(server.requests) == 1`.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/integration/test_release_feed.py` → 7 passed. Run it 5 times in a row; all 5 runs pass.

### Step 5: The bar, `ui/update_notice.py`

Create `src/clipper/ui/update_notice.py`:

```python
"""The bar at the top of the window that says a newer version is out (issue #47).

Not modal and never focused on its own: it doesn't interrupt playback or a cut.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget


class UpdateNotice(QFrame):
    download_clicked = Signal()
    skip_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("updateNotice")
        self.label = QLabel()
        self.label.setObjectName("updateNoticeLabel")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.download_button = QPushButton(self.tr("Download"))
        self.download_button.setObjectName("updateDownloadButton")
        self.download_button.setToolTip(self.tr("Open the release page in your browser"))
        self.skip_button = QPushButton(self.tr("Skip this version"))
        self.skip_button.setObjectName("updateSkipButton")
        self.later_button = QPushButton(self.tr("Later"))
        self.later_button.setObjectName("updateLaterButton")
        self.later_button.setToolTip(self.tr("Hide this until the next start"))

        self.download_button.clicked.connect(self.download_clicked.emit)
        self.skip_button.clicked.connect(self.skip_clicked.emit)
        self.later_button.clicked.connect(self.hide)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.addWidget(self.label, 1)
        for button in (self.download_button, self.skip_button, self.later_button):
            layout.addWidget(button)
        self.hide()

    def show_release(self, version: str) -> None:
        self.label.setText(self.tr("Clipper Pro {version} is available.").format(version=version))
        self.show()
```

**Verify**: `.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'src'); import clipper.ui.update_notice"` → exit 0.

### Step 6: The behaviour, `ui/updates.py`

Create `src/clipper/ui/updates.py`:

```python
"""Telling the user that a newer version is out (issue #47, ADR 0010).

Automatic: once a day, if Settings allow it. It is silent when anything fails, and the
notice bar is all the user sees. Manual (Help → Check for updates…): always allowed, and
it answers in a dialog either way. Nothing is downloaded: Download opens the release
page in the browser.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Protocol

from PySide6.QtCore import QCoreApplication, QObject, Qt
from PySide6.QtWidgets import QMessageBox, QWidget

from clipper.core.updates import Release, is_due, newer_release, parse_version
from clipper.platform.settings import AppSettings
from clipper.ui.update_notice import UpdateNotice

log = logging.getLogger(__name__)


class Feed(Protocol):
    def fetch(self, on_done: Callable[[Release | None], None]) -> None: ...


class UpdateDialogs(Protocol):
    def up_to_date(self, running: str) -> None: ...

    def failed(self) -> None: ...

    def available(self, version: str, running: str) -> bool:
        """True when the user wants the download page."""
        ...


class UpdateChecker(QObject):
    def __init__(
        self,
        settings: AppSettings,
        feed: Feed,
        notice: UpdateNotice,
        *,
        running: str,
        dialogs: UpdateDialogs,
        open_url: Callable[[str], object],
        clock: Callable[[], float] = time.time,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.feed = feed
        self.notice = notice
        self.running = running
        self.dialogs = dialogs
        self.open_url = open_url
        self.clock = clock
        self._offered: Release | None = None
        notice.download_clicked.connect(self._download)
        notice.skip_clicked.connect(self._skip)

    def check_if_due(self) -> None:
        """The automatic check: at most once a day, and only if Settings allow it."""
        if self.settings.update_check and is_due(self.clock(), self.settings.last_update_check):
            self.feed.fetch(self._on_automatic)

    def check_now(self) -> None:
        """Help → Check for updates…: always asks, whatever the setting."""
        self.feed.fetch(self._on_manual)

    def _on_automatic(self, latest: Release | None) -> None:
        if latest is None:
            return  # silent; the next start tries again
        self._remember_check()
        newer = newer_release(latest, self.running)
        if newer is None or parse_version(self.settings.skipped_version) == newer.version:
            return
        self._offered = newer
        self.notice.show_release(str(newer.version))

    def _on_manual(self, latest: Release | None) -> None:
        if latest is None:
            self.dialogs.failed()
            return
        self._remember_check()
        newer = newer_release(latest, self.running)
        if newer is None:
            self.dialogs.up_to_date(self.running)
            return
        self.notice.hide()
        if self.dialogs.available(str(newer.version), self.running):
            self.open_url(newer.page_url)

    def _download(self) -> None:
        if self._offered is not None:
            self.open_url(self._offered.page_url)
        self.notice.hide()

    def _skip(self) -> None:
        if self._offered is not None:
            self.settings.skipped_version = str(self._offered.version)
            self._save()
        self.notice.hide()

    def _remember_check(self) -> None:
        self.settings.last_update_check = self.clock()
        self._save()

    def _save(self) -> None:
        try:
            self.settings.sync()
        except OSError as exc:  # a read-only portable folder: the next start checks again
            log.warning("could not save the update-check state: %s", exc)


class QtUpdateDialogs:
    """The manual check's answers, as message boxes over ``parent``."""

    def __init__(self, parent: QWidget) -> None:
        self.parent = parent

    def up_to_date(self, running: str) -> None:
        box = self._box(
            QMessageBox.Icon.Information,
            QCoreApplication.translate("Updates", "You have the latest version ({version}).").format(
                version=running
            ),
        )
        box.exec()

    def failed(self) -> None:
        box = self._box(
            QMessageBox.Icon.Warning,
            QCoreApplication.translate(
                "Updates",
                "Could not check for updates. Check your internet connection and try again.",
            ),
        )
        box.exec()

    def available(self, version: str, running: str) -> bool:
        box = self._box(
            QMessageBox.Icon.Information,
            QCoreApplication.translate(
                "Updates", "Clipper Pro {version} is available. You have {running}."
            ).format(version=version, running=running),
        )
        open_page = box.addButton(
            QCoreApplication.translate("Updates", "Open the download page"),
            QMessageBox.ButtonRole.AcceptRole,
        )
        box.addButton(QCoreApplication.translate("Updates", "Not now"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is open_page

    def _box(self, icon: QMessageBox.Icon, text: str) -> QMessageBox:
        box = QMessageBox(icon, QCoreApplication.translate("Updates", "Updates"), text, parent=self.parent)
        box.setTextFormat(Qt.TextFormat.PlainText)
        return box
```

Run `.venv\Scripts\python.exe -m ruff format src/clipper/ui/updates.py` after writing it: the long lines above are deliberately left for ruff to wrap. Keep every `QCoreApplication.translate(...)` call with **string literals** as both arguments, or lupdate won't extract it.

**Verify**: `.venv\Scripts\python.exe -m ruff check src/clipper/ui/updates.py src/clipper/ui/update_notice.py` → `All checks passed!`

### Step 7: Fakes and the checker's tests

Add to `tests/support/fakes.py` (and mention `update feed` in its module docstring's seam list):

```python
class FakeReleaseFeed:
    """Records each fetch; ``answer`` delivers one result to everything waiting."""

    def __init__(self) -> None:
        self.waiting: list[Callable[[Any], None]] = []
        self.fetches = 0

    def fetch(self, on_done: Callable[[Any], None]) -> None:
        self.fetches += 1
        self.waiting.append(on_done)

    def answer(self, release: Any) -> None:
        waiting, self.waiting = self.waiting, []
        for on_done in waiting:
            on_done(release)


class FakeUpdateDialogs:
    def __init__(self, open_page: bool = False) -> None:
        self.open_page = open_page
        self.shown: list[tuple[str, ...]] = []

    def up_to_date(self, running: str) -> None:
        self.shown.append(("up_to_date", running))

    def failed(self) -> None:
        self.shown.append(("failed",))

    def available(self, version: str, running: str) -> bool:
        self.shown.append(("available", version, running))
        return self.open_page
```

Create `tests/ui/test_updates.py`. Module setup:

```python
updates_ui = require("clipper.ui.updates", phase=6)
notice_mod = require("clipper.ui.update_notice", phase=6)
core = require("clipper.core.updates", phase=6)
settings_mod = require("clipper.platform.settings", phase=6)

NOW = 1_765_600_000.0
RELEASE = core.Release(core.Version((1, 3, 0)), "v1.3.0")
PAGE = "https://github.com/Sygnator/clipper-pro/releases/tag/v1.3.0"
```

and a `make` fixture that builds `AppSettings(tmp_path / "settings.ini")`, a `FakeReleaseFeed`, a `FakeUpdateDialogs`, an `UpdateNotice` (`qtbot.addWidget(notice)`), an `opened: list[str]`, and `UpdateChecker(settings, feed, notice, running=<arg, default "1.2.0">, dialogs=dialogs, open_url=opened.append, clock=lambda: NOW)`; it returns them all in a small dataclass. Check the bar with `notice.isHidden()` (it has no visible parent in these tests, so `isVisible()` would mislead).

Tests, each `@pytest.mark.req("F29")`:
1. `check_if_due` with defaults fetches once; answering `RELEASE` shows the bar (`not notice.isHidden()`), its label contains `"1.3.0"`, nothing is opened and no dialog is shown; `settings.last_update_check == NOW`.
2. Same version (`running="1.3.0"`) → the bar stays hidden; `last_update_check == NOW`.
3. `settings.update_check = False` → `check_if_due` doesn't fetch (`feed.fetches == 0`).
4. `last_update_check = NOW - 3600` → no fetch; `NOW - 24 * 3600` → one fetch.
5. A failed automatic check (`answer(None)`) → bar hidden, `dialogs.shown == []`, `last_update_check is None`.
6. **Download** (`qtbot.mouseClick(notice.download_button, Qt.MouseButton.LeftButton)`) → `opened == [PAGE]` and the bar is hidden.
7. **Skip this version** → `settings.skipped_version == "1.3.0"`, bar hidden. A second checker on the same settings with `clock=lambda: NOW + 2 * 86400` and the same release → bar stays hidden. With `Release(Version((1, 3, 1)), "v1.3.1")` → the bar shows `1.3.1`.
8. **Later** → bar hidden; `skipped_version == ""`; nothing opened.
9. Manual check with `update_check = False` and `skipped_version = "1.3.0"`: `check_now()` fetches, `answer(RELEASE)` → `dialogs.shown == [("available", "1.3.0", "1.2.0")]`; with `FakeUpdateDialogs(open_page=True)` → `opened == [PAGE]`; with `False` → `opened == []`.
10. Manual check, up to date (`running="1.3.0"`) → `[("up_to_date", "1.3.0")]`.
11. Manual check, failure → `[("failed",)]`; `last_update_check is None`.
12. A source tree (`running="0+unknown"`): automatic → bar hidden; manual → `("up_to_date", "0+unknown")`.
13. The settings file can't be written: replace `settings.sync` with a function that raises `OSError` (`monkeypatch.setattr(settings, "sync", boom)`); the automatic check still shows the bar and raises nothing.

**Verify**: `.venv\Scripts\python.exe -m pytest -q tests/ui/test_updates.py` → 13 passed.

### Step 8: Wire it in — window, Settings, main, self-test

**8.1 `src/clipper/ui/main_window.py`:**
- import: `from clipper.ui.update_notice import UpdateNotice` (keep the imports sorted; ruff's isort check enforces it).
- stylesheet: add a line to `window_style` after the `#mediaInfoLabel` line:
  `#updateNotice {{ background: palette(alternate-base); border: 1px solid palette(mid); border-radius: 4px; }}`
- signal: add `update_check_requested = Signal()` after `log_folder_requested = Signal()`.
- `_build`: right after `root.addWidget(self.banner)`:
  ```python
          self.update_notice = UpdateNotice()  # shown by clipper.ui.updates.UpdateChecker
          root.addWidget(self.update_notice)
  ```
- `_build_menus`: after `log_action = …`:
  ```python
          check_updates_action = action(
              self.tr("Check for &updates…"), "checkUpdatesAction", self.update_check_requested.emit
          )
  ```
  and the Help menu becomes
  `menu(self.tr("&Help"), self.shortcuts_action, None, log_action, check_updates_action, about_action),`

Add to `tests/ui/test_main_window.py` (model on the test around line 766 that waits for `settings_requested`), `@pytest.mark.req("F29")`:
- the window has a child `updateNotice` that is hidden after start-up;
- the Help menu has the action `checkUpdatesAction` (find it with `h.window.findChild(QAction, "checkUpdatesAction")`), and triggering it emits `update_check_requested` (`qtbot.waitSignal`).

**8.2 `src/clipper/ui/settings_dialog.py`:**
- after the thumbnails check box (line 102):
  ```python
          self.update_check = QCheckBox(self.tr("Tell me when a new version is available"))
          self.update_check.setObjectName("updateCheck")
          self.update_check.setToolTip(
              self.tr(
                  "Once a day, Clipper Pro asks GitHub for the number of the latest version. "
                  "Nothing else is sent."
              )
          )
          self.update_check.setChecked(settings.update_check)
  ```
- `form.addRow(self.update_check)` right after `form.addRow(self.thumbnails_check)`.
- in `accept()`, right after the line `s.language, s.theme, s.default_mode, s.thumbnails = …`: `s.update_check = self.update_check.isChecked()`. It does **not** change `restart` or `SettingsChanges`: the new value is read at the next start.
- Update the module docstring's first line to list it: `"""The settings dialog: language, theme, default cut mode, thumbnails, update check, file-manager menu.` — if that exceeds 100 columns, wrap the docstring onto two lines.

Add to `tests/ui/test_settings_dialog.py`, `@pytest.mark.req("F23", "F29")`:
- `updateCheck` is checked by default; unchecking and accepting stores `False` and `dialog.changes.restart_required is False`;
- with `settings.update_check = False` before building, the box starts unchecked.

**8.3 `src/clipper/main.py`:**
- module constant next to the others: `UPDATE_CHECK_DELAY_MS = 5_000  # after the window is up, so start-up isn't slower`
- inside `run_gui`, add the local imports (keep them sorted with the others):
  `from PySide6.QtNetwork import QNetworkProxyFactory`, `from clipper.platform.release_feed import ReleaseFeed`, `from clipper.ui.updates import QtUpdateDialogs, UpdateChecker`
- after `window.show_in_folder_requested.connect(show_in_folder)` and before `window.show()`:
  ```python
      # The update check (ADR 0010): one request to GitHub a day, through the system proxy.
      QNetworkProxyFactory.setUseSystemConfiguration(True)
      updates = UpdateChecker(
          settings,
          ReleaseFeed(app),
          window.update_notice,
          running=__version__,
          dialogs=QtUpdateDialogs(window),
          open_url=lambda url: QDesktopServices.openUrl(QUrl(url)),
          parent=app,
      )
      window.update_check_requested.connect(updates.check_now)
  ```
- after `QTimer.singleShot(10_000, prune_caches)  # pyright: ignore[reportUnknownMemberType]`:
  ```python
      QTimer.singleShot(UPDATE_CHECK_DELAY_MS, updates.check_if_due)  # pyright: ignore[reportUnknownMemberType]
  ```
  If that line exceeds 100 columns, put the pyright comment on the line the way ruff format leaves it, and confirm `pyright` still reports 0 errors.

**8.4 `src/clipper/selftest.py`:** add a TLS check, run **before** the library-isolation check so that check also covers whatever the TLS backend loads:

```python
def _check_tls(report: Report) -> None:
    """The update check (ADR 0010) needs HTTPS, so a Qt TLS backend must load."""
    from PySide6.QtNetwork import QSslSocket

    if not QSslSocket.supportsSsl():
        raise SelfTestFailure("no TLS backend: Qt can't make HTTPS requests")
    report(f"TLS: OK ({QSslSocket.activeBackend()})")
```

and in `run()`:
```python
        _check(tools, work, report)
        _check_tls(report)
        _check_library_isolation(tools, report)
```
Also add "checks that HTTPS works (a Qt TLS backend loads)" to the module docstring's description of what the self-test does.

Add to `tests/integration/test_self_test_cli.py`, in `test_self_test_checks_library_isolation` (or a new test modelled on it, `@pytest.mark.req("F24", "F29")`): `assert "TLS: OK" in output`.

**8.5 `.github/workflows/release.yml`:** the AppImage self-test inside the containers now needs the system OpenSSL library that every desktop has:
- Debian 12 line (the `apt-get install -y -qq …` list on line 145): add `libssl3`.
- Arch line (the `pacman -Sy … ` list on line 150): add `openssl`.
Change nothing else in the workflow.

**Verify** (after all of 8.1–8.5):
- `.venv\Scripts\python.exe -m ruff check .` → `All checks passed!`
- `.venv\Scripts\python.exe -m ruff format --check .` → exit 0
- `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → `0 errors`
- `.venv\Scripts\python.exe -m clipper --self-test` → contains `TLS: OK (` and ends with `self-test OK`
- `git grep -n "QNetworkAccessManager" src` → only `src/clipper/platform/release_feed.py`

### Step 9: Translations, requirement F29, contracts

**9.1** Run `.venv\Scripts\python.exe scripts/translations.py update`. Then fill in every new entry and remove its `type="unfinished"`:
- `clipper_en.ts`: the translation is the source text, as for every existing English entry.
- `clipper_pl.ts`:

| Context | Source | Polish |
|---|---|---|
| UpdateNotice | `Download` | `Pobierz` |
| UpdateNotice | `Open the release page in your browser` | `Otwórz stronę wydania w przeglądarce` |
| UpdateNotice | `Skip this version` | `Pomiń tę wersję` |
| UpdateNotice | `Later` | `Później` |
| UpdateNotice | `Hide this until the next start` | `Ukryj do następnego uruchomienia` |
| UpdateNotice | `Clipper Pro {version} is available.` | `Dostępna jest nowa wersja Clipper Pro: {version}.` |
| Updates | `Updates` | `Aktualizacje` |
| Updates | `You have the latest version ({version}).` | `Masz najnowszą wersję ({version}).` |
| Updates | `Could not check for updates. Check your internet connection and try again.` | `Nie udało się sprawdzić aktualizacji. Sprawdź połączenie z internetem i spróbuj ponownie.` |
| Updates | `Clipper Pro {version} is available. You have {running}.` | `Dostępna jest wersja Clipper Pro {version}. Masz wersję {running}.` |
| Updates | `Open the download page` | `Otwórz stronę pobierania` |
| Updates | `Not now` | `Nie teraz` |
| MainWindow | `Check for &updates…` | `Sprawdź &aktualizacje…` |
| SettingsDialog | `Tell me when a new version is available` | `Powiadamiaj o nowych wersjach` |
| SettingsDialog | `Once a day, Clipper Pro asks GitHub for the number of the latest version. Nothing else is sent.` | `Raz dziennie Clipper Pro pyta GitHub o numer najnowszej wersji. Nic więcej nie jest wysyłane.` |

(In the `.ts` XML, `&` is written `&amp;`.) Then run `.venv\Scripts\python.exe scripts/translations.py build`.

**9.2 `TEST_PLAN.md` §6** — add after the F28 row:

`| F29 | Update check: once a day (on by default, off in Settings) the app asks GitHub for the latest release and shows a non-modal notice when it is newer; Help → Check for updates always asks; nothing is downloaded; `--self-test` checks that HTTPS works | issue #47, ADR 0010 | 6 | auto |`

**9.3 `TEST_PLAN.md` §5** — add short contract entries, in the style of the existing ones:
- §5.4: **`release_feed.ReleaseFeed(parent=None, *, url, timeout_ms=5000)`**: `fetch(on_done)` calls `on_done(Release | None)` exactly once, from the event loop; concurrent fetches share one request; sends only `User-Agent: ClipperPro` and `Accept: application/vnd.github+json`. And in the `settings.AppSettings` entry: `update_check` (default on), `last_update_check` (seconds or `None`), `skipped_version` (`""` for none).
- §5.5: **`update_notice.UpdateNotice`** (`updateNotice`, buttons `updateDownloadButton`, `updateSkipButton`, `updateLaterButton`; hidden until `show_release(version)`) and **`updates.UpdateChecker(settings, feed, notice, *, running, dialogs, open_url, clock)`** with `check_if_due()` and `check_now()`. MainWindow: `update_check_requested` signal and the `checkUpdatesAction` in Help. SettingsDialog: `updateCheck`.
- §5.2: after the `opening.SourceOpener` entry (the line starting `- **\`opening.SourceOpener(`), add **`updates`** (pure): `parse_version`, `Version`, `Release.page_url`, `parse_latest_release`, `is_due`, `newer_release`.
- In the `clipper.main` self-test entry: the self-test reports `TLS: OK (<backend>)` and fails without a TLS backend.

**Verify**:
- `.venv\Scripts\python.exe -m pytest -q tests/ui/test_i18n.py tests/test_traceability.py` → all pass.
- `git grep -c 'type="unfinished"' src/clipper/i18n` → no output, or `0` for both files.

### Step 10: ADR 0010, FAQ, release checklist

**10.1** Create `docs/adr/0010-update-check.md`:

```markdown
# One network request: a daily check for a newer release

Clipper Pro works offline, and until 1.2.0 it made no network requests. Users didn't find out about new versions, so from issue #47 on the app asks GitHub for the latest release, `GET https://api.github.com/repos/Sygnator/clipper-pro/releases/latest`, and shows a non-modal notice when it is newer. It asks at most once a day, 5 s after start-up, and only when **Settings → Tell me when a new version is available** is on. It is on by default (the owner's decision). **Help → Check for updates…** asks on demand, whatever the setting. The request carries `User-Agent: ClipperPro` and nothing else about the user or the system; GitHub sees the IP address. Nothing is downloaded or installed: **Download** opens the release page, a URL the app builds from the validated tag, never one taken from the answer. The request goes through `QNetworkAccessManager` on the event loop (ADR 0004), and every failure is silent in the automatic check. This is the only network access in the app; any other needs its own ADR.

## Considered options

- **Ask on first start whether to check:** more private, but an extra prompt for something that sends no personal data. The setting is one click away.
- **Off by default:** most users would never learn about new versions, which is the problem this solves.
- **Automatic download or install:** needs signed builds, a different path per package (installer, portable ZIP, AppImage) and much more trust. The user decides when to update.
- **`urllib` on a worker thread:** ADR 0004 forbids threads; `QNetworkAccessManager` needs none.
- **A version file on the website:** one more thing to publish on every release; GitHub's API already knows the latest release and skips pre-releases.
- **An installer option for the setting:** covers only the Windows installer, and the installer would have to write the app's settings file. Possible later as its own issue.
```

**10.2** FAQ. Replace the answer text (keep the front matter as it is):
- `site/src/content/faq/en/network.md`:
  `No. It works entirely on your computer: there is no telemetry and no account. The app reads your video and writes the clip to your disk, and FFmpeg runs on your computer. The one exception is optional: once a day the app asks GitHub for the number of the latest version, to tell you when a new one is out. Nothing else is sent, nothing is downloaded, and you can turn it off in Settings. Links in the About window open in your browser only when you click them.`
- `site/src/content/faq/pl/network.md`:
  `Nie. Działa w całości na Twoim komputerze: nie ma telemetrii ani konta. Aplikacja czyta Twój film i zapisuje klip na dysku, a FFmpeg działa na Twoim komputerze. Jedyny wyjątek jest opcjonalny: raz dziennie aplikacja pyta GitHub o numer najnowszej wersji, żeby powiedzieć Ci, gdy pojawi się nowa. Nic więcej nie jest wysyłane, nic się nie pobiera, a w Ustawieniach można to wyłączyć. Linki w oknie „O programie” otwierają się w przeglądarce dopiero po kliknięciu.`

**10.3** `docs/release-checklist.md`, section "Settings and About (Phase 5)": add after the "Help → Open the log folder" item:
```markdown
- [ ] **Help → Check for updates…** answers "You have the latest version" (or offers the newer release), also with the update check turned off in Settings.
- [ ] With the network off, **Help → Check for updates…** says it could not check, and a normal start shows nothing.
- [ ] Settings has **Tell me when a new version is available**, ticked by default.
```

**Verify**:
- `cd site && npm ci && npm run check && npm run build && npm test` → exit 0 each.
- `git grep -n "no update check" site/src` → no output.

### Step 11: The full gate

Run, from the repository root:
```
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m clipper --self-test
```
**Verify**: ruff clean, format clean, pyright `0 errors`, pytest = baseline + the new tests with no failures, self-test ends with `self-test OK` and includes `TLS: OK (`.

## Test plan

- `tests/unit/test_updates.py` (new): version parsing and ordering, release parsing (including hostile and malformed answers), `is_due`, `newer_release`. Pattern: `tests/unit/test_timecode.py`.
- `tests/integration/test_release_feed.py` (new): `ReleaseFeed` against a local `QTcpServer`: success, the exact request headers, 404, not JSON, timeout, connection refused, shared request. No real network.
- `tests/ui/test_updates.py` (new): `UpdateChecker` + `UpdateNotice` with `FakeReleaseFeed` / `FakeUpdateDialogs`: 13 cases in Step 7.
- Additions: `test_settings_store.py` (3–4 tests), `test_settings_dialog.py` (2), `test_main_window.py` (2), `test_self_test_cli.py` (the `TLS: OK` line), `test_architecture.py` (`PURE`).
- `tests/test_traceability.py` passes once F29 is in `TEST_PLAN.md` and the new tests cite it.

## Done criteria

ALL must hold:
- [ ] `.venv\Scripts\python.exe -m ruff check .` → `All checks passed!`; `ruff format --check .` → exit 0
- [ ] `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → `0 errors`
- [ ] `.venv\Scripts\python.exe -m pytest -q` → no failures; `tests/unit/test_updates.py`, `tests/integration/test_release_feed.py` and `tests/ui/test_updates.py` exist and pass
- [ ] `.venv\Scripts\python.exe -m clipper --self-test` → includes `TLS: OK (` and ends with `self-test OK`
- [ ] `git grep -n "QNetworkAccessManager" src` → only `src/clipper/platform/release_feed.py`
- [ ] `git grep -n "api.github.com" src` → only `src/clipper/core/updates.py`
- [ ] `git grep -c 'type="unfinished"' src/clipper/i18n` → no output or `0` for both files
- [ ] `git grep -n "F29" TEST_PLAN.md` → the §6 row exists
- [ ] `docs/adr/0010-update-check.md` exists
- [ ] `git grep -n "no update check" site/src` → no output; the site gate (`npm run check`, `build`, `test`) passes
- [ ] `git status` shows changes only in the in-scope files
- [ ] `plans/README.md` status row for 032 updated

## STOP conditions

Stop and report back (do not improvise) if:
- The code at the locations in "Current state" doesn't match the excerpts.
- `--self-test` on this machine reports no TLS backend (`QSslSocket.supportsSsl()` is False with the venv's PySide6). That would mean the design's TLS assumption is wrong. (While planning, the venv reported `True`, active backend `openssl`, available `cert-only`, `openssl`, `schannel`. The built app may pick `schannel`; either is fine.)
- `tests/integration/test_release_feed.py` is flaky (fails in any of 5 consecutive runs) — don't add sleeps or retries; report the failing case and its output.
- `QNetworkReply.finished` turns out to fire synchronously inside `fetch()` (the "never answered synchronously" assert fails). Report it; the fix (a queued delivery) is a design change.
- Making pyright pass in `src/clipper/core/updates.py` would need a file- or line-level ignore beyond a local type annotation or `cast`.
- Any step seems to need a change in `packaging/`, the build scripts, `about_dialog.py` or `README.md`.
- `scripts/translations.py update` changes existing translations (beyond location lines and the new entries).

## Maintenance notes

- **The release dry run is the real test of the built apps.** After the owner pushes, run `release.yml` with `workflow_dispatch` on this branch: both self-tests (Windows build, AppImage, and the Debian 12 and Arch containers) must print `TLS: OK`. If the containers fail on TLS, the package lists from Step 8.5 are the place to look.
- **The repository slug is in `core/updates.py`** (`RELEASES_URL`, `LATEST_RELEASE_API`) next to `about_dialog.PROJECT_URL`. If the repository moves, change both.
- **Release tags must keep the `vX.Y.Z` form** (optionally `-beta.N`/`-rc.N`). A tag that doesn't parse is treated as "no usable release", so a bad tag silences the notice rather than showing garbage.
- **Users on 1.2.0 and earlier never see a notice** for the first version that has this feature; only the release notes and the website reach them.
- **Review focus:** nothing from GitHub's JSON reaches a URL or rich text (only the validated tag); `ReleaseFeed` answers exactly once per fetch; the automatic path never opens a dialog; the manual path works with the setting off.
- **Deferred:** an installer option for the setting (owner's decision); a changelog excerpt in the notice; winget and AppImage update information. Each would be its own issue.
- **ADR 0010 says this is the only network access.** Any new request (crash reports, downloads) needs its own ADR and a FAQ change.
