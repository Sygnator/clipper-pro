from __future__ import annotations

import pytest

from tests.support.phase import require

cli = require("clipper.main", phase=4)


@pytest.mark.req("F19")
def test_several_files_on_the_command_line() -> None:
    assert cli.parse_args([]).files == []
    assert cli.parse_args(["a.mp4", "b film.mkv"]).files == ["a.mp4", "b film.mkv"]


@pytest.mark.req("F20")
def test_register_and_unregister_are_exclusive() -> None:
    assert cli.parse_args(["--register-explorer"]).register_explorer
    assert cli.parse_args(["--unregister-explorer"]).unregister_explorer
    with pytest.raises(SystemExit):
        cli.parse_args(["--register-explorer", "--unregister-explorer"])


@pytest.mark.req("F20")
def test_the_python_interpreter_is_never_registered() -> None:
    """From a source tree the exe would be python.exe, which can't open a video."""
    assert cli.main(["--register-explorer"]) == 2


@pytest.mark.req("F14")
def test_built_app_uses_the_real_exe_folder(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """In the Nuitka build sys.executable is an 8.3 path to a python.exe that doesn't exist."""
    exe = tmp_path / "Clipper Pro" / "ClipperPro.exe"
    monkeypatch.setattr(cli, "is_frozen", lambda: True)
    monkeypatch.setattr(cli.sys, "platform", "win32")
    monkeypatch.setattr(cli.sys, "executable", r"C:\PROGRA~1\CLIPPE~1\python.exe")
    shell = require("clipper.platform.shell_integration_win", phase=4)
    monkeypatch.setattr(shell, "running_executable", lambda: exe)
    assert cli.app_dir() == exe.parent
    assert cli.relaunch_command() == (str(exe), [])


@pytest.mark.req("F23", "F27")
def test_an_appimage_restarts_the_appimage_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """The binary sits in a mount point that disappears on exit; the .AppImage file stays."""
    mount = tmp_path / ".mount_Clipper"
    binary = mount / "usr" / "lib" / "clipper-pro" / "ClipperPro"
    appimage = tmp_path / "Pobrane" / "Clipper Pro.AppImage"
    monkeypatch.setattr(cli, "is_frozen", lambda: True)
    monkeypatch.setattr(cli.sys, "platform", "linux")
    monkeypatch.setattr(cli.sys, "argv", [str(binary)])
    monkeypatch.setenv("APPDIR", str(mount))
    monkeypatch.setenv("APPIMAGE", str(appimage))
    assert cli.launcher_path() == appimage
    assert cli.relaunch_command() == (str(appimage), [])
    assert cli.app_dir() == binary.resolve().parent  # the bundled files stay in the mount


@pytest.mark.req("F23", "F27")
def test_inherited_appimage_variables_are_ignored(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    binary = tmp_path / "ClipperPro" / "ClipperPro"
    monkeypatch.setattr(cli, "is_frozen", lambda: True)
    monkeypatch.setattr(cli.sys, "platform", "linux")
    monkeypatch.setattr(cli.sys, "argv", [str(binary)])
    monkeypatch.setenv("APPDIR", str(tmp_path / ".mount_Other"))
    monkeypatch.setenv("APPIMAGE", str(tmp_path / "Other.AppImage"))
    assert cli.launcher_path() == binary.resolve()


@pytest.mark.req("F23")
def test_relaunch_from_source_runs_the_package() -> None:
    assert cli.relaunch_command()[1] == ["-m", "clipper"]
