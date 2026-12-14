from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

paths = require("clipper.platform.paths", phase=1)


@pytest.mark.req("F14")
def test_app_dir_when_frozen_is_the_executable_folder(tmp_path: Path) -> None:
    exe = tmp_path / "Clipper Pro" / "ClipperPro.exe"
    assert (
        paths.resolve_app_dir(frozen=True, executable=exe, package_dir=tmp_path / "ignored")
        == exe.parent
    )


@pytest.mark.req("F14")
def test_app_dir_in_development_is_the_repo_root(tmp_path: Path) -> None:
    package = tmp_path / "repo" / "src" / "clipper"
    assert (
        paths.resolve_app_dir(frozen=False, executable=Path("python"), package_dir=package)
        == tmp_path / "repo"
    )


@pytest.mark.phase(5)
@pytest.mark.req("F23")
def test_portable_mode_is_signalled_by_settings_ini(tmp_path: Path) -> None:
    assert paths.PORTABLE_MARKER == "settings.ini"
    assert not paths.is_portable(tmp_path)
    (tmp_path / "settings.ini").write_text("")
    assert paths.is_portable(tmp_path)
    (tmp_path / "settings.ini").unlink()
    (tmp_path / "settings.ini").mkdir()  # a folder of that name does not count
    assert not paths.is_portable(tmp_path)


@pytest.mark.phase(5)
@pytest.mark.req("F23")
@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_portable_dirs_live_next_to_the_executable(tmp_path: Path, platform: str) -> None:
    (tmp_path / "settings.ini").write_text("")
    dirs = paths.data_dirs(tmp_path, platform=platform, env={}, home=tmp_path / "home")
    assert dirs.settings_file == tmp_path / "settings.ini"
    assert dirs.cache_dir == tmp_path / "cache"
    assert dirs.log_dir == tmp_path / "logs"


@pytest.mark.phase(5)
@pytest.mark.req("F23")
def test_installed_dirs_on_windows(tmp_path: Path) -> None:
    env = {"APPDATA": str(tmp_path / "Roaming"), "LOCALAPPDATA": str(tmp_path / "Local")}
    dirs = paths.data_dirs(tmp_path / "app", platform="win32", env=env, home=tmp_path / "home")
    assert dirs.settings_file == tmp_path / "Roaming" / "ClipperPro" / "settings.ini"
    assert dirs.cache_dir == tmp_path / "Local" / "ClipperPro" / "cache"
    assert dirs.log_dir == tmp_path / "Local" / "ClipperPro" / "logs"


@pytest.mark.phase(6)
@pytest.mark.req("F23", "F25")
def test_installed_dirs_on_linux_follow_xdg(tmp_path: Path) -> None:
    home = tmp_path / "home"
    dirs = paths.data_dirs(tmp_path / "app", platform="linux", env={}, home=home)
    assert dirs.settings_file == home / ".config" / "ClipperPro" / "settings.ini"
    assert dirs.cache_dir == home / ".cache" / "ClipperPro"
    assert dirs.log_dir == home / ".local" / "state" / "ClipperPro" / "logs"
    env = {
        "XDG_CONFIG_HOME": str(tmp_path / "cfg"),
        "XDG_CACHE_HOME": str(tmp_path / "cch"),
        "XDG_STATE_HOME": str(tmp_path / "st"),
    }
    dirs = paths.data_dirs(tmp_path / "app", platform="linux", env=env, home=home)
    assert dirs.settings_file == tmp_path / "cfg" / "ClipperPro" / "settings.ini"
    assert dirs.cache_dir == tmp_path / "cch" / "ClipperPro"
    assert dirs.log_dir == tmp_path / "st" / "ClipperPro" / "logs"


@pytest.mark.req("F27")
def test_data_home_follows_xdg(tmp_path: Path) -> None:
    assert paths.data_home({}, tmp_path / "home") == tmp_path / "home" / ".local" / "share"
    env = {"XDG_DATA_HOME": str(tmp_path / "x")}
    assert paths.data_home(env, tmp_path / "home") == tmp_path / "x"
