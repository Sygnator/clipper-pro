from __future__ import annotations

import configparser
from pathlib import Path

import pytest

from tests.support.phase import require

desktop = require("clipper.platform.desktop_entry_linux", phase=6)

pytestmark = [pytest.mark.phase(6)]


@pytest.mark.req("F25", "F27")
def test_the_entry_registers_open_with_for_video_types() -> None:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # pyright: ignore[reportAttributeAccessIssue]  # case-sensitive keys
    parser.read_string(desktop.entry_text("ClipperPro"))
    entry = parser["Desktop Entry"]
    assert entry["Type"] == "Application"
    assert entry["Name"] == "Clipper Pro"
    assert entry["Exec"] == "ClipperPro %F"
    assert entry["Icon"] == "clipper-pro"
    mime = set(filter(None, entry["MimeType"].split(";")))
    assert {
        "video/mp4",
        "video/x-matroska",
        "video/quicktime",
        "video/x-msvideo",
        "video/webm",
    } <= mime


@pytest.mark.req("F27")
@pytest.mark.parametrize(
    ("program", "expected"),
    [
        ("/opt/ClipperPro.AppImage", "/opt/ClipperPro.AppImage %F"),
        (
            "/home/jan/Pobrane/Clipper Pro.AppImage",
            '"/home/jan/Pobrane/Clipper Pro.AppImage" %F',
        ),
        ('/home/jan/a$b"c.AppImage', '"/home/jan/a\\\\$b\\\\"c.AppImage" %F'),
        ("/home/jan/100%.AppImage", "/home/jan/100%%.AppImage %F"),
    ],
)
def test_exec_quotes_only_when_needed(program: str, expected: str) -> None:
    assert desktop.exec_value(program) == expected


@pytest.mark.req("F27")
def test_a_line_break_cannot_be_written() -> None:
    with pytest.raises(OSError):
        desktop.exec_value("/tmp/a\nb")


@pytest.mark.req("F27")
def test_data_home_follows_xdg(tmp_path: Path) -> None:
    assert desktop.data_home({}, tmp_path / "home") == tmp_path / "home" / ".local" / "share"
    env = {"XDG_DATA_HOME": str(tmp_path / "x")}
    assert desktop.data_home(env, tmp_path / "home") == tmp_path / "x"


@pytest.mark.req("F27")
def test_install_writes_the_entry_and_the_icon(tmp_path: Path) -> None:
    icon = tmp_path / "src.png"
    icon.write_bytes(b"png")
    home = tmp_path / "data"
    program = Path("/opt/Clipper.AppImage")
    desktop.install(home, program, icon)
    assert desktop.status(home, program) is desktop.IntegrationStatus.REGISTERED
    assert desktop.icon_file(home).read_bytes() == b"png"
    assert list((home / "applications").glob("*.tmp")) == []


@pytest.mark.req("F27")
def test_install_without_an_icon_still_writes_the_entry(tmp_path: Path) -> None:
    program = Path("/opt/Clipper.AppImage")
    for icon in (None, tmp_path / "nope.png"):
        home = tmp_path / ("none" if icon is None else "missing")
        desktop.install(home, program, icon)
        assert desktop.status(home, program) is desktop.IntegrationStatus.REGISTERED
        assert not desktop.icon_file(home).exists()


@pytest.mark.req("F27")
def test_another_copy_is_stale(tmp_path: Path) -> None:
    first = Path("/opt/a/Clipper.AppImage")
    desktop.install(tmp_path, first, None)
    other = Path("/home/jan/Clipper.AppImage")
    assert desktop.status(tmp_path, other) is desktop.IntegrationStatus.STALE
    assert desktop.status(tmp_path, first) is desktop.IntegrationStatus.REGISTERED


@pytest.mark.req("F27")
def test_uninstall_removes_only_our_files(tmp_path: Path) -> None:
    icon = tmp_path / "src.png"
    icon.write_bytes(b"png")
    program = Path("/opt/Clipper.AppImage")
    desktop.install(tmp_path, program, icon)
    other = tmp_path / "applications" / "other.desktop"
    other.write_text("[Desktop Entry]\n", encoding="utf-8")
    desktop.uninstall(tmp_path)
    assert not desktop.entry_file(tmp_path).exists()
    assert not desktop.icon_file(tmp_path).exists()
    assert other.exists()
    assert desktop.status(tmp_path, program) is desktop.IntegrationStatus.NOT_REGISTERED
    desktop.uninstall(tmp_path)


@pytest.mark.req("F27")
def test_a_broken_entry_is_stale(tmp_path: Path) -> None:
    entry = desktop.entry_file(tmp_path)
    entry.parent.mkdir(parents=True)
    entry.write_text("[Desktop Entry]\nName=x\n", encoding="utf-8")
    assert desktop.status(tmp_path, Path("/opt/Clipper.AppImage")) is (
        desktop.IntegrationStatus.STALE
    )
