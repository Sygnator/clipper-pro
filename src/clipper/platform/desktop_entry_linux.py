"""The Linux applications-menu entry: ``clipper-pro.desktop`` in the user's XDG data folder.

With it, Clipper Pro is in the applications menu and in file managers' "Open with" for
video files (F27). Like the Explorer integration it is per user, needs no root and is
reversible. An AppImage has no installer, so the app writes the entry from Settings. The
module imports on every OS and only touches files under the ``data_home`` it is given.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from pathlib import Path

from clipper import APP_ID
from clipper.platform.integration import IntegrationStatus

MIME_TYPES = (
    "video/mp4",
    "video/x-matroska",
    "video/quicktime",
    "video/x-msvideo",
    "video/webm",
    "video/x-m4v",
)

_RESERVED = frozenset(" \t\"'\\><~|&;$*?#()`")


def data_home(env: Mapping[str, str], home: Path) -> Path:
    return Path(env.get("XDG_DATA_HOME") or home / ".local" / "share")


def entry_file(data_home: Path) -> Path:
    return data_home / "applications" / f"{APP_ID}.desktop"


def icon_file(data_home: Path) -> Path:
    return data_home / "icons" / "hicolor" / "256x256" / "apps" / f"{APP_ID}.png"


def exec_value(program: str) -> str:
    """The ``Exec=`` value: ``program`` quoted and escaped per the Desktop Entry spec, then
    ``%F`` so a multi-selection is one launch."""
    if "\n" in program or "\r" in program:
        raise OSError(f"{program!r} contains a line break and can't be written to a .desktop file")
    arg = program.replace("%", "%%")
    if any(c in _RESERVED for c in arg):
        arg = '"' + "".join("\\" + c if c in '"`$\\' else c for c in arg) + '"'
    return arg.replace("\\", "\\\\") + " %F"


def entry_text(program: str) -> str:
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=Clipper Pro",
        "GenericName=Video Trimmer",
        "GenericName[pl]=Przycinanie wideo",
        "Comment=Cut clips from videos",
        "Comment[pl]=Wycinanie fragmentów z filmów",
        f"Exec={exec_value(program)}",
        f"Icon={APP_ID}",
        "Terminal=false",
        "Categories=AudioVideo;Video;AudioVideoEditing;",
        "Keywords=cut;trim;clip;video;ffmpeg;",
        "Keywords[pl]=wytnij;przytnij;klip;wideo;film;",
        "MimeType=" + ";".join(MIME_TYPES) + ";",
    ]
    return "\n".join(lines) + "\n"


def install(data_home: Path, program: Path, icon: Path | None) -> None:
    """Write the entry (and copy the icon when there is one). Raises ``OSError``."""
    if icon is not None and icon.is_file():
        target = icon_file(data_home)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(icon, target)
    entry = entry_file(data_home)
    entry.parent.mkdir(parents=True, exist_ok=True)
    tmp = entry.with_name(f"{APP_ID}.desktop.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(entry_text(str(program)))
    os.replace(tmp, entry)  # a menu never reads a half-written file


def uninstall(data_home: Path) -> None:
    entry_file(data_home).unlink(missing_ok=True)
    icon_file(data_home).unlink(missing_ok=True)


def status(data_home: Path, program: Path) -> IntegrationStatus:
    entry = entry_file(data_home)
    if not entry.exists():
        return IntegrationStatus.NOT_REGISTERED
    try:
        wanted = exec_value(str(program))
        text = entry.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return IntegrationStatus.STALE
    for line in text.splitlines():
        if line.startswith("Exec="):
            found = line[len("Exec=") :]
            return IntegrationStatus.REGISTERED if found == wanted else IntegrationStatus.STALE
    return IntegrationStatus.STALE


def refresh_menus(data_home: Path) -> None:
    """Refresh the MIME cache GNOME's "Open with" reads (KDE watches the folder itself).
    The result is ignored: a stale cache is not an error."""
    tool = shutil.which("update-desktop-database")
    if tool is None:
        return
    from PySide6.QtCore import QProcess

    QProcess.startDetached(tool, [str(data_home / "applications")])
