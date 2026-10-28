from __future__ import annotations

from pathlib import Path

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
