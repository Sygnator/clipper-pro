"""The Range's two time fields: what they show, whether they parse, and how they reach the Session.

Every change goes into the Session through one path, ``Session.set_range``. A cut
commits both fields together, so start and end can be typed in any order (A3), and
a field that doesn't parse stops the commit (A4). Neither bound is clamped against
the other (ADR 0006). The window's stylesheet draws fields whose ``invalid``
property is true.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QLineEdit

from clipper.core.session import Session
from clipper.core.timecode import TimecodeError, format_time, parse_time


class RangeEditor(QObject):
    """Owns the start and end fields; the window only places them in its layout."""

    validity_changed = Signal()  # a field became invalid, or valid again

    def __init__(self, session: Session, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.session = session
        self._source = session.source
        self.start_edit = self._field("startEdit")
        self.end_edit = self._field("endEdit")
        session.subscribe(self._render)
        self._render()

    def is_valid(self) -> bool:
        """False while either field holds text that didn't parse."""
        return not (_invalid(self.start_edit) or _invalid(self.end_edit))

    def commit(self) -> bool:
        """Put both edited fields into the Session with one change.

        Returns False, and leaves the Session alone, if either field doesn't parse.
        """
        return self._commit((self.start_edit, self.end_edit))

    def set_start(self, seconds: float) -> None:
        """Set the start, replacing whatever was typed in its field."""
        self._clear(self.start_edit)
        self._apply(seconds, self.session.end)

    def set_end(self, seconds: float) -> None:
        """Set the end, replacing whatever was typed in its field."""
        self._clear(self.end_edit)
        self._apply(self.session.start, seconds)

    def _field(self, name: str) -> QLineEdit:
        field = QLineEdit()
        field.setObjectName(name)
        field.setPlaceholderText("HH:MM:SS.mmm")
        field.setToolTip(self.tr("Seconds, MM:SS or HH:MM:SS, with . or , before fractions"))
        field.setMaximumWidth(130)
        field.setProperty("invalid", False)
        field.editingFinished.connect(lambda: self._commit((field,)))
        return field

    def _commit(self, fields: tuple[QLineEdit, ...]) -> bool:
        start, end = self.session.start, self.session.end
        edited: list[QLineEdit] = []
        failed = False
        for field in fields:
            if not (field.isModified() or _invalid(field)):
                continue
            try:
                value = parse_time(field.text())
            except TimecodeError:
                self._set_invalid(field, True)
                failed = True
                continue
            self._set_invalid(field, False)  # its text is fine now, even if the other's isn't
            edited.append(field)
            if field is self.start_edit:
                start = value
            else:
                end = value
        if failed:
            return False  # the fields that did parse keep their text for the next commit
        if not edited:
            return True
        for field in edited:
            field.setModified(False)
        self._apply(start, end)
        return True

    def _apply(self, start: float, end: float) -> None:
        self.session.set_range(start, end)
        self._render()  # show the normalised text even if the value didn't change

    def _clear(self, field: QLineEdit) -> None:
        self._set_invalid(field, False)
        field.setModified(False)

    def _render(self) -> None:
        s = self.session
        if s.source != self._source:  # text typed for the previous Source doesn't apply
            self._source = s.source
            self._clear(self.start_edit)
            self._clear(self.end_edit)
        for field, value in ((self.start_edit, s.start), (self.end_edit, s.end)):
            if not field.isModified() and not _invalid(field):
                field.setText(format_time(value))

    def _set_invalid(self, field: QLineEdit, invalid: bool) -> None:
        if _invalid(field) == invalid:
            return
        field.setProperty("invalid", invalid)
        field.style().unpolish(field)  # re-apply the stylesheet's [invalid="true"] rule
        field.style().polish(field)
        self.validity_changed.emit()


def _invalid(field: QLineEdit) -> bool:
    return bool(field.property("invalid"))
