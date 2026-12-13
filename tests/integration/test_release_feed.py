"""ReleaseFeed against a local HTTP server: never the real GitHub.

Some tests drop their feed right away: a feed with no other reference must not abort when
its reply is deleted.
"""

from __future__ import annotations

import contextlib
import json

import pytest
from PySide6.QtCore import QObject
from PySide6.QtNetwork import QHostAddress, QTcpServer, QTcpSocket

from tests.support.phase import require

feed_mod = require("clipper.platform.release_feed", phase=6)
updates = require("clipper.core.updates", phase=6)


def http(status: str, body: bytes) -> bytes:
    head = (
        f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
    )
    return head.encode() + body


class LocalServer(QObject):
    """Answers every request with ``response``; with None it never answers."""

    def __init__(self, response: bytes | None) -> None:
        super().__init__()
        self.response = response
        self.requests: list[bytes] = []
        self._sockets: list[QTcpSocket] = []
        self.server = QTcpServer(self)
        assert self.server.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), 0)
        self.server.newConnection.connect(self._accept)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.serverPort()}/repos/x/releases/latest"

    def _accept(self) -> None:
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            self._sockets.append(socket)
            buffer = bytearray()

            def read(socket: QTcpSocket = socket, buffer: bytearray = buffer) -> None:
                buffer.extend(socket.readAll().data())
                if b"\r\n\r\n" in buffer:
                    self.requests.append(bytes(buffer))
                    if self.response is not None:
                        socket.write(self.response)
                        socket.disconnectFromHost()

            socket.readyRead.connect(read)

    def shutdown(self) -> None:
        for socket in self._sockets:
            with contextlib.suppress(RuntimeError, TypeError):
                socket.readyRead.disconnect()
            socket.abort()
        self.server.close()
        self._sockets.clear()


@pytest.fixture
def serve(qtbot):
    servers: list[LocalServer] = []

    def start(response: bytes | None) -> LocalServer:
        server = LocalServer(response)
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.shutdown()


def fetch(qtbot, feed) -> list:
    results: list = []
    feed.fetch(results.append)
    assert results == []  # never answered synchronously
    qtbot.waitUntil(lambda: bool(results), timeout=5000)
    return results


RELEASE_BODY = json.dumps({"tag_name": "v1.3.0"}).encode()


@pytest.mark.req("F29")
def test_a_release(qtbot, serve):
    server = serve(http("200 OK", RELEASE_BODY))
    feed = feed_mod.ReleaseFeed(url=server.url)
    assert fetch(qtbot, feed) == [updates.Release(updates.Version((1, 3, 0)), "v1.3.0")]


@pytest.mark.req("F29")
def test_the_request_sends_only_what_the_adr_says(qtbot, serve):
    import clipper

    server = serve(http("200 OK", RELEASE_BODY))
    feed = feed_mod.ReleaseFeed(url=server.url)
    fetch(qtbot, feed)
    assert len(server.requests) == 1
    text = server.requests[0].decode("latin-1")
    assert text.startswith("GET /repos/x/releases/latest ")
    lowered = text.lower()
    assert "user-agent: clipperpro" in lowered
    assert "accept: application/vnd.github+json" in lowered
    if clipper.__version__ != "0+unknown":
        assert clipper.__version__ not in text


@pytest.mark.req("F29")
def test_http_404_is_no_release(qtbot, serve):
    server = serve(http("404 Not Found", b"{}"))
    assert fetch(qtbot, feed_mod.ReleaseFeed(url=server.url)) == [None]


@pytest.mark.req("F29")
def test_not_json_is_no_release(qtbot, serve):
    server = serve(http("200 OK", b"<html>"))
    assert fetch(qtbot, feed_mod.ReleaseFeed(url=server.url)) == [None]


@pytest.mark.req("F29")
def test_no_answer_within_the_timeout(qtbot, serve):
    server = serve(None)
    feed = feed_mod.ReleaseFeed(url=server.url, timeout_ms=300)
    assert fetch(qtbot, feed) == [None]


@pytest.mark.req("F29")
def test_nothing_listening(qtbot, serve):
    server = serve(None)
    url = server.url
    server.server.close()
    assert fetch(qtbot, feed_mod.ReleaseFeed(url=url)) == [None]


@pytest.mark.req("F29")
def test_two_fetches_share_one_request(qtbot, serve):
    server = serve(http("200 OK", RELEASE_BODY))
    feed = feed_mod.ReleaseFeed(url=server.url)
    a: list = []
    b: list = []
    feed.fetch(a.append)
    feed.fetch(b.append)
    qtbot.waitUntil(lambda: bool(a and b), timeout=5000)
    assert a == b == [updates.Release(updates.Version((1, 3, 0)), "v1.3.0")]
    assert len(server.requests) == 1
