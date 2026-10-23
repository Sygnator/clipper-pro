"""The real winreg adapter, sandboxed under HKCU\\Software\\ClipperProTests\\<uuid>."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

from tests.support.phase import require

shell = require("clipper.platform.shell_integration_win", phase=4)

pytestmark = [pytest.mark.windows]


@pytest.fixture
def sandbox():
    if sys.platform != "win32":  # also tells pyright that winreg is used on Windows only
        pytest.skip("Windows only")
    import winreg

    prefix = rf"Software\ClipperProTests\{uuid.uuid4().hex}"
    yield shell.WinRegistry(prefix=prefix)

    def delete(root, key):
        assert sys.platform == "win32"
        try:
            with winreg.OpenKey(root, key, 0, winreg.KEY_ALL_ACCESS) as handle:
                while True:
                    try:
                        child = winreg.EnumKey(handle, 0)
                    except OSError:
                        break
                    delete(root, rf"{key}\{child}")
            winreg.DeleteKey(root, key)
        except FileNotFoundError:
            pass

    delete(winreg.HKEY_CURRENT_USER, prefix)


@pytest.mark.req("F20")
@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_round_trip_through_the_real_registry(sandbox) -> None:
    exe = Path(r"C:\Program Files\Clipper Pro\ClipperPro.exe")
    assert sandbox.get_value(shell.APP_KEY, "FriendlyAppName") is None
    shell.register(sandbox, exe, "Open in Clipper Pro")
    assert shell.status(sandbox, exe) is shell.IntegrationStatus.REGISTERED
    assert sandbox.get_value(shell.context_menu_key(".mkv") + r"\command", "") == f'"{exe}" "%1"'
    shell.unregister(sandbox)
    assert shell.status(sandbox, exe) is shell.IntegrationStatus.NOT_REGISTERED


@pytest.mark.req("F20")
@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_running_executable_is_the_real_program() -> None:
    """In a Nuitka build sys.executable names a python.exe that doesn't exist."""
    exe = shell.running_executable()
    assert exe.is_file()
    assert exe.suffix.lower() == ".exe"
