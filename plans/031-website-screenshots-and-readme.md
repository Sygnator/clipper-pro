# Plan 031: One command renders the website's screenshots, social preview images and touch icon from the real app, and the README opens with a section for users

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When done, update the status row for this plan
> in `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index. **Never commit, push or tag**: the repository owner makes
> GPG-signed commits personally.
>
> **Drift check (run first)**: `git diff --stat cd8ad97..HEAD -- src/clipper/main.py src/clipper/ui/main_window.py src/clipper/ui/timeline.py src/clipper/ui/settings_dialog.py src/clipper/ui/theme.py src/clipper/ui/i18n.py src/clipper/platform/settings.py scripts/build_common.py README.md site/src/layouts/Base.astro site/src/data/screenshots.ts`
> Plans 029 and 030 created the `site/` files, and PR #37 changed `scripts/build_common.py` and `README.md`; that is expected. For the `src/clipper` files, compare the
> API excerpts below with the live code; on a mismatch, STOP.

## Status

- **Priority**: P2
- **Effort**: M
- **Risk**: MED. Capturing a playing video frame from a Qt window can come out black, depending on the platform's video backend. The script has to prove it got a real picture.
- **Depends on**: plans/029-website-foundation.md, plans/030-website-content.md. The final screenshots also need the owner's own video clip, recorded separately; until then the script runs on a generated test video.
- **Category**: direction
- **Planned at**: commit `cd8ad97`, 2026-12-12
- **Issue**: #38

## Why this matters

The website (plans 029–030) shows placeholders where screenshots belong, has no social preview image, and the README still opens with developer notes. The owner decided (2026-12-12):
- screenshots come from a **script** that starts the real app with a chosen video and a set state, and captures the window in light/dark × English/Polish. It can be refreshed every release with one command, at the same sizes every time;
- a few shots are **manual**: the Explorer menu and one Linux (KDE) shot. The owner takes them from a shot list;
- the sample video is the **owner's own footage**, recorded later;
- the README gets a **user section** at the top (pitch, screenshot, downloads, requirements), and the developer content moves under "Development". This is the last task before publication.

## Current state

- **How the app assembles its window**, `src/clipper/main.py`, `run_gui` (read lines 144–230 whole). The parts to mirror:

  ```python
  app = QApplication(sys.argv[:1])
  ...
  settings = AppSettings(dirs.settings_file)
  apply_theme(app, ThemeMode(settings.theme))
  language = settings.language if settings.language != "system" else i18n.system_language()
  translators = [
      t
      for t in (i18n.load_translator(language), i18n.load_qt_translator(language))
      if t is not None
  ]
  for translator in translators:
      app.installTranslator(translator)
  ffmpeg = readiness.check(find_ffmpeg())
  tools = readiness.usable_tools(ffmpeg)
  dialogs = QtDialogs()
  session = Session()
  session.set_mode(settings.default_mode)
  window = MainWindow(
      session=session,
      player=QtPlayer(app),
      runner=CutRunner(app),
      prober=Prober(tools.ffprobe if tools else None, app),
      dialogs=dialogs,
      ffmpeg=ffmpeg,
      keyframer=KeyframeProber(tools.ffprobe, keyframe_dir, app) if tools else None,
      thumbnails=ThumbnailService(tools.ffmpeg, thumbnail_dir, parent=app)
      if tools and settings.thumbnails
      else None,
  )
  ```
- **APIs the script uses:**
  - `ThemeMode` (`src/clipper/ui/theme.py:30`) has the values `"system"`, `"light"` and `"dark"`; `apply_theme(app, mode)`.
  - `i18n.load_translator(language)` and `i18n.load_qt_translator(language)` with `"en"` or `"pl"`. Compiled `.qm` files must exist: `python scripts/translations.py build`.
  - `AppSettings(path)` (`src/clipper/platform/settings.py`) has the properties `language`, `theme`, `default_mode` and `thumbnails`, plus `sync()`.
  - `MainWindow.open_file(path)` (`main_window.py:537`).
  - `window.timeline` is the `TimelineWidget`, with `set_zoom(zoom, anchor=None)`, `max_zoom` and `set_snap_to_keyframes(bool)`. `window.snap_check` is the "Snap start to keyframes" checkbox.
  - `Session` (`src/clipper/core/session.py`): `media`, `set_range(start, end)`, `set_mode(mode)`, `effective_start`.
  - `QtPlayer.seek(seconds)`.
  - `SettingsDialog(settings, *, menu=None, parent=...)` (`settings_dialog.py:62`).
  - `find_ffmpeg()` from `clipper.main` locates `vendor/ffmpeg` in a dev checkout.
  - `render_icon(sizes)` in `scripts/build_common.py` returns `[(size, png_bytes)]` of the app icon.
- **How the UI tests build a real window** (`tests/ui/conftest.py`, the `harness` fixture): `window.resize(1000, 700)`, `window.show()`, then wait for exposure and activate the window. Mirror the show and activate part.
- **The website side (after plan 030):**
  - `site/src/data/screenshots.ts` lists the shots `main`, `zoom` and `settings` (themed) and `explorer` and `linux` (not themed);
  - `Gallery.astro` loads `site/src/assets/screenshots/<locale>/<light|dark|any>/<name>.png` if the file exists, else shows a placeholder;
  - `site/src/layouts/Base.astro` renders the head, with Open Graph tags but no `og:image`.
- **The README today** has these headings, in order:
  - `# Clipper Pro` (with a one-line description and a "Status" quote)
  - `## Features`, `### Keyboard shortcuts`
  - `## Getting started (Windows or Linux)`, `### Linux`, `### Settings`, `### Explorer menu (Windows)`
  - `## Development`
  - `## Licences`, `### Name and logo`

  After PR #37 it names the fixed release files and the `releases/latest/download/<file>` links.
- **Conventions:** scripts in `scripts/` are standalone Python files with a module docstring that starts with a one-line summary, then a usage line, then numbered steps. Exemplar: `scripts/build_linux.py`'s docstring. They print progress with `step()` from `build_common.py`.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Translations | `.venv\Scripts\python.exe scripts/translations.py build` | exit 0 |
| Test video | `vendor\ffmpeg\bin\ffmpeg.exe -f lavfi -i testsrc2=size=1920x1080:rate=30 -f lavfi -i sine=frequency=440 -t 160 -c:v libx264 -g 300 -pix_fmt yuv420p -c:a aac build\site-sample.mp4` | creates the file (a keyframe every 10 s) |
| Screenshots | `.venv\Scripts\python.exe scripts/site_screenshots.py build\site-sample.mp4` | 12 PNGs + 2 OG images + 1 icon |
| Python gate | the five commands in CLAUDE.md "Verification" | clean, all pass |
| Site | `cd site && npm run check && npm run build && npm test` | 0 errors, all pass |

## Scope

**In scope:**
- `scripts/site_screenshots.py` (new)
- `site/src/assets/screenshots/{en,pl}/{light,dark}/{main,zoom,settings}.png`: generated, committed only after the owner's footage is used (Step 6)
- `site/public/og-en.png`, `site/public/og-pl.png`, `site/public/apple-touch-icon.png` (generated)
- `site/src/layouts/Base.astro`: add `og:image`, `og:image:width`/`height`, `twitter:card` and the `apple-touch-icon` link
- `site/tests/built-html.test.mjs`: assert those tags
- `docs/site-screenshots.md` (new): how to refresh, and the manual shot list
- `README.md`: the user section and the move of developer content (Step 7)
- `plans/README.md`: the status row only

**Out of scope:**
- `src/clipper/**`. The script uses the app's classes and changes none of them. If a shot needs an app change (e.g. a missing accessor), STOP.
- The gallery and manifest code (plan 030). This plan only adds files where the gallery looks.
- The owner's video file: never commit it. It lives outside the repo or in the ignored `build/`.

## Git workflow

- Branch: the one the owner gives you. Don't commit, push or tag.

## Steps

### Step 1: The script's shape

`scripts/site_screenshots.py`:

```
"""Render the website's screenshots from the real app (plan 031).

    uv run python scripts/site_screenshots.py VIDEO [--start S] [--end E] [--playhead T]

1. For each theme (light, dark) and language (en, pl), start a child process that opens VIDEO
   in a real MainWindow and captures main.png, zoom.png and settings.png into
   site/src/assets/screenshots/<language>/<theme>/.
2. Render the social preview images site/public/og-en.png and og-pl.png (1200x630) and
   site/public/apple-touch-icon.png (180x180).

Needs vendor/ffmpeg (scripts/fetch_ffmpeg.py) and compiled translations
(scripts/translations.py build). Your own settings are not touched: the children use a
temporary settings file.
"""
```

- **Parent** (no `--child`): parse `VIDEO`, `--start` (default 12.5), `--end` (default 41.0) and `--playhead` (default 31.24). For each of the four combinations, run `sys.executable <this file> --child THEME LANG OUTDIR VIDEO --start … --end … --playhead …` with `subprocess.run(check=True)`. Each language needs a fresh `QApplication`, because widget texts are set when widgets are built. Then render the OG images and the icon (Step 4).
- **Child**: Steps 2–3.
- Put `REPO_ROOT / "src"` on `sys.path` before importing `clipper`, as `scripts/build_windows.py` does if it imports the app. Check how the existing scripts do it and match that.

**Verify**: `.venv\Scripts\python.exe scripts/site_screenshots.py --help` → the usage. `ruff check scripts/site_screenshots.py` → clean.

### Step 2: The child builds the real window

In the child:
1. `os.environ["QT_SCALE_FACTOR"] = "1"`, before creating `QApplication`, so every capture has the same logical size.
2. Create `QApplication`, then an `AppSettings` in a `tempfile.TemporaryDirectory()`. Set `language` and `theme` to the child's values, `default_mode` to Fast and `thumbnails` to `True`, then `sync()`.
3. `apply_theme(app, ThemeMode(theme))` and install both translators, exactly as `run_gui` does.
4. Build `MainWindow` exactly as `run_gui` does (the excerpt above), with `keyframe_dir` and `thumbnail_dir` inside the temporary directory.
5. `window.resize(1440, 900)`, `window.show()`, `window.activateWindow()`, then process events until the window is exposed (`QTest.qWaitForWindowExposed(window, 5000)`).
6. `window.open_file(Path(video))`, then wait (process events, poll every 50 ms, 30 s timeout) until `session.media is not None` and `session.effective_start is not None`. The second condition means the keyframes are loaded. Then wait 3 s more for thumbnails.
7. `session.set_range(start, end)`, then `player.seek(playhead)`, and wait 1.5 s for the frame to show.

**Verify**: run the child for one combination by hand (`--child dark en build\shots build\site-sample.mp4`). The window appears with the test video, the range is selected, and the process exits 0.

### Step 3: The three captures

**How to capture (amended 2026-12-12 after a first run).** On Windows with Qt 6, `QVideoWidget` draws its frames on its own native surface. Neither `grab()` nor `screen().grabWindow(window.winId())` sees that surface; both return the drop-hint page in the video area. So capture in two layers:
1. `image = window.grab().toImage()` (Qt's own rendering of the window: menus, timeline, fields, status bar).
2. Take the frame the app's player is showing: `sink = window.player.widget().videoSink()` (`widget()` is `QtPlayer`'s public accessor and returns the `QVideoWidget`; if `MainWindow` names the player differently, find it in `main_window.py`), then `frame = sink.videoFrame().toImage()`. If `frame.isNull()`, wait 100 ms and retry, for up to 3 s, then exit non-zero with `no video frame from the player`.
3. Paint it with `QPainter` on `image`, over the video widget's rectangle (`video.mapTo(window, QPoint(0, 0))`, `video.size()`, both multiplied by `image.devicePixelRatio()`): fill the rectangle black, then draw the frame scaled with `Qt.KeepAspectRatio` and `Qt.SmoothTransformation`, centred. This is how `QVideoWidget` shows it.

This is the real decoded frame from the app's own player, not a fake. **Never grab a region of the desktop** (`grabWindow(0, x, y, w, h)` or a screen capture): it captures whatever covers the window, such as other apps or notifications.

Save the result as PNG:
- `main.png`: right after Step 2.
- `zoom.png`:
  - `window.snap_check.setChecked(True)`;
  - `window.timeline.set_zoom(min(4.0, window.timeline.max_zoom), anchor=start)`;
  - wait 1 s, then capture.
- `settings.png`: `SettingsDialog(settings, menu=None, parent=window)`, `dialog.show()`, wait 0.5 s, then capture **the dialog only**: `dialog.grab()`. It has no video, so no second layer. Close it.

After each window capture, and **before any scaling**, check it isn't blank. Take the pixel colours of a 20×20 grid over the video widget's rectangle, inset 10 %. If there are fewer than 5 distinct colours, exit non-zero with `the video area is blank: the capture missed the video frame`. Before scaling matters: smoothing adds colours and can hide a blank area.

If the captures are wider than 1600 px (a high-DPI screen), scale them to 1600 px wide with `Qt.SmoothTransformation`.

**Verify**: after a full run, `site/src/assets/screenshots/` has 12 PNGs (`{en,pl}/{light,dark}/{main,zoom,settings}.png`). Open four of them:
- the dark ones are dark and the light ones light;
- the Polish ones say `Przytnij` and `Początek:`;
- the video area shows the test pattern, not black.

### Step 4: Social preview images and the touch icon

In the parent, after the children, with `QGuiApplication` and `QPainter` (offscreen is fine: `QT_QPA_PLATFORM=offscreen`):
- `site/public/apple-touch-icon.png`: `render_icon([180])` from `build_common`, written as is.
- `site/public/og-<lang>.png`, 1200×630, one per language:
  - background `#111215` (the site's dark `--bg`);
  - the icon (`render_icon([160])`) at (80, 80);
  - "Clipper Pro" in white, bold, 72 px, at (80, 330);
  - under it, the tagline in `#9aa0a6`, 34 px, wrapped at 560 px: EN `Cut video clips losslessly, in seconds.`, PL `Przycinaj wideo bez utraty jakości, w kilka sekund.`;
  - on the right, `<lang>/dark/main.png` scaled to 620 px wide, its left edge at x = 660, vertically centred, clipped by the image's right edge, with 12 px rounded corners.

  Use the system's default sans-serif. The fonts are not bundled for this.

**Verify**: open both OG images: the text isn't clipped and the screenshot is visible. `apple-touch-icon.png` is 180×180.

### Step 5: The head tags and their test

In `site/src/layouts/Base.astro`, add:
- `<meta property="og:image" content={new URL(url(`og-${locale}.png`), Astro.site)}>` (absolute URL);
- `og:image:width` 1200, `og:image:height` 630;
- `og:image:alt`: `t(locale, "meta.title")`;
- `<meta name="twitter:card" content="summary_large_image">`;
- `<link rel="apple-touch-icon" href={url("apple-touch-icon.png")}>`.

Extend `site/tests/built-html.test.mjs`: each page has an `og:image` whose URL ends with `/clipper-pro/og-<lang>.png`, and `dist/og-en.png`, `dist/og-pl.png` and `dist/apple-touch-icon.png` exist.

**Verify**: `cd site && npm run build && npm test` → all pass.

### Step 6: The refresh guide and the manual shot list

`docs/site-screenshots.md`:
- **Refresh:** the commands (translations build, then the script with the owner's clip). Suggest a clip of a few minutes with a clear sunset or landscape, 1080p H.264 from the owner's camera, so the gallery and the hero tell the same story. Commit the PNGs only after a run with the real clip, not the test pattern.
- **Manual shots**, each with exact steps and the target file:
  1. `explorer`, Windows 11, an English and a Polish system if available, otherwise one copied to both:
     - install the app with the installer and tick the Explorer menu option;
     - right-click a video → **Show more options** → the menu showing **Open in Clipper Pro**;
     - capture with Win+Shift+S, window region;
     - save to `site/src/assets/screenshots/<lang>/any/explorer.png`.
  2. `linux`, Debian 12 KDE Plasma (the owner's machine):
     - run the AppImage, open the clip, select a range;
     - capture the window with Spectacle;
     - save to `site/src/assets/screenshots/<lang>/any/linux.png` (en and pl from the app's language setting).
- **Later:** the cut-demo video loop. It is not on the site yet; when it comes, the hero keeps the interactive demo and the loop goes into the gallery.

**Verify**: the file exists; every path in it exists or is a target named in `site/src/data/screenshots.ts`.

### Step 7: The README's user section

Restructure `README.md`. Keep all existing text; this step adds and moves, it doesn't rewrite.
1. Under `# Clipper Pro`, add:
   - the one-sentence pitch;
   - `![Clipper Pro](site/src/assets/screenshots/en/dark/main.png)`. Use this only if the file exists; otherwise leave an HTML comment `<!-- screenshot: site/src/assets/screenshots/en/dark/main.png -->`.
   - a line: `Website and downloads: https://sygnator.github.io/clipper-pro/`
2. A new `## Download` section:
   - the three fixed links (`https://github.com/Sygnator/clipper-pro/releases/latest/download/ClipperPro-win64-setup.exe`, `…-win64-portable.zip`, `…-x86_64.AppImage`), each with one line on what it is;
   - the requirements (Windows 10 1809+ / 11 x64; Linux x86_64 with glibc 2.35+);
   - one line on checking `SHA256SUMS`.

   Take the wording from the site's `download.*` strings in `site/src/i18n/en.ts`, so the two stay alike.
3. Keep `## Features` and `### Keyboard shortcuts` where they are, after Download.
4. Move the "Status" quote, `## Getting started (Windows or Linux)` (running from source) and `## Development` under a single `## Development` heading. "Getting started" becomes `### Running from source`, and its `### Linux`, `### Settings` and `### Explorer menu (Windows)` move as follows:
   - `### Linux` (AppImage use) and `### Settings` and `### Explorer menu (Windows)` describe using the app, so they go **above** Development, under a new `## Using Clipper Pro`;
   - `### Running from source` and the former Development bullets go **under** Development.
5. `## Licences` and `### Name and logo` stay last.

**Verify**: `grep -n "^#" README.md` shows, in order:
- `# Clipper Pro`
- `## Download`
- `## Features`, `### Keyboard shortcuts`
- `## Using Clipper Pro`, `### Linux`, `### Settings`, `### Explorer menu (Windows)`
- `## Development`, `### Running from source`
- `## Licences`, `### Name and logo`

`git diff --stat README.md` shows mostly moved lines. Every relative link in the README still resolves (`LICENSE`, `docs/…`, `packaging/licenses`, `REBUILD_PLAN.md` …).

## Test plan

- `site/tests/built-html.test.mjs`: the `og:image`, `twitter:card` and touch-icon assertions (Step 5).
- The script is a tool, not shipped code; it gets no pytest test. Its blank-capture check (Step 3) is its self-test.
- The Python gate must stay unchanged; `scripts/` isn't on pyright's path, but ruff checks it.

## Done criteria

- [ ] `.venv\Scripts\python.exe -m ruff check .` and `-m ruff format --check .` are clean (including `scripts/site_screenshots.py`)
- [ ] `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` → 0 errors; `-m pytest -q` passes with unchanged counts
- [ ] a run on the generated test video writes 12 screenshots, 2 OG images and the touch icon, and exits 0
- [ ] `cd site && npm run check && npm run build && npm test` → 0 errors, all pass
- [ ] `docs/site-screenshots.md` exists; the README headings match Step 7
- [ ] the test-pattern screenshots are **not** left in the working tree for commit. Either the owner's clip was used, or the PNGs are deleted and the report says the gallery still shows placeholders. The OG images and touch icon may stay (regenerate them with the real clip later).
- [ ] `plans/README.md` status row updated

## STOP conditions

Stop and report back (do not improvise) if:
- The player's video sink gives no frame (`videoFrame().toImage()` stays null), or the video area is blank after compositing (report the platform and Qt version). Don't fall back to faking a frame, and never grab a desktop region.
- Building `MainWindow` needs arguments or calls that differ from the `run_gui` excerpt.
- `set_zoom`, `snap_check` or `SettingsDialog(settings, menu=None, parent=…)` don't exist as described.
- The README restructure would require deleting text (other than duplicated headings), or a relative link would break.
- Anything needs a change under `src/clipper/`.

## Maintenance notes

- **Refresh** the screenshots after visible UI changes and before each release that the site announces: run the script with the owner's clip, review the 12 PNGs, commit.
- **New shot:** add it to `site/src/data/screenshots.ts` (plan 030's manifest) and to the script's capture list; for a manual one, to `docs/site-screenshots.md`.
- **Reviewers:** the captures show no personal data. The window title shows the clip's file name, so choose a neutral one. The temporary settings file means the owner's real settings never change.
