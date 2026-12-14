"""Where the app lives and where it keeps its files (ADR 0008)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

PORTABLE_MARKER = "settings.ini"
APP_FOLDER = "ClipperPro"


@dataclass(frozen=True)
class DataDirs:
    settings_file: Path
    cache_dir: Path
    log_dir: Path


def resolve_app_dir(*, frozen: bool, executable: Path, package_dir: Path) -> Path:
    """The exe's folder in a frozen build; the repository root (above ``src/``) in dev."""
    return executable.parent if frozen else package_dir.parents[1]


def is_portable(app_dir: Path) -> bool:
    return (app_dir / PORTABLE_MARKER).is_file()


def data_dirs(app_dir: Path, *, platform: str, env: Mapping[str, str], home: Path) -> DataDirs:
    if is_portable(app_dir):
        return DataDirs(app_dir / PORTABLE_MARKER, app_dir / "cache", app_dir / "logs")
    if platform == "win32":
        roaming = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
        local = Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local")
        return DataDirs(
            roaming / APP_FOLDER / "settings.ini",
            local / APP_FOLDER / "cache",
            local / APP_FOLDER / "logs",
        )
    config = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    cache = Path(env.get("XDG_CACHE_HOME") or home / ".cache")
    state = Path(env.get("XDG_STATE_HOME") or home / ".local" / "state")
    return DataDirs(
        config / APP_FOLDER / "settings.ini", cache / APP_FOLDER, state / APP_FOLDER / "logs"
    )


def data_home(env: Mapping[str, str], home: Path) -> Path:
    """The XDG data folder, where the Linux applications-menu entry and its icon go (F27)."""
    return Path(env.get("XDG_DATA_HOME") or home / ".local" / "share")
