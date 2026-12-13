"""Telling the user that a newer version is out (issue #47, ADR 0010).

Automatic: once a day, if Settings allow it. It is silent when anything fails, and the
notice bar is all the user sees. Manual (Help → Check for updates…): always allowed, and
it answers in a dialog either way. Nothing is downloaded: Download opens the release
page in the browser.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Protocol

from PySide6.QtCore import QCoreApplication, QObject, Qt
from PySide6.QtWidgets import QMessageBox, QWidget

from clipper.core.updates import Release, is_due, newer_release, parse_version
from clipper.platform.settings import AppSettings
from clipper.ui.update_notice import UpdateNotice

log = logging.getLogger(__name__)


class Feed(Protocol):
    def fetch(self, on_done: Callable[[Release | None], None]) -> None: ...


class UpdateDialogs(Protocol):
    def up_to_date(self, running: str) -> None: ...

    def failed(self) -> None: ...

    def available(self, version: str, running: str) -> bool:
        """True when the user wants the download page."""
        ...


class UpdateChecker(QObject):
    def __init__(
        self,
        settings: AppSettings,
        feed: Feed,
        notice: UpdateNotice,
        *,
        running: str,
        dialogs: UpdateDialogs,
        open_url: Callable[[str], object],
        clock: Callable[[], float] = time.time,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.feed = feed
        self.notice = notice
        self.running = running
        self.dialogs = dialogs
        self.open_url = open_url
        self.clock = clock
        self._offered: Release | None = None
        notice.download_clicked.connect(self._download)
        notice.skip_clicked.connect(self._skip)

    def check_if_due(self) -> None:
        """The automatic check: at most once a day, and only if Settings allow it."""
        if self.settings.update_check and is_due(self.clock(), self.settings.last_update_check):
            self.feed.fetch(self._on_automatic)

    def check_now(self) -> None:
        """Help → Check for updates…: always asks, whatever the setting."""
        self.feed.fetch(self._on_manual)

    def _on_automatic(self, latest: Release | None) -> None:
        if latest is None:
            return  # silent; the next start tries again
        self._remember_check()
        newer = newer_release(latest, self.running)
        if newer is None or parse_version(self.settings.skipped_version) == newer.version:
            return
        self._offered = newer
        self.notice.show_release(str(newer.version))

    def _on_manual(self, latest: Release | None) -> None:
        if latest is None:
            self.dialogs.failed()
            return
        self._remember_check()
        newer = newer_release(latest, self.running)
        if newer is None:
            self.dialogs.up_to_date(self.running)
            return
        self.notice.hide()
        if self.dialogs.available(str(newer.version), self.running):
            self.open_url(newer.page_url)

    def _download(self) -> None:
        if self._offered is not None:
            self.open_url(self._offered.page_url)
        self.notice.hide()

    def _skip(self) -> None:
        if self._offered is not None:
            self.settings.skipped_version = str(self._offered.version)
            self._save()
        self.notice.hide()

    def _remember_check(self) -> None:
        self.settings.last_update_check = self.clock()
        self._save()

    def _save(self) -> None:
        try:
            self.settings.sync()
        except OSError as exc:  # a read-only portable folder: the next start checks again
            log.warning("could not save the update-check state: %s", exc)


class QtUpdateDialogs:
    """The manual check's answers, as message boxes over ``parent``."""

    def __init__(self, parent: QWidget) -> None:
        self.parent = parent

    def up_to_date(self, running: str) -> None:
        box = self._box(
            QMessageBox.Icon.Information,
            QCoreApplication.translate(
                "Updates", "You have the latest version ({version})."
            ).format(version=running),
        )
        box.exec()

    def failed(self) -> None:
        box = self._box(
            QMessageBox.Icon.Warning,
            QCoreApplication.translate(
                "Updates",
                "Could not check for updates. Check your internet connection and try again.",
            ),
        )
        box.exec()

    def available(self, version: str, running: str) -> bool:
        box = self._box(
            QMessageBox.Icon.Information,
            QCoreApplication.translate(
                "Updates", "Clipper Pro {version} is available. You have {running}."
            ).format(version=version, running=running),
        )
        open_page = box.addButton(
            QCoreApplication.translate("Updates", "Open the download page"),
            QMessageBox.ButtonRole.AcceptRole,
        )
        box.addButton(
            QCoreApplication.translate("Updates", "Not now"), QMessageBox.ButtonRole.RejectRole
        )
        box.exec()
        return box.clickedButton() is open_page

    def _box(self, icon: QMessageBox.Icon, text: str) -> QMessageBox:
        box = QMessageBox(
            icon, QCoreApplication.translate("Updates", "Updates"), text, parent=self.parent
        )
        box.setTextFormat(Qt.TextFormat.PlainText)
        return box
