"""The bar at the top of the window that says a newer version is out (issue #47).

Not modal and never focused on its own: it doesn't interrupt playback or a cut.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget


class UpdateNotice(QFrame):
    download_clicked = Signal()
    skip_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("updateNotice")
        self.label = QLabel()
        self.label.setObjectName("updateNoticeLabel")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.download_button = QPushButton(self.tr("Download"))
        self.download_button.setObjectName("updateDownloadButton")
        self.download_button.setToolTip(self.tr("Open the release page in your browser"))
        self.skip_button = QPushButton(self.tr("Skip this version"))
        self.skip_button.setObjectName("updateSkipButton")
        self.later_button = QPushButton(self.tr("Later"))
        self.later_button.setObjectName("updateLaterButton")
        self.later_button.setToolTip(self.tr("Hide this until the next start"))

        self.download_button.clicked.connect(self.download_clicked.emit)
        self.skip_button.clicked.connect(self.skip_clicked.emit)
        self.later_button.clicked.connect(self.hide)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.addWidget(self.label, 1)
        for button in (self.download_button, self.skip_button, self.later_button):
            layout.addWidget(button)
        self.hide()

    def show_release(self, version: str) -> None:
        self.label.setText(self.tr("Clipper Pro {version} is available.").format(version=version))
        self.show()
