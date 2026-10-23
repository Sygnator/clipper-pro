from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from tests.support.phase import require

locate_mod = require("clipper.core.ffmpeg.locate", phase=1)
locate, candidate_dirs = locate_mod.locate, locate_mod.candidate_dirs
EXE = ".exe" if sys.platform == "win32" else ""


def fake_tools(directory: Path, *names: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for name in names or ("ffmpeg", "ffprobe"):
        exe = directory / f"{name}{EXE}"
        exe.write_bytes(b"")
        exe.chmod(0o755)
    return directory


@pytest.mark.req("A10", "F14")
@pytest.mark.parametrize(
    ("platform", "expected"), [("win32", "ffmpeg.exe"), ("linux", "ffmpeg"), ("darwin", "ffmpeg")]
)
def test_executable_name_follows_platform(platform: str, expected: str) -> None:
    assert locate_mod.executable_name("ffmpeg", platform) == expected


@pytest.mark.req("F14")
def test_candidate_dirs_order(tmp_path: Path) -> None:
    app = tmp_path / "app"
    custom = tmp_path / "custom"
    assert candidate_dirs(app, {locate_mod.ENV_VAR: str(custom)}) == [
        custom,
        custom / "bin",
        app / "ffmpeg",
        app / "ffmpeg" / "bin",
        app / "vendor" / "ffmpeg" / "bin",
    ]
    assert candidate_dirs(app, {})[0] == app / "ffmpeg"
    assert locate_mod.ENV_VAR == "CLIPPER_FFMPEG_DIR"


@pytest.mark.req("F14")
def test_first_directory_with_both_binaries_wins(tmp_path: Path) -> None:
    only_ffmpeg = fake_tools(tmp_path / "a", "ffmpeg")
    both = fake_tools(tmp_path / "b")
    also_both = fake_tools(tmp_path / "c")
    result = locate([only_ffmpeg, both, also_both], path_env="")
    assert result.tools is not None
    assert result.tools.ffmpeg == both / f"ffmpeg{EXE}"
    assert result.tools.ffprobe == both / f"ffprobe{EXE}"


@pytest.mark.req("F14")
def test_bundled_binaries_beat_path(tmp_path: Path) -> None:
    bundled = fake_tools(tmp_path / "app" / "ffmpeg")
    on_path = fake_tools(tmp_path / "path")
    result = locate(candidate_dirs(tmp_path / "app", {}), path_env=str(on_path))
    assert result.tools.ffmpeg.parent == bundled


@pytest.mark.req("F14")
def test_falls_back_to_path(tmp_path: Path) -> None:
    on_path = fake_tools(tmp_path / "path dir")
    result = locate(
        [tmp_path / "missing"], path_env=os.pathsep.join([str(tmp_path / "nope"), str(on_path)])
    )
    assert result.tools is not None
    assert result.tools.ffmpeg.parent == on_path
    assert result.tools.ffprobe.parent == on_path


@pytest.mark.req("F14")
def test_never_mixes_bundled_ffmpeg_with_path_ffprobe(tmp_path: Path) -> None:
    half = fake_tools(tmp_path / "bundle", "ffmpeg")
    on_path = fake_tools(tmp_path / "path")
    result = locate([half], path_env=str(on_path))
    assert result.tools.ffmpeg.parent == on_path


@pytest.mark.req("F14")
def test_current_directory_is_never_searched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """shutil.which() on Windows looks in the CWD first; locate() must not (planted binaries)."""
    monkeypatch.chdir(fake_tools(tmp_path / "cwd"))
    result = locate([], path_env=str(tmp_path / "empty"))
    assert result.tools is None


@pytest.mark.req("A10", "F13")
def test_not_found_reports_every_place_searched(tmp_path: Path) -> None:
    dirs = [tmp_path / "x", tmp_path / "y"]
    result = locate(dirs, path_env=str(tmp_path / "empty"))
    assert result.tools is None
    assert result.searched == (str(dirs[0]), str(dirs[1]), "PATH")


@pytest.mark.req("A10", "F13")
def test_found_result_lists_what_was_checked_so_far(tmp_path: Path) -> None:
    good = fake_tools(tmp_path / "good")
    result = locate([tmp_path / "bad", good], path_env="")
    assert result.searched == (str(tmp_path / "bad"), str(good))


@pytest.mark.req("F14")
@pytest.mark.parametrize(
    ("banner", "expected"),
    [
        ("ffmpeg version 8.1.2-essentials_build-www.gyan.dev Copyright (c) 2000-2026", (8, 1)),
        ("ffmpeg version n7.1-153-gaeb8631048-20250101 Copyright (c) 2000-2024", (7, 1)),
        ("ffmpeg version 6.0 Copyright (c) 2000-2023 the FFmpeg developers", (6, 0)),
        ("ffmpeg version 4.4.2-0ubuntu0.22.04.1 Copyright (c) 2000-2021", (4, 4)),
        ("ffmpeg version N-118000-g1234abcd Copyright (c) 2000-2025", None),
        ("ffmpeg version 2025-01-01-git-abcdef-full_build-www.gyan.dev", None),
        ("garbage", None),
    ],
)
def test_parse_ffmpeg_version(banner: str, expected) -> None:
    assert locate_mod.parse_ffmpeg_version(banner + "\nbuilt with gcc\n") == expected


@pytest.mark.req("F14")
@pytest.mark.parametrize(
    ("version", "ok"),
    [((8, 1), True), ((6, 0), True), ((5, 1), False), ((4, 4), False), (None, True)],
)
def test_supported_versions(version, ok: bool) -> None:
    """Major >= 6 is required; unversioned git builds are given the benefit of the doubt."""
    assert locate_mod.is_supported_version(version) is ok
