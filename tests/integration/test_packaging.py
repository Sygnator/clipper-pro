"""Smoke tests for a built application folder. Run by the release workflow with
CLIPPER_BUILT_APP pointing at ClipperPro.exe (Windows) or the AppImage (Linux)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from clipper.platform.desktop_entry_linux import entry_text

pytestmark = [pytest.mark.packaging, pytest.mark.phase(4)]

ROOT = Path(__file__).resolve().parents[2]
linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="AppImage checks")
# The libraries the AppImage bundles for Qt's X11 plugin, as ADR 0009 names them. A second
# copy of scripts/build_linux.py's list on purpose: the test checks the build against the
# decision, so dropping one from the build fails here instead of passing silently.
XCB_UTIL_LIBRARIES = (
    "libxcb-cursor.so.0", "libxcb-icccm.so.4", "libxcb-image.so.0", "libxcb-keysyms.so.1",
    "libxcb-render-util.so.0", "libxcb-util.so.1", "libxkbcommon-x11.so.0",
)  # fmt: skip


@pytest.fixture(scope="module")
def app() -> Path:
    value = os.environ.get("CLIPPER_BUILT_APP")
    if not value:
        pytest.skip("CLIPPER_BUILT_APP not set (only the release workflow builds the app)")
    return Path(value)


@pytest.mark.req("F24", "A12")
def test_built_app_passes_self_test(app: Path, tmp_path: Path) -> None:
    env = {**os.environ, "APPIMAGE_EXTRACT_AND_RUN": "1"}  # the runner has no FUSE
    proc = subprocess.run(
        [str(app), "--self-test"], capture_output=True, timeout=300, cwd=tmp_path, env=env
    )
    assert proc.returncode == 0, proc.stdout.decode(errors="replace") + proc.stderr.decode(
        errors="replace"
    )


@pytest.mark.req("F24", "A12")
@pytest.mark.skipif(sys.platform != "win32", reason="folder layout check is for the Windows build")
def test_folder_build_layout(app: Path) -> None:
    root = app.parent
    assert (root / "ffmpeg" / "ffmpeg.exe").is_file()
    assert (root / "ffmpeg" / "ffprobe.exe").is_file()
    licences = root / "licenses"
    assert licences.is_dir()
    names = {p.name.lower() for p in licences.iterdir()}
    assert any("gpl" in n for n in names), names
    assert any("lgpl" in n for n in names), names
    assert any("ffmpeg" in n for n in names), names
    assert "clipperpro-notice.txt" in names, names
    assert not (root / "settings.ini").exists()  # only the portable ZIP ships the marker


@pytest.fixture(scope="module")
def appimage_root(app: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The AppImage unpacked once for the module's tests: its squashfs-root folder."""
    target = tmp_path_factory.mktemp("appimage")
    env = {**os.environ, "APPIMAGE_EXTRACT_AND_RUN": "1"}
    proc = subprocess.run(
        [str(app), "--appimage-extract"], capture_output=True, timeout=300, cwd=target, env=env
    )
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")
    return target / "squashfs-root"


@linux_only
@pytest.mark.req("F24", "A12", "F28")
def test_appimage_layout(appimage_root: Path) -> None:
    root = appimage_root
    folder = root / "usr" / "lib" / "clipper-pro"
    assert (folder / "ClipperPro").is_file()
    assert (folder / "ffmpeg" / "bin" / "ffmpeg").is_file()
    assert (folder / "ffmpeg" / "bin" / "ffprobe").is_file()
    assert list((folder / "ffmpeg" / "lib").glob("libavcodec.so*"))
    assert (folder / "clipper-pro.png").is_file()
    app_run = root / "AppRun"
    assert os.access(app_run, os.X_OK)
    commands = [
        line
        for line in app_run.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    ]
    assert not any("LD_LIBRARY_PATH" in line for line in commands), commands
    assert (root / "clipper-pro.desktop").read_text(encoding="utf-8") == entry_text("ClipperPro")
    licences = folder / "licenses"
    assert licences.is_dir()
    names = {p.name.lower() for p in licences.iterdir()}
    assert any("gpl" in n for n in names), names
    assert any("lgpl" in n for n in names), names
    assert any("ffmpeg" in n for n in names), names
    assert "clipperpro-notice.txt" in names, names
    assert "bundled-system-libraries.txt" in names, names
    for name in XCB_UTIL_LIBRARIES:
        assert list(folder.rglob(name)), name
    listed = (licences / "bundled-system-libraries.txt").read_text(encoding="utf-8")
    assert "libxcb-cursor.so.0" in listed
    assert not (folder / "settings.ini").exists()  # no portable mode inside an AppImage


@linux_only
@pytest.mark.req("F24", "A12", "F28")
def test_appimage_needs_at_most_glibc_2_35(appimage_root: Path) -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_glibc  # pyright: ignore[reportMissingImports]

    assert check_glibc.BASELINE == (2, 35)  # ADR 0009
    assert check_glibc.report(appimage_root)  # prints the files that need more


@linux_only
@pytest.mark.req("F28")
def test_the_appimage_opens_a_window(app: Path, tmp_path: Path) -> None:
    if not os.environ.get("DISPLAY"):
        pytest.skip("needs an X display (CI runs the packaging tests under xvfb-run)")
    env = {
        **os.environ,
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "QT_QPA_PLATFORM": "xcb",
        "APPIMAGE_EXTRACT_AND_RUN": "1",
    }
    stderr_file = tmp_path / "stderr.txt"  # a file, so a chatty app can't fill a pipe
    with stderr_file.open("wb") as err:
        proc = subprocess.Popen(
            [str(app)], env=env, stdout=subprocess.DEVNULL, stderr=err, cwd=tmp_path
        )
    logs = tmp_path / "state" / "ClipperPro" / "logs"
    log_text = ""
    shown = False
    deadline = time.monotonic() + 60
    try:
        while time.monotonic() < deadline and proc.poll() is None:
            log_text = "\n".join(p.read_text(errors="replace") for p in logs.glob("*"))
            if "window shown" in log_text:
                shown = True
                break
            time.sleep(0.5)
        running = proc.poll() is None
        if running:
            proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
    detail = f"log:\n{log_text}\nstderr:\n{stderr_file.read_text(errors='replace')}"
    assert shown, "no 'window shown' in the log within 60 s\n" + detail
    assert running, "the app exited by itself\n" + detail
