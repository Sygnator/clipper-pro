"""Smoke tests for a built application folder. Run by the release workflow with
CLIPPER_BUILT_APP pointing at ClipperPro.exe (Windows) or the AppImage (Linux)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.packaging, pytest.mark.phase(4)]


@pytest.fixture(scope="module")
def app() -> Path:
    value = os.environ.get("CLIPPER_BUILT_APP")
    if not value:
        pytest.skip("CLIPPER_BUILT_APP not set (only the release workflow builds the app)")
    return Path(value)


@pytest.mark.req("F24", "A12")
def test_built_app_passes_self_test(app: Path, tmp_path: Path) -> None:
    proc = subprocess.run([str(app), "--self-test"], capture_output=True, timeout=300, cwd=tmp_path)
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
