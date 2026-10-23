"""Explorer integration on Windows: "Open in Clipper Pro" and an "Open with" entry.

Everything lives under HKEY_CURRENT_USER, so no admin rights are needed and the portable
build can register itself from wherever it was unpacked (BLUEPRINT §7.5). The module
imports on every OS; only ``WinRegistry`` and ``notify_shell`` need Windows.
"""

from __future__ import annotations

import sys
from enum import Enum
from pathlib import Path
from typing import Protocol

SUPPORTED_EXTENSIONS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")
APP_KEY = r"Software\Classes\Applications\ClipperPro.exe"
FRIENDLY_NAME = "Clipper Pro"
VERB = "ClipperPro"


class Registry(Protocol):
    """Keys are relative to HKCU; the value name ``""`` is the key's default value."""

    def get_value(self, key: str, name: str) -> str | None: ...

    def set_value(self, key: str, name: str, value: str) -> None: ...

    def delete_tree(self, key: str) -> None: ...


class IntegrationStatus(Enum):
    NOT_REGISTERED = "not_registered"
    REGISTERED = "registered"
    STALE = "stale"  # partly there, or pointing at another exe


def context_menu_key(ext: str) -> str:
    return rf"Software\Classes\SystemFileAssociations\{ext}\shell\{VERB}"


def command_for(exe: Path) -> str:
    return f'"{exe}" "%1"'


def register(registry: Registry, exe: Path, label: str) -> None:
    """Write (or rewrite) every entry for ``exe``. Safe to call again after a move."""
    unregister(registry)
    command = command_for(exe)
    for ext in SUPPORTED_EXTENSIONS:
        key = context_menu_key(ext)
        registry.set_value(key, "", label)
        registry.set_value(key, "Icon", f'"{exe}",0')
        registry.set_value(key + r"\command", "", command)
    registry.set_value(APP_KEY, "FriendlyAppName", FRIENDLY_NAME)
    registry.set_value(APP_KEY + r"\shell\open\command", "", command)
    for ext in SUPPORTED_EXTENSIONS:
        registry.set_value(APP_KEY + r"\SupportedTypes", ext, "")


def unregister(registry: Registry) -> None:
    """Remove only our keys; other programs' entries under the same extensions stay."""
    for ext in SUPPORTED_EXTENSIONS:
        registry.delete_tree(context_menu_key(ext))
    registry.delete_tree(APP_KEY)


def status(registry: Registry, exe: Path) -> IntegrationStatus:
    command = command_for(exe)
    commands = [
        registry.get_value(context_menu_key(e) + r"\command", "") for e in SUPPORTED_EXTENSIONS
    ]
    commands.append(registry.get_value(APP_KEY + r"\shell\open\command", ""))
    if all(c is None for c in commands):
        return IntegrationStatus.NOT_REGISTERED
    if all(_same_command(c, command) for c in commands):
        return IntegrationStatus.REGISTERED
    return IntegrationStatus.STALE


def _same_command(found: str | None, expected: str) -> bool:
    return found is not None and found.casefold() == expected.casefold()  # paths ignore case


class WinRegistry:
    """``Registry`` over ``winreg`` and HKEY_CURRENT_USER. ``prefix`` sandboxes the keys
    (the tests use it); the app uses the default, the real HKCU root."""

    def __init__(self, prefix: str = "") -> None:
        self._prefix = prefix.strip("\\")

    def _full(self, key: str) -> str:
        key = key.strip("\\")
        return rf"{self._prefix}\{key}" if self._prefix else key

    def get_value(self, key: str, name: str) -> str | None:
        assert sys.platform == "win32"
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self._full(key)) as handle:
                value, kind = winreg.QueryValueEx(handle, name)
        except OSError:
            return None
        return value if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) else None

    def set_value(self, key: str, name: str, value: str) -> None:
        assert sys.platform == "win32"
        import winreg

        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, self._full(key), 0, winreg.KEY_SET_VALUE
        ) as handle:
            winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, value)

    def delete_tree(self, key: str) -> None:
        assert sys.platform == "win32"
        import winreg

        full = self._full(key)
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, full, 0, winreg.KEY_ALL_ACCESS) as h:
                while True:
                    try:
                        child = winreg.EnumKey(h, 0)
                    except OSError:
                        break
                    self.delete_tree(rf"{key}\{child}")
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, full)
        except FileNotFoundError:
            pass


def running_executable() -> Path:
    """The .exe this process was started from. Unlike ``sys.executable``, this is right in
    a Nuitka build, where ``sys.executable`` names a python.exe that doesn't exist."""
    assert sys.platform == "win32"
    import ctypes

    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetModuleFileNameW(None, buffer, len(buffer))
    return Path(buffer.value[:length]).resolve() if length else Path(sys.executable).resolve()


def notify_shell() -> None:
    """Tell Explorer that file associations changed, so the menu updates without a logoff."""
    if sys.platform == "win32":
        import ctypes

        shcne_assocchanged, shcnf_idlist = 0x08000000, 0x0000
        ctypes.windll.shell32.SHChangeNotify(shcne_assocchanged, shcnf_idlist, None, None)
