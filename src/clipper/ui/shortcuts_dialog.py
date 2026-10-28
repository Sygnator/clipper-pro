"""Keyboard shortcuts: a reference window, opened from Help or with F1.

The window hands it the shortcuts its menus carry, so the list can't drift from the
real bindings, plus the timeline's mouse gestures, which no menu can show.
"""

from __future__ import annotations

from collections.abc import Sequence
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget

Section = tuple[str, Sequence[tuple[str, str]]]  # (title, [(keys, what they do)])


class ShortcutsDialog(QDialog):
    def __init__(self, sections: Sequence[Section], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("shortcutsDialog")
        self.setWindowTitle(self.tr("Keyboard shortcuts"))

        parts: list[str] = []
        for title, rows in sections:
            parts.append(f"<h4>{escape(title)}</h4><table cellspacing='0' cellpadding='3'>")
            parts.extend(
                f"<tr><td width='160'><b>{escape(keys)}</b></td><td>{escape(what)}</td></tr>"
                for keys, what in rows
            )
            parts.append("</table>")
        table = QLabel("".join(parts))
        table.setObjectName("shortcutsTable")
        table.setTextFormat(Qt.TextFormat.RichText)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(table)
        layout.addWidget(buttons)
