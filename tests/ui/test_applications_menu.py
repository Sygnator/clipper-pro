from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

desktop = require("clipper.platform.desktop_entry_linux", phase=6)
menu_mod = require("clipper.ui.applications_menu", phase=6)

pytestmark = [pytest.mark.phase(6)]

PROGRAM = Path("/opt/Clipper.AppImage")


@pytest.fixture
def refreshed(qapp, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    calls: list[Path] = []
    monkeypatch.setattr(desktop, "refresh_menus", calls.append)
    return calls


@pytest.mark.req("F27")
def test_set_registered_adds_and_removes_the_entry(tmp_path: Path, refreshed) -> None:
    menu = menu_mod.ApplicationsMenu(tmp_path, PROGRAM, None)
    menu.set_registered(True)
    assert menu.status() is desktop.IntegrationStatus.REGISTERED
    menu.set_registered(False)
    assert menu.status() is desktop.IntegrationStatus.NOT_REGISTERED
    assert len(refreshed) == 2


@pytest.mark.req("F27")
def test_a_write_error_is_raised_and_the_menus_still_refreshed(tmp_path: Path, refreshed) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    menu = menu_mod.ApplicationsMenu(blocker, PROGRAM, None)
    with pytest.raises(OSError):
        menu.set_registered(True)
    assert len(refreshed) == 1


@pytest.mark.req("F21", "F27")
def test_texts_are_translatable(tmp_path: Path, qapp) -> None:
    menu = menu_mod.ApplicationsMenu(tmp_path, PROGRAM, None)
    for text in (menu.check_text(), menu.stale_text(), menu.failure_title()):
        assert text
    assert "x" in menu.failure_text(OSError("x"))
