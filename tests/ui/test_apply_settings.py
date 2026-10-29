from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.builders import media_info
from tests.support.phase import require

apply_settings = require("clipper.ui.apply_settings", phase=5)
dialog_mod = require("clipper.ui.settings_dialog", phase=5)
settings_mod = require("clipper.platform.settings", phase=5)
session_mod = require("clipper.core.session", phase=5)
theme_mod = require("clipper.ui.theme", phase=5)

SettingsChanges = dialog_mod.SettingsChanges
CutMode = session_mod.CutMode
ThemeMode = theme_mod.ThemeMode

pytestmark = [pytest.mark.phase(5)]


@pytest.fixture
def settings(tmp_path: Path):
    return settings_mod.AppSettings(tmp_path / "settings.ini")


@pytest.fixture
def session():
    return session_mod.Session()


@pytest.fixture
def themes(qapp, monkeypatch) -> list:
    applied: list = []
    monkeypatch.setattr(apply_settings, "apply_theme", lambda app, mode: applied.append(mode))
    return applied


def apply(changes, settings, session, qapp, ask_restart=lambda: False) -> bool:
    return apply_settings.apply_changes(
        changes, settings, app=qapp, session=session, ask_restart=ask_restart
    )


@pytest.mark.req("F22")
def test_a_changed_theme_is_applied_now(settings, session, qapp, themes) -> None:
    settings.theme = "dark"
    assert apply(SettingsChanges(True, False, False), settings, session, qapp) is False
    assert themes == [ThemeMode.DARK]


@pytest.mark.req("F22")
def test_an_unchanged_theme_is_left_alone(settings, session, qapp, themes) -> None:
    apply(SettingsChanges(False, False, False), settings, session, qapp)
    assert themes == []


@pytest.mark.req("F23")
def test_a_new_default_mode_applies_when_nothing_is_open(settings, session, qapp, themes) -> None:
    settings.default_mode = CutMode.ACCURATE
    apply(SettingsChanges(False, True, False), settings, session, qapp)
    assert session.mode is CutMode.ACCURATE


@pytest.mark.req("F23")
def test_an_open_clip_keeps_its_mode(settings, session, qapp, themes, tmp_path: Path) -> None:
    session.load(tmp_path / "film.mp4", media_info(100.0))
    before = session.mode
    settings.default_mode = CutMode.ACCURATE if before is CutMode.FAST_COPY else CutMode.FAST_COPY
    apply(SettingsChanges(False, True, False), settings, session, qapp)
    assert session.mode is before


@pytest.mark.req("F23")
def test_restart_is_asked_only_when_needed(settings, session, qapp, themes) -> None:
    asked: list[int] = []

    def ask() -> bool:
        asked.append(1)
        return True

    assert apply(SettingsChanges(False, False, False), settings, session, qapp, ask) is False
    assert asked == []


@pytest.mark.req("F23")
def test_restart_follows_the_answer(settings, session, qapp, themes) -> None:
    changes = SettingsChanges(False, False, True)
    assert apply(changes, settings, session, qapp, lambda: True) is True
    assert apply(changes, settings, session, qapp, lambda: False) is False
