"""Build the Linux AppImage (REBUILD_PLAN §6 Phase 6, ADR 0009).

    uv run python scripts/build_linux.py [--skip-compile]

1. Compile the translations and draw the icon (clipper-pro.png, 256 px).
2. Compile packaging/ClipperPro.py with Nuitka into a standalone folder.
3. Assemble build/AppDir: the app in usr/lib/clipper-pro/ with FFmpeg (bin/ and lib/), the
   licences and the icon; AppRun, the .desktop file and the icon at the root.
4. Bundle the small xcb-util libraries Qt's X11 plugin needs, remove libraries that must come
   from the user's system, and record the licences of the system libraries that stay bundled.
5. Check the glibc ceiling (2.35) and run the app's --self-test from the AppDir.
6. Pack dist/ClipperPro-x86_64.AppImage with the pinned appimagetool and runtime.
7. Run --self-test on the AppImage itself.

Needs Ubuntu 22.04 (the glibc baseline) with patchelf, binutils and the Qt runtime libraries
installed; see .github/workflows/release.yml for the list.

--skip-compile reuses the last Nuitka output, for iterating on steps 3-7.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import check_glibc
from build_common import (
    BUILD,
    DIST,
    FFMPEG,
    LINUX_APPIMAGE,
    REPO_ROOT,
    compile_translations,
    copy_licences,
    nuitka_command,
    project_version,
    render_icon,
    run,
    self_test,
    step,
)
from fetch_ffmpeg import download

from clipper import APP_ID
from clipper.platform.desktop_entry_linux import entry_text

APP_DIR = BUILD / "AppDir"
APP = APP_DIR / "usr" / "lib" / APP_ID
BINARY_NAME = "ClipperPro"
NUITKA_OUT = BUILD / "nuitka-linux"
NUITKA_DIST = NUITKA_OUT / "ClipperPro.dist"
ICON = BUILD / "icon" / f"{APP_ID}.png"
TOOLS = BUILD / "appimage-tools"

# Pinned releases (tagged, unlike BtbN's autobuilds): (url, sha256, file name).
APPIMAGETOOL = (
    "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage",
    "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0",
    "appimagetool-x86_64.AppImage",
)
RUNTIME = (
    "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64",
    "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d",
    "runtime-x86_64",
)

# Libraries that must come from the user's system (ADR 0009): glibc, driver-specific GL,
# core X11 (must match the X server), font libraries (must match the system's fontconfig) and
# GLib (every desktop has it; a second copy would clash with the system's GTK and theme plugins).
HOST_LIBRARIES = (
    "libc.so*", "libm.so*", "libdl.so*", "libpthread.so*", "librt.so*", "libresolv.so*",
    "ld-linux*.so*",
    "libGL.so*", "libGLX*.so*", "libGLdispatch.so*", "libEGL.so*", "libOpenGL.so*",
    "libdrm.so*", "libgbm.so*",
    "libX11.so*", "libX11-xcb.so*", "libxcb.so*",
    "libfontconfig.so*", "libfreetype.so*",
    "libglib-2.0.so*", "libgobject-2.0.so*", "libgio-2.0.so*",
    "libgmodule-2.0.so*", "libgthread-2.0.so*",
)  # fmt: skip

# Bundled on purpose (ADR 0009): Qt 6's X11 platform plugin needs them, desktops not built on
# Qt 6 often lack them (libxcb-cursor0 especially), and they are small with stable ABIs.
XCB_UTIL_LIBRARIES = (
    "libxcb-cursor.so.0", "libxcb-icccm.so.4", "libxcb-image.so.0", "libxcb-keysyms.so.1",
    "libxcb-render-util.so.0", "libxcb-util.so.1", "libxkbcommon-x11.so.0",
)  # fmt: skip
SYSTEM_LIBRARY_DIRS = (Path("/usr/lib/x86_64-linux-gnu"), Path("/lib/x86_64-linux-gnu"))

APP_RUN = f"""#!/bin/sh
# Starts Clipper Pro from the AppImage's mount point. No LD_LIBRARY_PATH on purpose:
# the app finds its libraries through its rpath and FFmpeg through $ORIGIN/../lib, so
# Qt's FFmpeg and the bundled one never mix (ADR 0009, REBUILD_PLAN §8.5).
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/{APP_ID}/{BINARY_NAME}" "$@"
"""


# ---------------------------------------------------------------------- 1. inputs
def draw_png(target: Path) -> None:
    step(f"Drawing the icon into {target.relative_to(REPO_ROOT)}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(render_icon((256,))[0][1])


# ---------------------------------------------------------------------- 2. compile
def compile_app(version: str) -> None:
    step("Compiling with Nuitka (this takes a while)")
    run(nuitka_command(version, NUITKA_OUT, BINARY_NAME))


# ---------------------------------------------------------------------- 3. assemble
def assemble() -> None:
    step(f"Assembling {APP_DIR.relative_to(REPO_ROOT)}")
    if not (NUITKA_DIST / BINARY_NAME).is_file():
        sys.exit(f"{NUITKA_DIST / BINARY_NAME} is missing; run without --skip-compile")
    if not (FFMPEG / "bin" / "ffmpeg").is_file():
        sys.exit("vendor/ffmpeg is missing; run: uv run python scripts/fetch_ffmpeg.py")
    if APP_DIR.exists():
        shutil.rmtree(APP_DIR)
    shutil.copytree(NUITKA_DIST, APP)
    # The shared build finds its libraries through $ORIGIN/../lib: keep bin/ and lib/ side by
    # side, and keep the .so version symlinks as symlinks.
    shutil.copytree(FFMPEG / "bin", APP / "ffmpeg" / "bin", symlinks=True)
    shutil.copytree(FFMPEG / "lib", APP / "ffmpeg" / "lib", symlinks=True)
    copy_licences(APP)
    for icon in (APP / f"{APP_ID}.png", APP_DIR / f"{APP_ID}.png", APP_DIR / ".DirIcon"):
        shutil.copy2(ICON, icon)
    # The same entry Settings writes into the applications menu, with AppRun's binary name.
    (APP_DIR / f"{APP_ID}.desktop").write_text(
        entry_text(BINARY_NAME), encoding="utf-8", newline="\n"
    )
    app_run = APP_DIR / "AppRun"
    app_run.write_text(APP_RUN, encoding="utf-8", newline="\n")
    app_run.chmod(0o755)
    if (APP / "settings.ini").exists():  # no portable mode inside an AppImage
        sys.exit("settings.ini must not be in the AppImage")


# ---------------------------------------------------------------------- 4. libraries
def bundle_xcb_util() -> None:
    step("Bundling the xcb-util libraries Qt's X11 plugin needs")
    xcb_qpa = next(APP.rglob("libQt6XcbQpa.so.6"), None)
    if xcb_qpa is None:
        sys.exit("libQt6XcbQpa.so.6 is not in the Nuitka output")
    target_dir = xcb_qpa.parent
    for name in XCB_UTIL_LIBRARIES:
        source = next((d / name for d in SYSTEM_LIBRARY_DIRS if (d / name).exists()), None)
        if source is None:
            sys.exit(
                f"{name} is missing on the build machine; "
                "install the xcb-util packages (see release.yml)"
            )
        shutil.copy2(source.resolve(), target_dir / name)
        # $ORIGIN lets the bundled libraries find each other (libxcb-cursor needs libxcb-image,
        # libxcb-render-util and libxcb-util).
        run(["patchelf", "--set-rpath", "$ORIGIN", target_dir / name])
        print(f"   bundled {name}")


def bundled_files(pattern: str = "*") -> Iterator[Path]:
    """Every file and symlink under the app folder that matches ``pattern``, except under
    ffmpeg/: FFmpeg's libraries are its own build, not the system's."""
    ffmpeg = APP / "ffmpeg"
    for path in sorted(APP.rglob(pattern)):
        if ffmpeg not in path.parents and (path.is_file() or path.is_symlink()):
            yield path


def prune_host_libraries() -> None:
    step("Removing libraries that must come from the user's system")
    for path in bundled_files():
        if any(fnmatch.fnmatch(path.name, pattern) for pattern in HOST_LIBRARIES):
            print(f"   removed {path.relative_to(APP)}")
            path.unlink()


def owning_package(library_name: str) -> str | None:
    """The Ubuntu package that ships a library of this file name, or None when no package
    does (Qt and PySide6 from the wheel, Python).

    dpkg doesn't know the bundled copy's own path (it is under build/AppDir), so look the
    library up by file name: Nuitka keeps the soname, which the package lists.
    """
    proc = subprocess.run(
        ["dpkg", "-S", f"*/{library_name}"], capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        return None
    for line in proc.stdout.splitlines():
        # "<package>[:arch]: <path>"; skip "diversion by ..." lines
        if line.startswith("diversion by") or ":" not in line:
            continue
        return line.split(":", 1)[0].strip() or None
    return None


def record_system_licences() -> None:
    """Copy the copyright file of every Ubuntu package whose library ended up in the bundle."""
    step("Recording the licences of bundled system libraries")
    licences = APP / "licenses"
    packages: dict[str, str] = {}  # library file name -> package
    for path in bundled_files("*.so*"):
        if path.is_symlink():
            continue  # the versioned file it points to is listed instead
        package = owning_package(path.name)
        if package is None:
            continue
        copyright_file = Path("/usr/share/doc") / package / "copyright"
        if not copyright_file.is_file():
            continue
        shutil.copy2(copyright_file, licences / f"system-{package}-copyright.txt")
        packages[path.name] = package
    lines = [
        "These libraries were copied from Ubuntu 22.04 packages; each package's copyright "
        "file is next to this list.",
        "",
        *(f"{name} — {package}" for name, package in sorted(packages.items())),
    ]
    (licences / "bundled-system-libraries.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"   {len(packages)} libraries from {len(set(packages.values()))} packages")


# ---------------------------------------------------------------------- 5. verify
def check_glibc_ceiling() -> None:
    step(f"Checking the glibc ceiling ({check_glibc.BASELINE[0]}.{check_glibc.BASELINE[1]})")
    if not check_glibc.report(APP_DIR):
        sys.exit("Some files need a newer glibc than the baseline")


# ---------------------------------------------------------------------- 6. pack
def fetch_tool(url: str, sha256: str, name: str) -> Path:
    target = TOOLS / name
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == sha256:
        return target
    step(f"Downloading {name}")
    TOOLS.mkdir(parents=True, exist_ok=True)
    digest = download(url, target)
    if digest != sha256:
        target.unlink(missing_ok=True)
        sys.exit(f"{name}: SHA-256 is {digest}, expected {sha256}")
    target.chmod(0o755)
    return target


def make_appimage() -> Path:
    appimagetool = fetch_tool(*APPIMAGETOOL)
    runtime = fetch_tool(*RUNTIME)
    DIST.mkdir(exist_ok=True)
    target = DIST / LINUX_APPIMAGE
    step(f"Packing {target.relative_to(REPO_ROOT)}")
    target.unlink(missing_ok=True)
    # The runner has no FUSE, so appimagetool (itself an AppImage) must extract and run.
    env = {**os.environ, "ARCH": "x86_64", "APPIMAGE_EXTRACT_AND_RUN": "1"}
    run([appimagetool, "--runtime-file", runtime, APP_DIR, target], env=env)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-compile", action="store_true", help="reuse the last Nuitka output")
    args = parser.parse_args()
    if not sys.platform.startswith("linux"):
        sys.exit("This script builds the Linux AppImage; run it on Linux.")

    version = project_version()
    print(f"Clipper Pro {version}")
    compile_translations()
    draw_png(ICON)
    if not args.skip_compile:
        compile_app(version)
    assemble()
    bundle_xcb_util()
    prune_host_libraries()
    record_system_licences()
    check_glibc_ceiling()
    self_test(APP / BINARY_NAME, str(APP / "ffmpeg"))
    appimage = make_appimage()
    self_test(appimage, f"/usr/lib/{APP_ID}/ffmpeg/", {"APPIMAGE_EXTRACT_AND_RUN": "1"})
    step("Done")
    print(f"   {appimage.relative_to(REPO_ROOT)}  ({appimage.stat().st_size / 2**20:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
