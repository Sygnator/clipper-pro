"""One window per user: a second launch hands its files to the first one and exits.

Explorer starts the app once per selected file, nearly at the same time. A lock file
decides which launch becomes the primary; the primary then listens on a local socket
(a named pipe on Windows) and the others send it ``{"open": [paths], "launched": t}`` as
one JSON line and wait for a one-byte acknowledgement. The lock, not the socket, is the
arbiter: Windows lets two servers listen on the same pipe name, so ``listen`` alone can't
tell.

Which file to show is decided by launch time, not arrival order (``LaunchChooser``):
Explorer starts the launch for the right-clicked file first, but the launches race each
other to the window.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

from PySide6.QtCore import QDeadlineTimer, QDir, QLockFile, QObject, QThread, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

MAX_MESSAGE_BYTES = 1_000_000
ACK = b"1"
BURST_SECONDS = 1.0
_IMPORTED_AT = time.time()  # stands in for the process start time where the OS can't say


def server_name(user: str) -> str:
    """A per-user name that is safe for a pipe or socket and doesn't reveal the user."""
    return "ClipperPro-" + hashlib.sha256(user.encode("utf-8")).hexdigest()[:16]


def allow_foreground_switch() -> None:
    """Let the primary bring its window to the front; Windows otherwise only flashes it.

    The launch Explorer just started owns the foreground, so it may pass that right on.
    """
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY


def process_start_time() -> float:
    """When the OS created this process, in seconds since the epoch.

    Comparable between processes, unlike a time read once the interpreter is up: the
    launches Explorer starts within milliseconds take different times to get going.
    """
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.GetProcessTimes.argtypes = [
            wintypes.HANDLE,
            *[ctypes.POINTER(wintypes.FILETIME)] * 4,
        ]
        created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
        if kernel32.GetProcessTimes(
            kernel32.GetCurrentProcess(),
            ctypes.byref(created),
            ctypes.byref(exited),
            ctypes.byref(kernel),
            ctypes.byref(user),
        ):
            ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime  # 100 ns since 1601
            return ticks / 10_000_000 - 11_644_473_600
    return _IMPORTED_AT


class LaunchChooser:
    """Decides whether a launch's files should replace the ones on screen.

    Explorer starts one launch per selected file, the right-clicked one first, all within
    a fraction of a second. Within such a burst the earliest launch wins, whatever order
    they arrive in; a launch made later than that starts a new burst and wins.
    """

    def __init__(self, burst_seconds: float = BURST_SECONDS) -> None:
        self._burst = burst_seconds
        self._shown: float | None = None

    def accept(self, launched_at: float) -> bool:
        shown = self._shown
        if shown is None or launched_at < shown or launched_at - shown > self._burst:
            self._shown = launched_at
            return True
        return False


class SingleInstance(QObject):
    """On the primary, every forwarded launch fires ``files_received(paths)`` and
    ``launch_received(paths, launched_at)``."""

    files_received = Signal(list)
    launch_received = Signal(list, float)

    def __init__(self, name: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._name = name
        self._lock = QLockFile(str(Path(QDir.tempPath()) / f"{name}.lock"))
        self._lock.setStaleLockTime(0)  # only a dead owner's lock is stale, never an old one
        self._server: QLocalServer | None = None

    def try_become_primary(self) -> bool:
        """Take the lock and start listening. False if another launch already holds it."""
        if self._server is not None:
            return True
        if not self._lock.tryLock(0):
            return False
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(self._name)  # a crashed primary's socket file (Unix)
        if not server.listen(self._name):
            self._lock.unlock()
            return False
        server.newConnection.connect(self._on_new_connection)
        self._server = server
        return True

    def send_to_primary(
        self, paths: list[str], timeout_ms: int = 2000, *, launched_at: float | None = None
    ) -> bool:
        """Deliver ``paths`` and wait for the primary to confirm. False if nobody answers.

        Retries the connection until the deadline: a primary that has just taken the lock
        may not be listening yet. ``launched_at`` defaults to this process's start time.
        """
        return self._send(paths, timeout_ms, launched_at, take_over=False)

    def forward_or_become_primary(
        self, paths: list[str], timeout_ms: int = 2000, *, launched_at: float | None = None
    ) -> bool:
        """What a launch does when another one holds the lock: True once the primary has
        the files; False when this launch took over as the primary (``is_primary``) or the
        primary didn't answer in time.

        Taking over covers a primary that is shutting down: it still holds the lock but
        no longer listens, as when the app is closed just before Explorer opens a file.
        """
        return self._send(paths, timeout_ms, launched_at, take_over=True)

    @property
    def is_primary(self) -> bool:
        return self._server is not None

    def _send(
        self, paths: list[str], timeout_ms: int, launched_at: float | None, *, take_over: bool
    ) -> bool:
        launched = process_start_time() if launched_at is None else launched_at
        message = json.dumps({"open": list(paths), "launched": launched}).encode("utf-8")
        deadline = QDeadlineTimer(timeout_ms)
        socket = QLocalSocket()
        try:
            while True:
                if take_over and self.try_become_primary():
                    return False
                socket.connectToServer(self._name)
                if socket.waitForConnected(min(200, max(1, deadline.remainingTime()))):
                    break
                socket.abort()
                if deadline.hasExpired():
                    return False
                QThread.msleep(50)
            socket.write(message + b"\n")
            if not socket.waitForBytesWritten(max(1, deadline.remainingTime())):
                return False
            while socket.bytesAvailable() < len(ACK):
                if deadline.hasExpired() or not socket.waitForReadyRead(
                    max(1, deadline.remainingTime())
                ):
                    return False
            return bytes(socket.read(len(ACK)).data()) == ACK
        finally:
            socket.abort()

    def close(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server.deleteLater()
            self._server = None
        if self._lock.isLocked():
            self._lock.unlock()

    # ------------------------------------------------------------------ primary side
    def _on_new_connection(self) -> None:
        assert self._server is not None
        while (socket := self._server.nextPendingConnection()) is not None:
            buffer = bytearray()
            socket.readyRead.connect(lambda s=socket, b=buffer: self._on_ready_read(s, b))
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                self._on_ready_read(socket, buffer)

    def _on_ready_read(self, socket: QLocalSocket, buffer: bytearray) -> None:
        buffer.extend(bytes(socket.readAll().data()))
        if b"\n" not in buffer:
            if len(buffer) > MAX_MESSAGE_BYTES:
                socket.abort()
            return
        line = bytes(buffer[: buffer.index(b"\n")])
        buffer.clear()
        message = _parse(line)
        if message is None:
            socket.abort()
            return
        socket.write(ACK)  # the sender disconnects once it has read this
        socket.flush()
        paths, launched_at = message
        self.files_received.emit(paths)
        self.launch_received.emit(paths, launched_at)


def _parse(line: bytes) -> tuple[list[str], float] | None:
    try:
        message = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(message, dict):
        return None
    paths = message.get("open")
    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        return None
    launched = message.get("launched")
    if not isinstance(launched, int | float) or isinstance(launched, bool):
        launched = time.time()  # an older sender: treat it as launched now
    return [str(p) for p in paths], float(launched)
