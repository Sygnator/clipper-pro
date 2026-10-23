from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.fakes import MemoryRegistry
from tests.support.phase import require

shell = require("clipper.platform.shell_integration_win", phase=4)
Status = shell.IntegrationStatus

EXE = Path(r"C:\Users\Jan Kowalski\Apps\Clipper Pro\ClipperPro.exe")
LABEL = "Otwórz w Clipper Pro"
EXTENSIONS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")


@pytest.fixture
def reg() -> MemoryRegistry:
    return MemoryRegistry()


@pytest.mark.req("F20")
def test_constants() -> None:
    assert set(shell.SUPPORTED_EXTENSIONS) == set(EXTENSIONS)
    assert (
        shell.context_menu_key(".mp4")
        == r"Software\Classes\SystemFileAssociations\.mp4\shell\ClipperPro"
    )
    assert shell.APP_KEY == r"Software\Classes\Applications\ClipperPro.exe"


@pytest.mark.req("F20")
def test_register_writes_context_menu_for_every_extension(reg: MemoryRegistry) -> None:
    shell.register(reg, EXE, LABEL)
    command = f'"{EXE}" "%1"'
    for ext in EXTENSIONS:
        key = shell.context_menu_key(ext)
        assert reg.get_value(key, "") == LABEL
        assert reg.get_value(key, "Icon") == f'"{EXE}",0'
        assert reg.get_value(key + r"\command", "") == command


@pytest.mark.req("F20")
def test_register_adds_open_with_entry(reg: MemoryRegistry) -> None:
    shell.register(reg, EXE, LABEL)
    assert reg.get_value(shell.APP_KEY, "FriendlyAppName") == "Clipper Pro"
    assert reg.get_value(shell.APP_KEY + r"\shell\open\command", "") == f'"{EXE}" "%1"'
    for ext in EXTENSIONS:
        assert reg.get_value(shell.APP_KEY + r"\SupportedTypes", ext) == ""


@pytest.mark.req("F20")
def test_status_lifecycle(reg: MemoryRegistry) -> None:
    assert shell.status(reg, EXE) is Status.NOT_REGISTERED
    shell.register(reg, EXE, LABEL)
    assert shell.status(reg, EXE) is Status.REGISTERED
    shell.unregister(reg)
    assert shell.status(reg, EXE) is Status.NOT_REGISTERED


@pytest.mark.req("F20")
def test_unregister_leaves_nothing_behind(reg: MemoryRegistry) -> None:
    reg.set_value(r"Software\Classes\SystemFileAssociations\.mp4\shell\SomeoneElse", "", "keep me")
    shell.register(reg, EXE, LABEL)
    shell.unregister(reg)
    assert reg.keys_containing("clipperpro") == []
    assert (
        reg.get_value(r"Software\Classes\SystemFileAssociations\.mp4\shell\SomeoneElse", "")
        == "keep me"
    )


@pytest.mark.req("F20")
def test_unregister_when_not_registered_is_harmless(reg: MemoryRegistry) -> None:
    shell.unregister(reg)
    assert reg.keys == {}


@pytest.mark.req("F20")
def test_moved_executable_is_stale(reg: MemoryRegistry) -> None:
    shell.register(reg, EXE, LABEL)
    assert shell.status(reg, Path(r"D:\Portable\ClipperPro\ClipperPro.exe")) is Status.STALE


@pytest.mark.req("F20")
def test_partial_registration_is_stale(reg: MemoryRegistry) -> None:
    shell.register(reg, EXE, LABEL)
    reg.delete_tree(shell.context_menu_key(".webm"))
    assert shell.status(reg, EXE) is Status.STALE


@pytest.mark.req("F20")
def test_register_is_idempotent_and_repairs_stale_entries(reg: MemoryRegistry) -> None:
    shell.register(reg, Path(r"D:\old\ClipperPro.exe"), LABEL)
    shell.register(reg, EXE, LABEL)
    shell.register(reg, EXE, LABEL)
    assert shell.status(reg, EXE) is Status.REGISTERED
