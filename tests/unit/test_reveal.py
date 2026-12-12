from __future__ import annotations

from pathlib import Path, PurePosixPath

import pytest

from tests.support.phase import require

reveal = require("clipper.platform.reveal", phase=5)


@pytest.mark.req("F9", "F10")
def test_windows_selects_the_file() -> None:
    path = Path(r"C:\Filmy\film wakacyjny ż.mp4")
    assert reveal.reveal_command(path, "win32") == ("explorer.exe", ["/select,", str(path)])


@pytest.mark.req("F9", "F10")
@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_other_platforms_have_no_command(platform: str) -> None:
    assert reveal.reveal_command(Path("/tmp/a.mp4"), platform) is None


@pytest.mark.req("F26")
def test_file_uri_is_percent_encoded() -> None:
    path = PurePosixPath("/home/jan/Filmy/zażółć 1.mp4")
    assert reveal.file_uri(path) == "file:///home/jan/Filmy/za%C5%BC%C3%B3%C5%82%C4%87%201.mp4"


@pytest.mark.req("F26")
def test_show_items_asks_the_file_manager_for_the_file() -> None:
    message = reveal.show_items_message(PurePosixPath("/home/jan/a,b.mp4"))
    assert message.service() == "org.freedesktop.FileManager1"
    assert message.path() == "/org/freedesktop/FileManager1"
    assert message.interface() == "org.freedesktop.FileManager1"
    assert message.member() == "ShowItems"
    assert message.arguments() == [["file:///home/jan/a,b.mp4"], ""]


@pytest.mark.req("F26")
@pytest.mark.parametrize(("ok", "fallbacks"), [(True, 0), (False, 1)])
def test_the_folder_opens_only_when_the_file_manager_fails(ok: bool, fallbacks: int) -> None:
    sent: list[object] = []
    opened: list[int] = []

    def call(message, done) -> None:
        sent.append(message)
        done(ok)

    reveal.reveal_in_file_manager(PurePosixPath("/tmp/a.mp4"), lambda: opened.append(1), call)
    assert len(sent) == 1
    assert len(opened) == fallbacks


@pytest.mark.req("F9", "F10", "F26")
@pytest.mark.parametrize(
    ("exists", "platform", "expected"),
    [
        (False, "win32", "folder"),  # the clip was moved or deleted
        (False, "linux", "folder"),
        (True, "win32", "command"),
        (True, "linux", "file manager"),
        (True, "darwin", "folder"),
    ],
)
def test_reveal_picks_the_way_for_the_platform(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exists: bool, platform: str, expected: str
) -> None:
    path = tmp_path / "clip.mp4"
    if exists:
        path.write_bytes(b"")
    used: list[str] = []

    class FakeProcess:
        @staticmethod
        def startDetached(program: str, arguments: list[str]) -> None:
            assert (program, arguments) == ("explorer.exe", ["/select,", str(path)])
            used.append("command")

    monkeypatch.setattr(reveal, "QProcess", FakeProcess)
    monkeypatch.setattr(
        reveal, "reveal_in_file_manager", lambda p, on_failure: used.append("file manager")
    )
    reveal.reveal(path, lambda: used.append("folder"), platform)
    assert used == [expected]
