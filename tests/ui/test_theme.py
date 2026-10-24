from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from tests.support.phase import require

theme = require("clipper.ui.theme", phase=5)

pytestmark = [pytest.mark.phase(5)]


@pytest.fixture
def app(qapp: QApplication):
    app = qapp
    palette, style = app.palette(), app.style().name()
    yield app
    app.setPalette(palette)
    app.setStyle(style)


@pytest.mark.req("F22")
def test_dark_and_light_palettes(app) -> None:
    theme.apply_theme(app, theme.ThemeMode.DARK)
    assert app.style().name().lower() == "fusion"
    assert app.palette().color(QPalette.ColorRole.Window).lightness() < 128
    assert app.palette().color(QPalette.ColorRole.WindowText).lightness() > 128
    theme.apply_theme(app, theme.ThemeMode.LIGHT)
    assert app.palette().color(QPalette.ColorRole.Window).lightness() > 128
    assert app.palette().color(QPalette.ColorRole.WindowText).lightness() < 128


@pytest.mark.req("F22")
def test_timeline_colours_come_from_the_theme(app) -> None:
    theme.apply_theme(app, theme.ThemeMode.DARK)
    dark = theme.timeline_colors(app.palette())
    theme.apply_theme(app, theme.ThemeMode.LIGHT)
    light = theme.timeline_colors(app.palette())
    assert set(dark) == set(light) >= {"track", "selection", "handle", "playhead", "keyframe"}
    assert dark["track"] != light["track"]


@pytest.mark.req("F22")
def test_system_mode_follows_the_os(app) -> None:
    theme.apply_theme(app, theme.ThemeMode.SYSTEM)  # must not raise on any platform
    assert app.style().name().lower() == "fusion"


@pytest.mark.req("F22", "N2")
def test_timeline_repaints_on_theme_change(app, harness, qtbot) -> None:
    h = harness()
    h.load(100)
    timeline = h.child("timeline")
    theme.apply_theme(app, theme.ThemeMode.DARK)
    qtbot.wait(50)
    dark = timeline.grab().toImage()
    theme.apply_theme(app, theme.ThemeMode.LIGHT)
    qtbot.wait(50)
    light = timeline.grab().toImage()
    assert dark != light


@pytest.mark.req("F22")
def test_theme_values_match_the_settings() -> None:
    assert [m.value for m in theme.ThemeMode] == ["system", "light", "dark"]
    assert theme.ThemeMode("dark") is theme.ThemeMode.DARK


@pytest.mark.req("F22", "N2")
def test_window_colours_follow_the_theme(app, harness, qtbot) -> None:
    h = harness(tools_found=False)  # shows the missing-FFmpeg banner
    theme.apply_theme(app, theme.ThemeMode.DARK)
    qtbot.wait(20)
    assert theme.DARK_TOKENS.banner_bg in h.window.styleSheet()
    theme.apply_theme(app, theme.ThemeMode.LIGHT)
    qtbot.wait(20)
    assert theme.LIGHT_TOKENS.banner_bg in h.window.styleSheet()


@pytest.mark.req("F22")
def test_system_after_an_explicit_theme_still_uses_fusion(app) -> None:
    theme.apply_theme(app, theme.ThemeMode.DARK)
    theme.apply_theme(app, theme.ThemeMode.SYSTEM)
    assert app.style().name().lower() == "fusion"
    assert app.styleHints().colorScheme() != Qt.ColorScheme.Dark or (
        app.palette().color(QPalette.ColorRole.Window).lightness() < 128
    )
