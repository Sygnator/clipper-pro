"""One window per user: a second launch hands its files to the first one and exits.

Explorer starts the app once per selected file, nearly at the same time. A lock file
decides which launch becomes the primary; the primary then listens on a local socket
(a named pipe on Windows) and the others send it ``{"open": [paths]}`` as one JSON line
and wait for a one-byte acknowledgement. The lock, not the socket, is the arbiter:
Windows lets two servers listen on the same pipe name, so ``listen`` alone can't tell.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from PySide6.QtCore import QDeadlineTimer, QDir, QLockFile, QObject, QThread, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

MAX_MESSAGE_BYTES = 1_000_000
ACK = b"1"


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


class SingleInstance(QObject):
    """``files_received(list[str])`` fires on the primary for every forwarded launch."""

    files_received = Signal(list)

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

    def send_to_primary(self, paths: list[str], timeout_ms: int = 2000) -> bool:
        """Deliver ``paths`` and wait for the primary to confirm. False if nobody answers.

        Retries the connection until the deadline: a primary that has just taken the lock
        may not be listening yet.
        """
        return self._send(paths, timeout_ms, take_over=False)

    def forward_or_become_primary(self, paths: list[str], timeout_ms: int = 2000) -> bool:
        """What a launch does when another one holds the lock: True once the primary has
        the files; False when this launch took over as the primary (``is_primary``) or the
        primary didn't answer in time.

        Taking over covers a primary that is shutting down: it still holds the lock but
        no longer listens, as when the app is closed just before Explorer opens a file.
        """
        return self._send(paths, timeout_ms, take_over=True)

    @property
    def is_primary(self) -> bool:
        return self._server is not None

    def _send(self, paths: list[str], timeout_ms: int, *, take_over: bool) -> bool:
        message = json.dumps({"open": list(paths)}).encode("utf-8") + b"\n"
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
            socket.write(message)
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
        paths = _parse(line)
        if paths is None:
            socket.abort()
            return
        socket.write(ACK)  # the sender disconnects once it has read this
        socket.flush()
        self.files_received.emit(paths)


def _parse(line: bytes) -> list[str] | None:
    try:
        message = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    paths = message.get("open") if isinstance(message, dict) else None
    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        return None
    return [str(p) for p in paths]
