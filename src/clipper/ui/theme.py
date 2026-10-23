"""Colours derived from the active palette, so custom painting follows the theme.

Phase 5 adds light/dark/system switching here (``ThemeMode``, ``apply_theme``).
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

FALLBACK_ACCENT = QColor("#3d8bfd")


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
