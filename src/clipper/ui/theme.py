"""Light, dark and system themes, and colours derived from the active palette, so
custom painting follows the theme.

Every theme uses Fusion, which draws the same on every platform and takes any palette.
The colours come from two ``ThemeTokens`` tables; widgets read them through the palette
(``timeline_colors``) or ``tokens_for(palette)``, never as literals of their own.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

FALLBACK_ACCENT = QColor("#3d8bfd")
MODE_PROPERTY = "clipperThemeMode"


class ThemeMode(Enum):
    """The values match ``AppSettings.theme``."""

    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"


@dataclass(frozen=True)
class ThemeTokens:
    window: str
    base: str
    alternate_base: str
    text: str
    button: str
    mid: str
    placeholder: str
    disabled_text: str
    highlight: str
    highlighted_text: str
    link: str
    # The main window's own colours (see main_window.window_style).
    banner_bg: str
    banner_fg: str
    banner_border: str
    error: str
    error_bg: str  # the fill of a field with an invalid value


LIGHT_TOKENS = ThemeTokens(
    window="#efefef",
    base="#ffffff",
    alternate_base="#f5f5f5",
    text="#1f1f1f",
    button="#efefef",
    mid="#a0a0a0",
    placeholder="#6e6e6e",
    disabled_text="#9e9e9e",
    highlight="#3d8bfd",
    highlighted_text="#ffffff",
    link="#0b57d0",
    banner_bg="#fff3cd",
    banner_fg="#664d03",
    banner_border="#ffda6a",
    error="#d32f2f",
    error_bg="rgba(211, 47, 47, 0.12)",
)

DARK_TOKENS = ThemeTokens(
    window="#202124",
    base="#17181a",
    alternate_base="#26272b",
    text="#e8eaed",
    button="#2b2c30",
    mid="#5f6368",
    placeholder="#9aa0a6",
    disabled_text="#6f7378",
    highlight="#3d8bfd",
    highlighted_text="#ffffff",
    link="#8ab4f8",
    banner_bg="#3a3000",
    banner_fg="#ffe08a",
    banner_border="#806a00",
    error="#ff6b6b",
    error_bg="rgba(255, 107, 107, 0.16)",
)


def palette_for(tokens: ThemeTokens) -> QPalette:
    role, group = QPalette.ColorRole, QPalette.ColorGroup
    palette = QPalette()
    colors = {
        role.Window: tokens.window,
        role.WindowText: tokens.text,
        role.Base: tokens.base,
        role.AlternateBase: tokens.alternate_base,
        role.Text: tokens.text,
        role.Button: tokens.button,
        role.ButtonText: tokens.text,
        role.BrightText: "#ffffff",
        role.Mid: tokens.mid,
        role.PlaceholderText: tokens.placeholder,
        role.Highlight: tokens.highlight,
        role.HighlightedText: tokens.highlighted_text,
        role.Link: tokens.link,
        role.ToolTipBase: tokens.base,
        role.ToolTipText: tokens.text,
    }
    for color_role, value in colors.items():
        palette.setColor(color_role, QColor(value))
    # The bevel roles draw frames and separators; Qt's defaults are white and black.
    button = QColor(tokens.button)
    palette.setColor(role.Light, button.lighter(150))
    palette.setColor(role.Midlight, button.lighter(115))
    palette.setColor(role.Dark, button.darker(200))
    palette.setColor(role.Shadow, button.darker(300))
    for color_role in (role.Text, role.ButtonText, role.WindowText):
        palette.setColor(group.Disabled, color_role, QColor(tokens.disabled_text))
    return palette


def tokens_for(palette: QPalette) -> ThemeTokens:
    dark = palette.color(QPalette.ColorRole.Window).lightness() < 128
    return DARK_TOKENS if dark else LIGHT_TOKENS


def apply_theme(app: QApplication, mode: ThemeMode) -> None:
    """Switch ``app`` to ``mode`` now. SYSTEM keeps following the OS while the app runs."""
    app.setProperty(MODE_PROPERTY, mode.value)  # set first: the scheme change below re-enters
    hints = app.styleHints()
    # Also gives Windows 11 a title bar that matches. Unknown hands the choice back to the OS.
    hints.setColorScheme(
        {ThemeMode.LIGHT: Qt.ColorScheme.Light, ThemeMode.DARK: Qt.ColorScheme.Dark}.get(
            mode, Qt.ColorScheme.Unknown
        )
    )
    if not app.property("clipperThemeHooked"):
        app.setProperty("clipperThemeHooked", True)
        hints.colorSchemeChanged.connect(lambda _scheme: _follow_system(app))
    _apply(app)


def current_mode(app: QApplication) -> ThemeMode:
    try:
        return ThemeMode(app.property(MODE_PROPERTY))
    except ValueError:
        return ThemeMode.SYSTEM


def _follow_system(app: QApplication) -> None:
    if current_mode(app) is ThemeMode.SYSTEM:
        _apply(app)


def _apply(app: QApplication) -> None:
    if app.style().name().lower() != "fusion":
        app.setStyle("Fusion")
    mode = current_mode(app)
    dark = mode is ThemeMode.DARK or (
        mode is ThemeMode.SYSTEM and app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    )
    app.setPalette(palette_for(DARK_TOKENS if dark else LIGHT_TOKENS))


def timeline_colors(palette: QPalette) -> dict[str, QColor]:
    highlight = palette.color(QPalette.ColorRole.Highlight)
    if highlight.hsvSaturation() < 60:  # grey highlight: the range would be invisible
        highlight = FALLBACK_ACCENT
    selection = QColor(highlight)
    selection.setAlpha(110)
    dark = palette.color(QPalette.ColorRole.Window).lightness() < 128
    return {
        "track": palette.color(QPalette.ColorRole.Base).darker(115 if dark else 108),
        "selection": selection,
        "handle": highlight,
        "playhead": QColor("#ff5252") if dark else QColor("#d32f2f"),
        "keyframe": palette.color(QPalette.ColorRole.PlaceholderText),
        "shade": QColor(0, 0, 0, 140 if dark else 100),  # over the part that isn't cut
    }
