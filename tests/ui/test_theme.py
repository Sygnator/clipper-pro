from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication, QProxyStyle

from tests.support.phase import require

theme = require("clipper.ui.theme", phase=5)

pytestmark = [pytest.mark.phase(5)]


def uses_fusion(app: QApplication) -> bool:
    """Fusion itself, or a proxy style drawing with Fusion."""
    style = app.style()
    base = style.baseStyle() if isinstance(style, QProxyStyle) else style
    return base.name().lower() == "fusion"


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
    assert uses_fusion(app)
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
    required = {"track", "selection", "handle", "playhead", "keyframe", "waveform"}
    assert set(dark) == set(light) >= required
    assert dark["track"] != light["track"]


@pytest.mark.req("F22")
def test_system_mode_follows_the_os(app) -> None:
    theme.apply_theme(app, theme.ThemeMode.SYSTEM)  # must not raise on any platform
    assert uses_fusion(app)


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
    assert uses_fusion(app)
    assert app.styleHints().colorScheme() != Qt.ColorScheme.Dark or (
        app.palette().color(QPalette.ColorRole.Window).lightness() < 128
    )


@pytest.mark.req("F22")
@pytest.mark.parametrize("tokens", ["LIGHT_TOKENS", "DARK_TOKENS"])
def test_buttons_stand_out_from_the_window(tokens: str) -> None:
    """Testers couldn't see the buttons when the light theme used one grey for both."""
    from PySide6.QtGui import QColor

    t = getattr(theme, tokens)
    window, button = QColor(t.window), QColor(t.button)
    assert abs(button.lightness() - window.lightness()) >= 10
    disabled = QColor(t.disabled_text)
    assert abs(disabled.lightness() - button.lightness()) >= 60  # disabled labels stay legible


@pytest.mark.req("F22")
def test_disabled_buttons_keep_their_frame(app, qtbot) -> None:
    """Testers couldn't find the buttons below the timeline before a video was loaded:
    Fusion faded the frame of disabled buttons. Only the text may change."""
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QPushButton

    theme.apply_theme(app, theme.ThemeMode.LIGHT)
    frames = []
    for enabled in (True, False):
        button = QPushButton("Cut")
        qtbot.addWidget(button)
        button.setEnabled(enabled)
        button.setDefault(not enabled)  # a disabled default button must not glow either
        button.resize(100, 30)
        image = button.grab().toImage()
        frames.append(QColor(image.pixel(0, image.height() // 2)).name())
    assert frames[0] == frames[1]
