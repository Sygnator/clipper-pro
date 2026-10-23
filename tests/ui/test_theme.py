from __future__ import annotations

import pytest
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
