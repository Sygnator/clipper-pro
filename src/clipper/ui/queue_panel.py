"""The Clips panel: the Cut queue as a list, with its folder and the Cut all button.

It reads the Session and never changes it: every user action is a signal that the
window turns into a Session change (ADR 0012). The rows are rebuilt only when the
queue or the Source changed, because Range drags notify the Session many times a
second and must not kill an open rename editor.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFocusEvent, QFontMetrics, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from clipper.core.queue import CutQueue, QueuedCut, QueuedCutState, default_subfolder
from clipper.core.queue import is_usable_file_name as usable_name
from clipper.core.session import Session
from clipper.core.timecode import format_time
from clipper.ui.theme import tokens_for

ERROR_LINES = 5  # how much of FFmpeg's tail a failed row's tooltip shows


def _named[W: QWidget](widget: W, name: str) -> W:
    widget.setObjectName(name)
    return widget


class _ElidedLabel(QLabel):
    """A label that shortens its text in the middle instead of widening the panel."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setObjectName(name)
        self._full = ""
        self.setMinimumWidth(40)

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        metrics = QFontMetrics(self.font())
        self.setText(metrics.elidedText(self._full, Qt.TextElideMode.ElideMiddle, self.width()))


class _Row(QWidget):
    """One Queued cut: number, state mark, file name and times, plus the ⋯ menu."""

    rename_confirmed = Signal(int, str)
    rename_cancelled = Signal(int)

    def __init__(
        self, cut: QueuedCut, suffix: str, tooltip: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.number = cut.number
        self._suffix = suffix
        self._name = cut.name
        self._edit: QLineEdit | None = None
        self.number_label = QLabel(f"{cut.number:02d}")
        self.number_label.setStyleSheet("font-weight: bold;")
        self.state_label = _named(QLabel(), "queueStateLabel")
        self.name_label = _named(QLabel(cut.name), "queueNameLabel")
        self.range_label = QLabel(f"{format_time(cut.start)}–{format_time(cut.end)}")  # noqa: RUF001
        self.range_label.setEnabled(False)  # greyed, like a caption
        self.menu_button = _named(QToolButton(), "queueMenuButton")
        self.menu_button.setText("⋯")
        self.menu_button.setAutoRaise(True)
        self.menu_button.setToolTip(self.tr("More"))
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu(self.menu_button)
        self.rename_action = self.menu.addAction(self.tr("Rename…"))
        self.edit_action = self.menu.addAction(self.tr("Edit range"))
        self.show_action = self.menu.addAction(self.tr("Show in folder"))
        self.remove_action = self.menu.addAction(self.tr("Remove"))
        self.show_action.setEnabled(cut.state is QueuedCutState.DONE and cut.saved is not None)
        self.menu_button.setMenu(self.menu)

        self._first_line = QHBoxLayout()
        self._first_line.setSpacing(6)
        self._first_line.addWidget(self.number_label)
        self._first_line.addWidget(self.state_label)
        self._first_line.addWidget(self.name_label, 1)
        lines = QVBoxLayout()
        lines.setSpacing(0)
        lines.addLayout(self._first_line)
        lines.addWidget(self.range_label)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(6, 3, 2, 3)
        outer.addLayout(lines, 1)
        outer.addWidget(self.menu_button)

        self.setToolTip(tooltip)
        self.set_state(cut.state, None)

    def set_state(self, state: QueuedCutState, percent: int | None) -> None:
        if percent is not None:
            text = f"{percent}%"
        elif state is QueuedCutState.DONE:
            text = "✓"
        elif state is QueuedCutState.FAILED:
            text = "✗"
        else:
            text = ""
        self.state_label.setText(text)
        self.state_label.setVisible(bool(text))

    def set_bold(self, bold: bool) -> None:
        self.name_label.setStyleSheet("font-weight: bold;" if bold else "")

    def set_problem(self, color: str) -> None:
        self.name_label.setStyleSheet(f"color: {color};")

    def start_rename(self) -> None:
        if self._edit is not None:
            return
        edit = _named(_RenameEdit(), "queueRenameEdit")
        stem = self._name.removesuffix(self._suffix) if self._suffix else self._name
        edit.setText(stem)
        edit.confirmed.connect(self._confirm)
        edit.cancelled.connect(self._cancel_rename)
        self._edit = edit
        self.name_label.hide()
        self._first_line.insertWidget(2, edit, 1)
        edit.setFocus()
        edit.selectAll()

    def is_renaming(self) -> bool:
        return self._edit is not None

    def cancel_rename(self) -> None:
        if self._edit is not None:
            self._close_edit()

    def _close_edit(self) -> None:
        edit, self._edit = self._edit, None
        if edit is not None:
            edit.blockSignals(True)
            self._first_line.removeWidget(edit)
            edit.hide()
            edit.deleteLater()
        self.name_label.show()

    def _confirm(self, text: str) -> None:
        self._close_edit()
        self.rename_confirmed.emit(self.number, text.strip())

    def _cancel_rename(self) -> None:
        self._close_edit()
        self.rename_cancelled.emit(self.number)


class _RenameEdit(QLineEdit):
    """Enter confirms, Esc or losing focus cancels."""

    confirmed = Signal(str)
    cancelled = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.returnPressed.connect(lambda: self.confirmed.emit(self.text()))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if event.reason() not in (
            Qt.FocusReason.PopupFocusReason,
            Qt.FocusReason.ActiveWindowFocusReason,
        ):
            self.cancelled.emit()


class QueuePanel(QWidget):
    selected = Signal(int)
    edit_requested = Signal(int)
    rename_requested = Signal(int, str)
    remove_requested = Signal(int)
    show_requested = Signal(object)  # (path: Path) the saved clip
    folder_requested = Signal()
    subfolder_toggled = Signal(bool)
    cut_all_requested = Signal()

    def __init__(self, session: Session, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("queuePanel")
        self.session = session
        self._shown: tuple[CutQueue, Path | None] | None = None
        self._source: Path | None = None
        self._rows: dict[int, _Row] = {}
        self._running = False
        self._progress: tuple[int, float] | None = None
        self._editing: int | None = None
        self._problems: set[int] = set()

        self.title = _named(QLabel(), "queueTitle")
        self.title.setStyleSheet("font-weight: bold;")
        self.empty_hint = _named(QLabel(), "queueEmptyHint")
        self.empty_hint.setWordWrap(True)
        self.list = _named(QListWidget(), "queueList")
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.itemClicked.connect(self._on_clicked)
        self.list.itemDoubleClicked.connect(self._on_double_clicked)

        self.folder_title = QLabel(self.tr("Folder:"))
        self.folder_label = _ElidedLabel("queueFolderLabel")
        self.folder_button = _named(QPushButton(self.tr("Change…")), "queueFolderButton")
        self.folder_button.clicked.connect(self.folder_requested)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_title)
        folder_row.addWidget(self.folder_label, 1)
        folder_row.addWidget(self.folder_button)

        self.subfolder_check = _named(
            QCheckBox(self.tr("Save in a new folder")), "queueSubfolderCheck"
        )
        self.subfolder_check.toggled.connect(self._on_subfolder_toggled)
        self.subfolder_edit = _named(QLineEdit(), "queueSubfolderEdit")
        self.subfolder_edit.setProperty("invalid", False)
        self.subfolder_edit.setEnabled(False)
        self.subfolder_edit.textChanged.connect(self._check_subfolder)

        self.cut_all_button = _named(QPushButton(), "cutAllButton")
        self.cut_all_button.clicked.connect(self.cut_all_requested)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.title)
        layout.addWidget(self.empty_hint)
        layout.addWidget(self.list, 1)
        layout.addLayout(folder_row)
        layout.addWidget(self.subfolder_check)
        layout.addWidget(self.subfolder_edit)
        layout.addWidget(self.cut_all_button)
        self.setMinimumWidth(220)

        session.subscribe(self._on_session)
        self._rebuild()

    # ------------------------------------------------------------------ public
    def set_add_key(self, text: str) -> None:
        self.empty_hint.setText(
            self.tr("Set a range and press Add to queue ({key}).").format(key=text)
        )

    def selected_number(self) -> int | None:
        item = self.list.currentItem()
        if item is None or not item.isSelected():
            return None
        return _number(item)

    def select(self, number: int | None) -> None:
        if number is None or number not in self._rows:
            self.list.clearSelection()
            self.list.setCurrentRow(-1)
            return
        item = self._item(number)
        if item is not None:
            self.list.setCurrentItem(item)
            self.list.scrollToItem(item)

    def start_rename(self, number: int) -> None:
        if (row := self._rows.get(number)) is not None:
            row.start_rename()

    def cancel_rename(self) -> bool:
        """Close an open rename editor; True if there was one."""
        renaming = [row for row in self._rows.values() if row.is_renaming()]
        for row in renaming:
            row.cancel_rename()
        return bool(renaming)

    def set_running(self, running: bool) -> None:
        self._running = running
        self.list.setEnabled(not running)
        self.folder_button.setEnabled(not running)
        self.subfolder_check.setEnabled(not running)
        self.subfolder_edit.setEnabled(self.subfolder_check.isChecked() and not running)

    def set_progress(self, number: int | None, fraction: float) -> None:
        previous = self._progress
        self._progress = None if number is None else (number, fraction)
        for n in {previous[0] if previous else None, number} - {None}:
            self._show_state(n)  # pyright: ignore[reportArgumentType]

    def set_editing(self, number: int | None) -> None:
        previous, self._editing = self._editing, number
        for n in (previous, number):
            if n is not None and (row := self._rows.get(n)) is not None:
                row.set_bold(n == number)

    def set_cut_all_enabled(self, enabled: bool, tooltip: str) -> None:
        self.cut_all_button.setEnabled(enabled)
        self.cut_all_button.setToolTip(tooltip)

    def mark_problems(self, numbers: set[int]) -> None:
        """Colour those rows as errors until the next rebuild."""
        self._problems = set(numbers)
        color = tokens_for(self.palette()).error
        for number in numbers:
            if (row := self._rows.get(number)) is not None:
                row.set_problem(color)

    def subfolder(self) -> str | None:
        return self.subfolder_edit.text().strip() if self.subfolder_check.isChecked() else None

    def set_subfolder_checked(self, checked: bool) -> None:
        self.subfolder_check.setChecked(checked)

    # ------------------------------------------------------------------ session
    def _on_session(self) -> None:
        self._update_folder()
        current = (self.session.queue, self.session.source)
        if current != self._shown:
            self._rebuild()

    def _rebuild(self) -> None:
        s = self.session
        queue = s.queue
        keep = self.selected_number()
        if s.source != self._source:
            self._source = s.source
            self.subfolder_edit.setText(default_subfolder(s.source) if s.source else "")
            self._progress = None
            self._editing = None
        self._shown = (queue, s.source)
        self._problems.clear()
        self._rows.clear()
        self.list.clear()
        suffix = s.source.suffix if s.source is not None else ""
        for cut in queue.ordered():
            row = _Row(cut, suffix, self._tooltip(cut))
            row.rename_confirmed.connect(self.rename_requested)
            number = cut.number
            row.rename_action.triggered.connect(lambda _=False, n=number: self.start_rename(n))
            row.edit_action.triggered.connect(lambda _=False, n=number: self.edit_requested.emit(n))
            row.remove_action.triggered.connect(
                lambda _=False, n=number: self.remove_requested.emit(n)
            )
            row.show_action.triggered.connect(
                lambda _=False, c=cut: c.saved is not None and self.show_requested.emit(c.saved)
            )
            row.menu_button.setEnabled(not self._running)
            if self._editing == number:
                row.set_bold(True)
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, number)
            item.setSizeHint(row.sizeHint())
            item.setToolTip(row.toolTip())
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
            self._rows[number] = row
            self._show_state(number)
        self.select(keep)
        count = len(queue.cuts)
        self.title.setText(self.tr("Clips ({count})").format(count=count))
        self.empty_hint.setVisible(count == 0)
        self.cut_all_button.setText(self.tr("Cut all ({count})").format(count=len(queue.pending())))
        self._update_folder()

    def _show_state(self, number: int) -> None:
        row = self._rows.get(number)
        if row is None:
            return
        state = self.session.queue.get(number).state
        percent = None
        if self._progress is not None and self._progress[0] == number:
            percent = round(self._progress[1] * 100)
        row.set_state(state, percent)

    def _tooltip(self, cut: QueuedCut) -> str:
        if cut.state is QueuedCutState.FAILED:
            tail = "\n".join(cut.error.strip().splitlines()[-ERROR_LINES:])
            return f"{self.tr('Cutting failed:')}\n{tail}".strip()
        if cut.state is QueuedCutState.DONE and cut.saved is not None:
            return str(cut.saved)
        return ""

    def _update_folder(self) -> None:
        folder = self.session.queue_folder
        self.folder_label.set_full_text(str(folder) if folder is not None else "")

    # ------------------------------------------------------------------ list
    def _item(self, number: int) -> QListWidgetItem | None:
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item is not None and _number(item) == number:
                return item
        return None

    def _on_clicked(self, item: QListWidgetItem) -> None:
        self.selected.emit(_number(item))

    def _on_double_clicked(self, item: QListWidgetItem) -> None:
        self.edit_requested.emit(_number(item))

    # ------------------------------------------------------------------ subfolder
    def _on_subfolder_toggled(self, checked: bool) -> None:
        self.subfolder_edit.setEnabled(checked and not self._running)
        self.subfolder_toggled.emit(checked)

    def _check_subfolder(self, text: str) -> None:
        invalid = not usable_name(text.strip())
        if bool(self.subfolder_edit.property("invalid")) == invalid:
            return
        self.subfolder_edit.setProperty("invalid", invalid)
        style = self.subfolder_edit.style()
        style.unpolish(self.subfolder_edit)  # re-apply the window's [invalid="true"] rule
        style.polish(self.subfolder_edit)


def _number(item: QListWidgetItem) -> int:
    value = item.data(Qt.ItemDataRole.UserRole)
    assert isinstance(value, int)
    return value
