# Plan 011: Light, dark and system themes, live, including the timeline and the window's own colours

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat b35424a..HEAD -- src/clipper/ui/theme.py src/clipper/ui/main_window.py tests/ui/test_theme.py`

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED (palette and stylesheet interplay)
- **Depends on**: none (plan 012 uses it)
- **Category**: direction (Phase 5)
- **Planned at**: commit `b35424a`, 2026-10-24

## Why this matters

Phase 5 promises light, dark and system themes (requirement F22 in `TEST_PLAN.md`). `REBUILD_PLAN.md` §6 says: "Theme: system / light / dark, live, using Fusion with `QStyleHints.colorScheme()` and `colorSchemeChanged`. Timeline colours come from palette roles plus a small `ThemeTokens` table." Right now the app always uses Fusion's default palette, and the window's stylesheet hard-codes light-mode colours. The release checklist already has the item "The app follows the system's dark mode".

## Current state

- `src/clipper/ui/theme.py` (27 lines) has `FALLBACK_ACCENT` and `timeline_colors(palette) -> dict[str, QColor]`. The keys are track, selection, handle, playhead, keyframe and shade, derived from the palette. Keep that function and its keys.
- `src/clipper/ui/timeline.py:338` calls `timeline_colors(self.palette())` in every paint, so the timeline follows a palette change as long as it repaints. Qt sends `QEvent.PaletteChange` and repaints widgets when `QApplication.setPalette` runs.
- `src/clipper/ui/main_window.py:49-57`:
  ```python
  STYLE = """
  QLineEdit[invalid="true"] { border: 1px solid #d32f2f; background: rgba(211, 47, 47, 0.12); }
  #ffmpegMissingBanner { background: #fff3cd; color: #664d03; border: 1px solid #ffda6a;
                         border-radius: 4px; padding: 8px; }
  #dropHint { border: 2px dashed palette(mid); border-radius: 8px; color: palette(placeholder-text);
              font-size: 15px; }
  #problemLabel { color: #d32f2f; }
  #mediaInfoLabel, #effectiveStartLabel { color: palette(placeholder-text); }
  """
  ```
  and `MainWindow.__init__` calls `self.setStyleSheet(STYLE)`. The yellow banner and the dark-red text are unreadable on a dark palette.
- `src/clipper/main.py` `run_gui` calls `app.setStyle("Fusion")`. It applies no palette.
- PySide6 is 6.8.3 (`uv.lock`). `QGuiApplication.styleHints()` has `colorScheme()`, `setColorScheme(Qt.ColorScheme)` (new in 6.8) and the `colorSchemeChanged` signal. `Qt.ColorScheme.Unknown` resets to the system's choice.
- Acceptance tests in `tests/ui/test_theme.py` (phase 5) expect:
  - `ThemeMode.{SYSTEM, LIGHT, DARK}` and `apply_theme(app, mode)`;
  - the style is always "fusion";
  - DARK: Window lightness < 128 and WindowText lightness > 128; LIGHT is the reverse;
  - `timeline_colors()` returns the same keys in both themes, and `track` differs between them;
  - SYSTEM must not raise offscreen;
  - the timeline image differs after switching between DARK and LIGHT.
- Import rules: `clipper.ui` may import anything except `clipper.player` internals. `theme.py` stays in `clipper.ui`.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Theme tests | `CLIPPER_PHASE=5 uv run pytest -q tests/ui/test_theme.py` | all pass |
| UI suite | `uv run pytest -q tests/ui` | all pass |
| Gate | `uv run ruff check . ; uv run ruff format --check . ; uv run pyright ; uv run pytest -q` | exit 0 |
| Look at it | `uv run python -m clipper` | the window opens |

## Scope

**In scope:** `src/clipper/ui/theme.py`, `src/clipper/ui/main_window.py` (only the `STYLE` constant and how it's applied), `tests/ui/test_theme.py` (add tests only).
**Out of scope:** `main.py` wiring and the settings dialog (plan 012), and the timeline's painting code. It already reads the palette.

## Steps

### Step 1: `ThemeMode`, tokens and palettes in `theme.py`
- `class ThemeMode(Enum)` with values "system", "light" and "dark", the same strings `AppSettings.theme` stores (plan 010).
- `@dataclass(frozen=True) class ThemeTokens`: window, base, alternate base, text, button, highlight, placeholder, mid, plus the window's own colours: `banner_bg`, `banner_fg`, `banner_border`, `error`. Add two instances, `LIGHT_TOKENS` and `DARK_TOKENS`. Use the current light-mode values from `STYLE` for the light banner and error colours. Dark suggestion: window `#202124`, base `#17181a`, text `#e8eaed`, highlight `#3d8bfd`, banner `#3a3000`/`#ffe08a`/`#806a00`, error `#ff6b6b`.
- `def palette_for(tokens) -> QPalette` sets every role used, including `PlaceholderText`, `Mid`, `Highlight`, `HighlightedText`, `Link`, `ToolTipBase`/`ToolTipText` and the `Disabled` group's `Text`/`ButtonText`/`WindowText`.
- `def tokens_for(palette: QPalette) -> ThemeTokens` returns `DARK_TOKENS` if `Window.lightness() < 128`, else `LIGHT_TOKENS`.

### Step 2: `apply_theme(app, mode)`
- `app.setStyle("Fusion")`. Then:
  - LIGHT/DARK: `app.styleHints().setColorScheme(Qt.ColorScheme.Light/Dark)` (this also gives Windows 11 a matching title bar), then `app.setPalette(palette_for(...))`.
  - SYSTEM: `setColorScheme(Qt.ColorScheme.Unknown)`, then pick tokens from `app.styleHints().colorScheme()` (Dark gives dark tokens; Light or Unknown gives light).
- Remember the mode in a module-level `_mode`. Connect `colorSchemeChanged` once per app; guard with an app property such as `app.property("clipperThemeHooked")`. The handler re-applies only when `_mode is ThemeMode.SYSTEM`, which avoids a loop when LIGHT/DARK set the scheme themselves.
- Wrap `setColorScheme` in `getattr`/`hasattr` so an older Qt still works.

**Verify**: `CLIPPER_PHASE=5 uv run pytest -q tests/ui/test_theme.py -k "palettes or follows or come_from"` → pass.

### Step 3: Window colours follow the theme
In `main_window.py`, replace the constant with `def window_style(tokens: ThemeTokens) -> str`, which fills the same selectors from the tokens. In `MainWindow`:
- `__init__`: `self._apply_style()`.
- `_apply_style()`: `sheet = window_style(tokens_for(self.palette()))`, and if `sheet != self.styleSheet()`, call `self.setStyleSheet(sheet)`. The comparison prevents a style→palette→style loop.
- `changeEvent(event)`: on `QEvent.Type.PaletteChange` or `ApplicationPaletteChange`, call `_apply_style()`, then `super().changeEvent(event)`.

**Verify**: `CLIPPER_PHASE=5 uv run pytest -q tests/ui/test_theme.py` → all pass, including `test_timeline_repaints_on_theme_change`. Then `uv run pytest -q tests/ui` → all pass.

### Step 4: Tests
Add to `tests/ui/test_theme.py`, each with `@pytest.mark.req("F22")`:
- the banner's stylesheet colour changes between DARK and LIGHT (`h.window.styleSheet()` contains the dark `banner_bg` after DARK);
- `ThemeMode("dark") is ThemeMode.DARK` (the values match the settings strings);
- `apply_theme(DARK)` followed by `apply_theme(SYSTEM)` doesn't keep the explicit Dark scheme (`app.styleHints().colorScheme()` is whatever the platform reports; just check it doesn't raise and the style is fusion).

## Done criteria
- [ ] `CLIPPER_PHASE=5 uv run pytest -q tests/ui/test_theme.py` passes.
- [ ] The gate passes.
- [ ] `grep -n "#fff3cd" src/clipper/ui/main_window.py` finds no matches; the colour now lives in `theme.py`.

## STOP conditions
- `setStyleSheet` inside `changeEvent` recurses even with the equality guard (a test hangs). Report it.
- The timeline repaint test fails because `timeline.py` caches colours. Report it; don't refactor the timeline.

## Maintenance notes
New hard-coded colours belong in `ThemeTokens`, not in widgets. Custom-painted widgets should read `self.palette()` at paint time, as `timeline.py` does.
