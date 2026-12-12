# Website screenshots

The gallery on the website (`site/`) shows screenshots from `site/src/assets/screenshots/<language>/<theme>/<name>.png`. A missing file shows a placeholder. Most are rendered by a script from the real app; two are taken by hand.

## Refresh the rendered shots

```sh
uv run python scripts/translations.py build
uv run python scripts/site_screenshots.py path\to\clip.mp4
```

(Without `uv`: `.venv\Scripts\python.exe` in place of `uv run python`.)

The script starts the app four times (light and dark, English and Polish) with a temporary settings file, so your own settings are not touched. It opens the clip, selects a range and writes `main.png`, `zoom.png` and `settings.png` for each combination: 12 PNGs. It then renders `site/public/og-en.png`, `site/public/og-pl.png` and `site/public/apple-touch-icon.png`. FFmpeg comes from `vendor/ffmpeg` (`scripts/fetch_ffmpeg.py`) or from `CLIPPER_FFMPEG_DIR`.

Options: `--start`, `--end` and `--playhead`, in seconds (defaults 12.5, 41.0 and 31.24). Choose a playhead that is not a keyframe, and a start between two keyframes, so the zoomed shot shows the dashed "fast cut starts here" line.

Qt's `QVideoWidget` draws on its own native surface, so the window grab does not contain the picture. The script paints the frame the app's player is showing over the video area. It never captures the screen, so nothing from your desktop can end up in a shot. It stops with `the video area is blank` if it can't get a real frame.

**Which clip.** Use your own footage: a few minutes with a clear sunset or landscape, 1080p H.264 from your camera, so the gallery and the hero tell the same story. Give the file a neutral name, because the window shows it. Keep the clip outside the repository (or in the ignored `build/`).

Commit the PNGs only after a run with the real clip, not the generated test pattern. Check all 12: the dark ones are dark, the Polish ones say `Przytnij` and `Początek:`, and the video area shows the picture. Regenerate the OG images and the icon at the same time.

## Manual shots

These two are not themed, so each goes in an `any` folder.

1. `explorer`, on Windows 11 (an English and a Polish system if available, otherwise copy one to both):
   - install the app with the installer and tick the Explorer menu option;
   - right-click a video, then **Show more options**, so the menu shows **Open in Clipper Pro**;
   - capture with Win+Shift+S, window region;
   - save to `site/src/assets/screenshots/en/any/explorer.png` and `.../pl/any/explorer.png`.
2. `linux`, on Debian 12 with KDE Plasma:
   - run the AppImage, open the clip and select a range;
   - capture the window with Spectacle;
   - save to `site/src/assets/screenshots/en/any/linux.png` and `.../pl/any/linux.png` (set the language in the app's Settings for each).

The names and captions are in `site/src/data/screenshots.ts`.

## Later

A short video loop of a cut. It is not on the site yet. When it comes, the hero keeps the interactive demo and the loop goes into the gallery.
