"""Asks GitHub which Clipper Pro release is the latest (issue #47, ADR 0010).

The app's only network request. It runs on the event loop through QNetworkAccessManager
(ADR 0004: no threads) and never raises: every failure is answered with ``None``.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable

from PySide6.QtCore import QCoreApplication, QObject, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest, QSslSocket

from clipper.core.updates import LATEST_RELEASE_API, Release, parse_latest_release

log = logging.getLogger(__name__)

TIMEOUT_MS = 5_000
MAX_BODY_BYTES = 1_000_000
USER_AGENT = b"ClipperPro"  # GitHub requires one; it carries no version or system details

OnDone = Callable[[Release | None], None]


def use_system_tls() -> None:
    """On Windows, make HTTPS go through Windows' own TLS (schannel), not OpenSSL.

    Call it before the first request. Qt's OpenSSL backend loads ``libssl-3-x64.dll`` by
    name from the DLL search path. Python's own ``libcrypto-3-x64.dll`` is often loaded
    already, and a ``libssl`` from another program on PATH (PostgreSQL, for one) linked
    against it crashes the process. Schannel is part of Windows and loads no such DLL.
    """
    if sys.platform == "win32" and "schannel" in QSslSocket.availableBackends():
        QSslSocket.setActiveBackend("schannel")


class ReleaseFeed(QObject):
    def __init__(
        self,
        parent: QObject | None = None,
        *,
        url: str = LATEST_RELEASE_API,
        timeout_ms: int = TIMEOUT_MS,
    ) -> None:
        super().__init__(parent)
        self._url = url
        self._timeout_ms = timeout_ms
        self._manager = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None
        self._waiting: list[OnDone] = []

    def fetch(self, on_done: OnDone) -> None:
        """Ask GitHub once. ``on_done`` gets the latest release, or None on any failure.

        It is called exactly once, later, from the event loop. A fetch while one is
        running shares that request's answer.
        """
        self._waiting.append(on_done)
        if self._reply is not None:
            return
        request = QNetworkRequest(QUrl(self._url))
        request.setRawHeader(b"User-Agent", USER_AGENT)
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setTransferTimeout(self._timeout_ms)
        reply = self._manager.get(request)
        reply.finished.connect(lambda: self._on_finished(reply))
        self._reply = reply

    def _on_finished(self, reply: QNetworkReply) -> None:
        self._reply = None
        release = self._read(reply)
        # Owned by the application from here on: if this feed goes away while the reply
        # is being deleted, it must not delete the reply a second time (see
        # clipper.core.ffmpeg.process._dispose_later).
        reply.setParent(QCoreApplication.instance())
        reply.deleteLater()
        waiting, self._waiting = self._waiting, []
        for on_done in waiting:
            on_done(release)

    def _read(self, reply: QNetworkReply) -> Release | None:
        if reply.error() != QNetworkReply.NetworkError.NoError:
            log.info("update check failed: %s", reply.errorString())
            return None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if status != 200:
            log.info("update check: HTTP status %s", status)
            return None
        body = bytes(reply.read(MAX_BODY_BYTES + 1).data())
        if len(body) > MAX_BODY_BYTES:
            log.info("update check: the answer is too large")
            return None
        release = parse_latest_release(body)
        if release is None:
            log.info("update check: GitHub's answer names no usable release")
        else:
            log.info("update check: the latest release is %s", release.tag)
        return release
