---
status: accepted
---

# Ship Linux as an AppImage built on Ubuntu 22.04

We wrap the Nuitka standalone folder (ADR 0007) in an AppImage: the type2 static runtime and a pinned appimagetool 1.9.1 (`scripts/build_linux.py`), so the user needs no FUSE 2 library. It is built on the GitHub `ubuntu-22.04` runner, so glibc 2.35 is the ceiling (Debian 12+, Ubuntu 22.04+, Fedora 36+, Arch), and `scripts/check_glibc.py` fails the build if any bundled ELF file needs a newer `GLIBC_x.y` symbol. The layout is `usr/lib/clipper-pro/` (the Nuitka output, `ffmpeg/bin`, `ffmpeg/lib`, `licenses/`, the icon) and, at the AppDir root, `AppRun`, `clipper-pro.desktop`, `clipper-pro.png` and `.DirIcon`. `AppRun` sets no `LD_LIBRARY_PATH`: the binary finds its libraries through its rpath and FFmpeg through its `$ORIGIN/../lib` rpath, so Qt Multimedia's FFmpeg and ours never mix, and a child `ffmpeg` doesn't inherit Qt's libraries.

Libraries that must come from the user's system are removed when Nuitka copied them: the glibc family, GL/EGL/drm/gbm (driver-specific), core X11/xcb (must match the X server), fontconfig/freetype (must match the system's font configuration) and GLib (every desktop has it, and a bundled copy would clash with the GTK and theme plugins the desktop loads). The small xcb-util libraries that Qt 6's X11 plugin needs (`libxcb-cursor`, `-icccm`, `-image`, `-keysyms`, `-render-util`, `-util` and `libxkbcommon-x11`) are bundled instead, because desktops not built on Qt 6 often lack `libxcb-cursor0`; they get `$ORIGIN` as their rpath so they find each other. The release workflow checks with `ldd`, in Debian 12 and Arch containers that have a desktop's libraries, that the platform, multimedia, network and D-Bus libraries find everything. Every bundled `.so` that came from an Ubuntu package gets that package's copyright file copied into `licenses/` and listed in `licenses/bundled-system-libraries.txt`. An AppImage has no installer, so the applications-menu entry is written from Settings (plan 027), and there is no portable mode inside it: its app directory is read-only, and settings go to the XDG folders (ADR 0008 is unchanged). The AppImage is mounted, not unpacked, on each launch, so the intent of requirement A12 (no unpacking on every launch) holds. Every build must pass `--self-test` on the AppDir binary and on the AppImage itself, and the release workflow also runs it on Debian 12 and Arch containers.

## Considered options

- **Flatpak:** store distribution, but its sandbox complicates FFmpeg and file access. Possible later if wanted.
- **A tarball of the folder:** no menu integration and no single file.
- **Building in a Debian 11 container for glibc 2.31:** reaches older systems. The owner chose 2.35; revisit if a target machine is older.
- **linuxdeploy with its Qt plugin:** duplicates what Nuitka already bundles.

## Consequences

- When GitHub retires `ubuntu-22.04`, either build in a container with the same glibc or raise the baseline knowingly; `check_glibc.BASELINE`, this ADR and the README change together.
- appimagetool 1.9.1 and the type2 runtime 20251108 are tagged releases pinned by SHA-256 in `build_linux.py`. Update both together when a security fix lands in the runtime.
- The bundle carries many `system-*-copyright.txt` files; the licence review in `docs/release-checklist.md` covers them.
- The AppImage runs on X11 and, through XWayland, on Wayland, unless Nuitka's pyside6 plugin includes the Wayland platform plugin. Native Wayland is a possible follow-up.
