# Release checklist

Run this on every release candidate, using the **built** app (`dist/ClipperPro/` or the installer) on a real Windows desktop, not from source. Copy the list into the release PR or issue and tick the boxes there. The automated suite covers everything else (`TEST_PLAN.md` §7 explains what it can't).

## Build

- [ ] `uv run python scripts/build_windows.py` finishes, and the built `ClipperPro.exe --self-test` passes (the script runs it).
- [ ] `CLIPPER_BUILT_APP=<full path>\dist\ClipperPro\ClipperPro.exe uv run pytest -m packaging` passes.
- [ ] The tag matches `version` in `pyproject.toml` as a PEP 440 version (`v1.1.0-beta.1` = `1.1.0b1`), and `uv lock` has been run after changing it. A pre-release version is published as a GitHub pre-release.
- [ ] `licenses/FFmpeg-source-offer.txt` has a working contact (GPL), and, before the first non-test release, someone qualified has reviewed the licence bundle (`REBUILD_PLAN.md` §8.4).
- [ ] Release notes are in `docs/releases/<tag>.md` (the workflow publishes them; without the file GitHub generates notes).
- [ ] The ZIP and the installer pass an antivirus scan (for example VirusTotal). (N3)

## Parity (`REBUILD_PLAN.md` Appendix B)

1. [ ] Open via the dialog and via a drop, using a path with spaces and Polish characters.
2. [ ] The duration shows and the range is [0, duration].
3. [ ] The default output is `clip_<name>` in the source folder.
4. [ ] The handles and both time formats with a comma decimal work.
5. [ ] Typing start=20 and end=30 on a 0–10 s file gives the correct (clamped) range.
6. [ ] Save as works.
7. [ ] The overwrite prompt appears.
8. [ ] The Fast cut completes with progress and a success message naming the path.
9. [ ] Cancelling mid-cut leaves no file and shows no error.
10. [ ] A corrupt input shows the stderr tail.
11. [ ] With the `ffmpeg` folder renamed, a non-blocking banner names the places searched.
12. [ ] The UI is in Polish on a Polish system.

## Desktop integration (Phase 4)

- [ ] **No console window flashes** while a video is probed, while keyframes and thumbnails load, or during Fast and Accurate cuts. (A8)
- [ ] The installer runs without an admin prompt, adds a Start menu entry and, with the Explorer task ticked, adds "Open in Clipper Pro" for .mp4 .mov .mkv .avi .webm .m4v. On Windows 11 the entry is under "Show more options". (N3)
- [ ] "Open with" lists Clipper Pro for those types, without becoming the default player.
- [ ] Selecting 3 videos and choosing "Open in Clipper Pro" opens exactly **one** window, which shows the file you right-clicked. Try right-clicking the first, middle and last of them. (F19)
- [ ] Opening a video from Explorer while a cut is running doesn't interrupt the cut; the status line says why the file wasn't opened.
- [ ] Starting the app again from the Start menu brings the open window to the front instead of opening a second one.
- [ ] The portable ZIP runs from a folder with spaces in its name, keeps settings, cache and logs next to the exe, and `ClipperPro.exe --register-explorer` / `--unregister-explorer` add and remove the menu entries.
- [ ] Uninstalling leaves no `ClipperPro` keys under `HKCU\Software\Classes` (check with `reg query HKCU\Software\Classes /s /f ClipperPro`).

## Environment (N3)

- [ ] At 150% display scaling the window, timeline and icons are sharp.
- [ ] A video on a network share opens, plays and cuts.
- [ ] A 4K HEVC video plays and cuts.
- [ ] The app follows the system's dark mode (from Phase 5).
