"""Modal dialogs behind a small interface, so MainWindow tests can use FakeDialogs."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from clipper.core.session import VIDEO_EXTENSIONS


class QtDialogs(QObject):
    """Production dialogs. Set ``parent_widget`` to the main window once it exists."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__()
        self.parent_widget = parent
        self._last_dir = ""

    def _box(self, icon: QMessageBox.Icon, title: str, text: str) -> QMessageBox:
        box = QMessageBox(self.parent_widget)
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setText(text)
        return box

    def error(self, title: str, text: str, details: str = "") -> None:
        box = self._box(QMessageBox.Icon.Critical, title, text)
        if details:
            box.setDetailedText(details)
        box.exec()

    def confirm_overwrite(self, path: Path) -> bool:
        box = self._box(
            QMessageBox.Icon.Question,
            self.tr("File exists"),
            self.tr("{name} already exists.\nDo you want to replace it?").format(name=path.name),
        )
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    def confirm_overwrite_all(self, paths: Sequence[Path]) -> bool:
        shown = [p.name for p in paths[:10]]
        lines = [self.tr("These files already exist:"), *shown]
        if len(paths) > 10:
            lines.append(self.tr("…and {count} more").format(count=len(paths) - 10))
        lines += ["", self.tr("Do you want to replace them?")]
        box = self._box(QMessageBox.Icon.Question, self.tr("Files exist"), "\n".join(lines))
        overwrite = box.addButton(self.tr("Overwrite all"), QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is overwrite

    def confirm_discard_queue(self, count: int) -> bool:
        box = self._box(
            QMessageBox.Icon.Question,
            self.tr("Discard the clip queue?"),
            self.tr("Queued clips not cut yet: {count}. They will be discarded.").format(
                count=count
            ),
        )
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    def choose_folder(self, suggested: Path) -> Path | None:
        name = QFileDialog.getExistingDirectory(
            self.parent_widget, self.tr("Folder for the clips"), str(suggested)
        )
        return Path(name) if name else None

    def confirm_quit_during_cut(self) -> bool:
        box = self._box(
            QMessageBox.Icon.Question,
            self.tr("Stop the cut?"),
            self.tr(
                "A cut is still running. Stop it and close the app?\n"
                "The unfinished clip will be deleted."
            ),
        )
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    def choose_source(self) -> Path | None:
        patterns = " ".join(f"*{ext}" for ext in VIDEO_EXTENSIONS)
        filters = ";;".join(
            [
                self.tr("Video files ({patterns})").format(patterns=patterns),
                self.tr("All files (*)"),
            ]
        )
        name, _ = QFileDialog.getOpenFileName(
            self.parent_widget, self.tr("Open video"), self._last_dir, filters
        )
        if not name:
            return None
        self._last_dir = str(Path(name).parent)
        return Path(name)

    def choose_output(self, suggested: Path) -> Path | None:
        filters = ";;".join(
            [
                self.tr("MP4 video (*.mp4)"),
                self.tr("Matroska video (*.mkv)"),
                self.tr("QuickTime video (*.mov)"),
                self.tr("WebM video (*.webm)"),
                self.tr("All files (*)"),
            ]
        )
        selected = next(
            (f for f in filters.split(";;") if f"*{suggested.suffix.lower()})" in f), ""
        )
        name, _ = QFileDialog.getSaveFileName(
            self.parent_widget,
            self.tr("Save clip as"),
            str(suggested),
            filters,
            selected,
            # Overwriting is confirmed by MainWindow just before the cut starts.
            QFileDialog.Option.DontConfirmOverwrite,
        )
        return Path(name) if name else None
