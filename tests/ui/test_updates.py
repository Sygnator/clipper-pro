from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt

from tests.support.fakes import FakeReleaseFeed, FakeUpdateDialogs
from tests.support.phase import require

updates_ui = require("clipper.ui.updates", phase=6)
notice_mod = require("clipper.ui.update_notice", phase=6)
core = require("clipper.core.updates", phase=6)
settings_mod = require("clipper.platform.settings", phase=6)

NOW = 1_765_600_000.0
RELEASE = core.Release(core.Version((1, 3, 0)), "v1.3.0")
PAGE = "https://github.com/Sygnator/clipper-pro/releases/tag/v1.3.0"


@dataclass
class Rig:
    settings: Any
    feed: FakeReleaseFeed
    dialogs: FakeUpdateDialogs
    notice: Any
    opened: list[str]
    checker: Any


@pytest.fixture
def make(qtbot, tmp_path: Path):
    def build(running: str = "1.2.0", *, open_page: bool = False, clock=lambda: NOW, settings=None):
        settings = settings or settings_mod.AppSettings(tmp_path / "settings.ini")
        feed = FakeReleaseFeed()
        dialogs = FakeUpdateDialogs(open_page)
        notice = notice_mod.UpdateNotice()
        qtbot.addWidget(notice)
        opened: list[str] = []
        checker = updates_ui.UpdateChecker(
            settings,
            feed,
            notice,
            running=running,
            dialogs=dialogs,
            open_url=opened.append,
            clock=clock,
        )
        return Rig(settings, feed, dialogs, notice, opened, checker)

    return build


@pytest.mark.req("F29")
def test_automatic_check_shows_the_bar(make):
    r = make()
    r.checker.check_if_due()
    assert r.feed.fetches == 1
    r.feed.answer(RELEASE)
    assert not r.notice.isHidden()
    assert "1.3.0" in r.notice.label.text()
    assert r.opened == []
    assert r.dialogs.shown == []
    assert r.settings.last_update_check == NOW


@pytest.mark.req("F29")
def test_same_version_shows_nothing(make):
    r = make("1.3.0")
    r.checker.check_if_due()
    r.feed.answer(RELEASE)
    assert r.notice.isHidden()
    assert r.settings.last_update_check == NOW


@pytest.mark.req("F29")
def test_setting_off_means_no_automatic_fetch(make):
    r = make()
    r.settings.update_check = False
    r.checker.check_if_due()
    assert r.feed.fetches == 0


@pytest.mark.req("F29")
def test_once_a_day(make):
    r = make()
    r.settings.last_update_check = NOW - 3600
    r.checker.check_if_due()
    assert r.feed.fetches == 0
    r.settings.last_update_check = NOW - 24 * 3600
    r.checker.check_if_due()
    assert r.feed.fetches == 1


@pytest.mark.req("F29")
def test_failed_automatic_check_is_silent_and_not_recorded(make):
    r = make()
    r.checker.check_if_due()
    r.feed.answer(None)
    assert r.notice.isHidden()
    assert r.dialogs.shown == []
    assert r.settings.last_update_check is None


@pytest.mark.req("F29")
def test_download_opens_the_release_page(qtbot, make):
    r = make()
    r.checker.check_if_due()
    r.feed.answer(RELEASE)
    qtbot.mouseClick(r.notice.download_button, Qt.MouseButton.LeftButton)
    assert r.opened == [PAGE]
    assert r.notice.isHidden()


@pytest.mark.req("F29")
def test_skip_this_version(qtbot, make):
    r = make()
    r.checker.check_if_due()
    r.feed.answer(RELEASE)
    qtbot.mouseClick(r.notice.skip_button, Qt.MouseButton.LeftButton)
    assert r.settings.skipped_version == "1.3.0"
    assert r.notice.isHidden()

    later = make(settings=r.settings, clock=lambda: NOW + 2 * 86400)
    later.checker.check_if_due()
    assert later.feed.fetches == 1
    later.feed.answer(RELEASE)
    assert later.notice.isHidden()

    newer = make(settings=r.settings, clock=lambda: NOW + 4 * 86400)
    newer.checker.check_if_due()
    assert newer.feed.fetches == 1
    newer.feed.answer(core.Release(core.Version((1, 3, 1)), "v1.3.1"))
    assert not newer.notice.isHidden()
    assert "1.3.1" in newer.notice.label.text()


@pytest.mark.req("F29")
def test_later_hides_the_bar_only(qtbot, make):
    r = make()
    r.checker.check_if_due()
    r.feed.answer(RELEASE)
    qtbot.mouseClick(r.notice.later_button, Qt.MouseButton.LeftButton)
    assert r.notice.isHidden()
    assert r.settings.skipped_version == ""
    assert r.opened == []


@pytest.mark.req("F29")
@pytest.mark.parametrize("open_page", [True, False])
def test_manual_check_works_with_setting_off_and_ignores_skip(make, open_page):
    r = make(open_page=open_page)
    r.settings.update_check = False
    r.settings.skipped_version = "1.3.0"
    r.checker.check_now()
    assert r.feed.fetches == 1
    r.feed.answer(RELEASE)
    assert r.dialogs.shown == [("available", "1.3.0", "1.2.0")]
    assert r.opened == ([PAGE] if open_page else [])


@pytest.mark.req("F29")
def test_manual_check_up_to_date(make):
    r = make("1.3.0")
    r.checker.check_now()
    r.feed.answer(RELEASE)
    assert r.dialogs.shown == [("up_to_date", "1.3.0")]


@pytest.mark.req("F29")
def test_manual_check_failure(make):
    r = make()
    r.checker.check_now()
    r.feed.answer(None)
    assert r.dialogs.shown == [("failed",)]
    assert r.settings.last_update_check is None


@pytest.mark.req("F29")
def test_source_tree_never_nags(make):
    r = make("0+unknown")
    r.checker.check_if_due()
    r.feed.answer(RELEASE)
    assert r.notice.isHidden()
    r.checker.check_now()
    r.feed.answer(RELEASE)
    assert r.dialogs.shown == [("up_to_date", "0+unknown")]


@pytest.mark.req("F29")
def test_unwritable_settings_do_not_stop_the_notice(make, monkeypatch):
    r = make()

    def boom() -> None:
        raise OSError("read-only")

    monkeypatch.setattr(r.settings, "sync", boom)
    r.checker.check_if_due()
    r.feed.answer(RELEASE)
    assert not r.notice.isHidden()
