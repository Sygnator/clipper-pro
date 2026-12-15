# Release checklist

Run this on every release candidate, using the **built** app (`dist/ClipperPro/` or the installer) on a real Windows desktop, not from source. Copy the list into the release PR or issue and tick the boxes there. The automated suite covers everything else (`TEST_PLAN.md` §7 explains what it can't).

## Build

- [ ] `uv run python scripts/build_windows.py` finishes, and the built `ClipperPro.exe --self-test` passes (the script runs it).
- [ ] `CLIPPER_BUILT_APP=<full path>\dist\ClipperPro\ClipperPro.exe uv run pytest -m packaging` passes.
- [ ] The tag matches `version` in `pyproject.toml` as a PEP 440 version (`v1.1.0-beta.1` = `1.1.0b1`), and `uv lock` has been run after changing it. A pre-release version is published as a GitHub pre-release.
- [ ] `licenses/FFmpeg-source-offer.txt` has a working contact (GPL): the GitHub Issues page.
- [ ] Release notes are in `docs/releases/<tag>.md`, in English (a test checks this; the workflow publishes them; without the file GitHub generates notes).
- [ ] The ZIP and the installer pass an antivirus scan (for example VirusTotal). (N3)

### Before the first non-beta release (blocking)

- [ ] Clipper Pro's own licence (GPL-3.0-or-later) is in place: `LICENSE` at the root, `license` in `pyproject.toml`, `licenses\ClipperPro-NOTICE.txt` in the built app, the installer's licence page starts with Clipper Pro, and About names it. (`REBUILD_PLAN.md` §10, question 1)
- [ ] Someone qualified has reviewed the licence bundle (`REBUILD_PLAN.md` §8.4).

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

- [ ] **No console window flashes** while a video is probed, while keyframes and thumbnails load, or during Fast and Accurate cuts. (A8) Run `uv run python scripts/check_console_flash.py` (it checks `dist\ClipperPro`; pass another build folder as an argument) with every Clipper Pro window closed, and don't touch the desktop while it runs. The app window opens for about 12 seconds. It must end with `A8: PASS`: the control run must catch a console window, and the `--self-test` and GUI runs must show none. If the script can't run, check by eye instead: open a video with thumbnails on, then make a Fast and an Accurate cut, and watch for a black window.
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
- [ ] With the theme on "System", the app follows the system's dark mode, also when it changes while the app runs.

## Settings and About (Phase 5)

- [ ] **File → Settings…** (Ctrl+,) opens. It is disabled while a cut runs.
- [ ] Dark and Light apply at once, including the timeline and the missing-FFmpeg banner (rename the `ffmpeg` folder to see it).
- [ ] Changing the language offers a restart; after **Yes**, one window opens in the new language.
- [ ] Default cut mode Accurate: after a restart the mode list shows Accurate.
- [ ] Thumbnails on: after the restart the timeline shows them.
- [ ] The Explorer menu check in Settings adds and removes the entries (check with the `reg query` command above). It is ticked when this exe is registered.
- [ ] The portable ZIP writes its choices to `settings.ini` next to the exe and creates nothing under `%APPDATA%\ClipperPro`.
- [ ] **Help → About** shows the version, the FFmpeg version and build, and lists every file in `licenses\`; **Open the licences folder** and the links work.
- [ ] **Help → Open the log folder** opens the folder with today's log.
- [ ] **Help → Check for updates…** answers "You have the latest version" (or offers the newer release), also with the update check turned off in Settings.
- [ ] With the network off, **Help → Check for updates…** says it could not check, and a normal start shows nothing.
- [ ] Settings has **Tell me when a new version is available**, ticked by default.

## Closing and the Recycle Bin (issue #17)

- [ ] **File → Close video** (Ctrl+W) returns to the drop hint, and Explorer can then rename or delete the file.
- [ ] **Source to Recycle Bin** is unticked by default. Ticked, a successful cut moves the source to the Recycle Bin, the window returns to the drop hint, and **Show in folder** still selects the clip.
- [ ] With the box ticked, a cancelled or failed cut leaves the source where it was.
- [ ] Ticking the box in Settings ticks the one next to **Cut** at once and after a restart.

## Clip queue (issue #1)

Use a real 1–2 hour video.

- [ ] Queue 5 clips, two of them overlapping, and press **Cut all** in Fast mode: five playable files, `clip_01_…` to `clip_05_…`, are next to the source.
- [ ] The same in Accurate mode with **Save in a new folder**: the files are in `<name>_clips`, and the progress bar covers the whole run.
- [ ] Cancel during the third clip: the first two files exist, no `.clipper-part` file is left, and **Cut all** continues with the other three.
- [ ] Rename (F2), edit the range (double-click, then Esc) and remove (Del) work in the **Clips** panel, and Ctrl+L shows and hides it.
- [ ] The numbered bands on the timeline are readable in the light and dark themes and at 150% scaling, also where clips overlap.
- [ ] With **Source to Recycle Bin** ticked, the source is moved only after a run in which every clip was saved.
- [ ] Opening another video, closing the video and quitting ask first when some clips haven't been cut.

## Audio waveform (issue #2)

- [ ] **Settings → Show the audio waveform on the timeline** is unticked by default. Ticked, the waveform shows after the restart.
- [ ] On a 1–2 hour video the window stays responsive while the waveform fills in, also when the video is closed (Ctrl+W) before it is done.
- [ ] Opening the same video again shows the waveform at once.
- [ ] When zoomed and scrolled, the waveform lines up with the sound, and it is readable in both themes and at 150% scaling.

## Linux (Phase 6)

Run this on Debian 12 or newer (the owner's KDE Plasma) or in WSLg (`wsl --install -d Debian`; then `sudo apt install libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 fuse3 dbus-x11` if a library is missing), using the AppImage from the release workflow.

- [ ] The AppImage starts by double click and from a terminal.
- [ ] It plays and cuts an MKV in both modes (`REBUILD_PLAN.md` Phase 6 exit).
- [ ] In an X11 session (Debian 12 KDE's default), the window opens without installing `libxcb-cursor0`.
- [ ] The window and the task bar show the icon.
- [ ] The Settings applications-menu check adds and removes the menu entry and "Open with" for .mp4 and .mkv.
- [ ] Three files → Open with → one window.
- [ ] Show in folder selects the clip in Dolphin.
- [ ] **Source to trash** moves the source to the trash after a successful cut (Dolphin's Trash shows it).
- [ ] **Help → Check for updates…** answers (a real HTTPS request through the system OpenSSL).
- [ ] Settings → language → Restart reopens the AppImage.
- [ ] The theme follows the desktop's dark mode.
- [ ] The UI is in Polish on a Polish system.
- [ ] The logs are in `~/.local/state/ClipperPro/logs`.
- [ ] **Help → About** lists the licences, including `bundled-system-libraries.txt`.
