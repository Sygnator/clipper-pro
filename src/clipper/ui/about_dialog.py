"""About Clipper Pro: the version, the FFmpeg in use and the bundled licences.

REBUILD_PLAN §8.4: the dialog lists every licence file shipped in ``licenses/``.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from clipper import APP_NAME
from clipper.core.ffmpeg.readiness import Readiness, Ready, Unsupported

PROJECT_URL = "https://github.com/Sygnator/clipper-pro"
ISSUES_URL = f"{PROJECT_URL}/issues"


def _first_line(path: Path) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return lines[0].strip() if lines else ""


class AboutDialog(QDialog):
    def __init__(
        self,
        version: str,
        ffmpeg: Readiness,
        licenses_dir: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("About Clipper Pro"))
        self.licenses_dir = licenses_dir

        # Rich text with links: whatever FFmpeg reports is shown as text, never as markup.
        build = escape(_first_line(licenses_dir / "FFmpeg-BUILD.txt"))
        lines = [
            f"<h3>{APP_NAME} {escape(version)}</h3>",
            self.tr("Lossless video trimming on top of FFmpeg."),
            "<br>" + self.tr("FFmpeg: {version}").format(version=escape(self._ffmpeg_text(ffmpeg))),
        ]
        if build:
            lines.append("<br>" + self.tr("FFmpeg build: {build}").format(build=build))
        lines.append(
            "<p>"
            + self.tr(
                '<a href="{source}">Source code</a> · <a href="{issues}">Report a problem</a>'
            ).format(source=PROJECT_URL, issues=ISSUES_URL)
            + "</p>"
        )
        summary = QLabel("".join(lines))
        summary.setObjectName("aboutSummary")
        summary.setOpenExternalLinks(True)
        summary.setWordWrap(True)

        notice = QLabel(
            self.tr(
                "Clipper Pro is free software under the GNU GPL version 3 or later and comes "
                "with no warranty. FFmpeg is licensed under the GNU GPL version 3 and runs as a "
                "separate program. Qt and PySide6 are licensed under the GNU LGPL version 3. The "
                "files below have the details and say how to get the source code."
            )
        )
        notice.setObjectName("aboutLicenceNotice")
        notice.setWordWrap(True)

        self.license_list = QListWidget()
        self.license_list.setObjectName("licenseList")
        for path in sorted(licenses_dir.glob("*.txt")) if licenses_dir.is_dir() else []:
            item = QListWidgetItem(path.name)
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            self.license_list.addItem(item)
        self.license_list.itemDoubleClicked.connect(
            lambda item: QDesktopServices.openUrl(
                QUrl.fromLocalFile(item.data(Qt.ItemDataRole.UserRole))
            )
        )

        self.open_button = QPushButton(self.tr("Open the licences folder"))
        self.open_button.setObjectName("openLicensesButton")
        self.open_button.setEnabled(licenses_dir.is_dir())
        self.open_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(licenses_dir)))
        )

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(summary)
        layout.addWidget(notice)
        layout.addWidget(self.license_list)
        layout.addWidget(self.open_button)
        layout.addWidget(buttons)
        self.resize(520, 440)

    def _ffmpeg_text(self, ffmpeg: Readiness) -> str:
        """The version as ``ffmpeg -version`` names it, marked when it is too old."""
        match ffmpeg:
            case Ready(label=str() as label):
                return label
            case Unsupported(label=str() as label):
                return self.tr("{version} (unsupported)").format(version=label)
            case _:
                return self.tr("not found")
