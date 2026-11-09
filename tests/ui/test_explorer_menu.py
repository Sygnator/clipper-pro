from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.fakes import MemoryRegistry
from tests.support.phase import require

shell = require("clipper.platform.shell_integration_win", phase=4)
menu = require("clipper.ui.explorer_menu", phase=4)

pytestmark = [pytest.mark.phase(4)]

EXE = Path(r"C:\Apps\Clipper Pro\ClipperPro.exe")


@pytest.fixture
def notified(qapp, monkeypatch) -> list[int]:
    calls: list[int] = []
    monkeypatch.setattr(shell, "notify_shell", lambda: calls.append(1))
    return calls


class DeniedRegistry(MemoryRegistry):
    def set_value(self, key: str, name: str, value: str) -> None:
        raise OSError("denied")


@pytest.mark.req("F20")
def test_set_registered_adds_the_menu_and_notifies(notified) -> None:
    reg = MemoryRegistry()
    menu.set_registered(reg, True, EXE)
    assert shell.status(reg, EXE) is shell.IntegrationStatus.REGISTERED
    assert reg.get_value(shell.context_menu_key(".mp4"), "") == "Open in Clipper Pro"
    assert len(notified) == 1


@pytest.mark.req("F20")
def test_set_registered_removes_the_menu_and_notifies(notified) -> None:
    reg = MemoryRegistry()
    shell.register(reg, EXE, "x")
    menu.set_registered(reg, False, EXE)
    assert shell.status(reg, EXE) is shell.IntegrationStatus.NOT_REGISTERED
    assert len(notified) == 1


@pytest.mark.req("F20")
def test_a_registry_error_is_raised_and_the_shell_still_notified(notified) -> None:
    with pytest.raises(OSError, match="denied"):
        menu.set_registered(DeniedRegistry(), True, EXE)
    assert len(notified) == 1


@pytest.mark.req("F20")
def test_explorer_menu_adapter_registers_and_reports(notified) -> None:
    adapter = menu.ExplorerMenu(MemoryRegistry(), EXE)
    adapter.set_registered(True)
    assert adapter.status() is shell.IntegrationStatus.REGISTERED
    assert len(notified) == 1
