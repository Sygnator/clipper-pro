"""How to show a file selected in the system file manager.

Explorer on Windows, the freedesktop FileManager1 D-Bus interface on Linux.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path, PurePath

from PySide6.QtCore import QCoreApplication, QProcess, QUrl
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher


def reveal(path: Path, open_folder: Callable[[], None], platform: str = sys.platform) -> None:
    """Show ``path`` selected in the file manager. ``open_folder`` runs instead when the
    clip was moved or deleted, or when this desktop can't select a file."""
    if not path.exists():
        open_folder()
    elif (command := reveal_command(path, platform)) is not None:
        QProcess.startDetached(*command)
    elif platform.startswith("linux"):
        reveal_in_file_manager(path, open_folder)
    else:
        open_folder()


def reveal_command(path: Path, platform: str = sys.platform) -> tuple[str, list[str]] | None:
    """The program and arguments that open the file manager with ``path`` selected.

    None where there's no portable way to select a file; the caller opens the folder.
    """
    if platform == "win32":
        # Two arguments, as Qt Creator does: QProcess quotes the path, Explorer joins them.
        return "explorer.exe", ["/select,", str(path)]
    return None


FILE_MANAGER = "org.freedesktop.FileManager1"  # service and interface name
FILE_MANAGER_PATH = "/org/freedesktop/FileManager1"
DBUS_TIMEOUT_MS = 5000  # a file manager started by D-Bus activation takes a moment

# Sends the message and reports whether the call succeeded. Injected by the tests.
DbusCall = Callable[[QDBusMessage, Callable[[bool], None]], None]


def file_uri(path: PurePath) -> str:
    """``path`` as a percent-encoded file:// URI, as ShowItems expects."""
    return QUrl.fromLocalFile(path.as_posix()).toString(QUrl.ComponentFormattingOption.FullyEncoded)


def show_items_message(path: PurePath) -> QDBusMessage:
    message = QDBusMessage.createMethodCall(
        FILE_MANAGER, FILE_MANAGER_PATH, FILE_MANAGER, "ShowItems"
    )
    message.setArguments([[file_uri(path)], ""])  # (as uris, s startup id)
    return message


def reveal_in_file_manager(
    path: PurePath, on_failure: Callable[[], None], call: DbusCall | None = None
) -> None:
    """Ask the session's file manager to show ``path`` selected. ``on_failure`` runs, once,
    when there is no session bus, no file manager answers, or it reports an error."""
    (call or _session_bus_call)(show_items_message(path), lambda ok: None if ok else on_failure())


def _session_bus_call(message: QDBusMessage, done: Callable[[bool], None]) -> None:
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        done(False)
        return
    # Parented to the application: nothing in Python holds the watcher until it finishes.
    watcher = QDBusPendingCallWatcher(
        bus.asyncCall(message, DBUS_TIMEOUT_MS), QCoreApplication.instance()
    )

    def finished(w: QDBusPendingCallWatcher) -> None:
        done(not w.isError())
        w.deleteLater()

    watcher.finished.connect(finished)
