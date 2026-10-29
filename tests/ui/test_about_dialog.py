from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QLabel, QListWidget, QPushButton

from tests.support.phase import require

about = require("clipper.ui.about_dialog", phase=5)
readiness = require("clipper.core.ffmpeg.readiness", phase=5)
locate = require("clipper.core.ffmpeg.locate", phase=5)

pytestmark = [pytest.mark.phase(5)]

TOOLS = locate.FfmpegTools(Path("ffmpeg"), Path("ffprobe"))
BUILD = "autobuild-2026-10-22-13-06/ffmpeg-n8.1.3-23-g5c4f5744cd-win64-gpl-shared-8.1.zip"


@pytest.fixture
def licenses(tmp_path: Path) -> Path:
    folder = tmp_path / "licenses"
    folder.mkdir()
    for name in ("LGPL-3.0.txt", "GPL-3.0.txt"):
        (folder / name).write_text("…", encoding="utf-8")
    (folder / "FFmpeg-BUILD.txt").write_text(BUILD + "\n", encoding="utf-8")
    return folder


@pytest.mark.req("F24")
def test_about_shows_the_versions_and_lists_the_licences(qtbot, licenses: Path) -> None:
    dialog = about.AboutDialog("1.1.0b2", readiness.Ready(TOOLS, (8, 1), "n8.1.3"), licenses)
    qtbot.addWidget(dialog)
    text = dialog.findChild(QLabel, "aboutSummary").text()
    assert "1.1.0b2" in text
    assert "n8.1.3" in text
    assert BUILD in text
    assert about.ISSUES_URL in text
    names = dialog.findChild(QListWidget, "licenseList")
    assert [names.item(i).text() for i in range(names.count())] == [
        "FFmpeg-BUILD.txt",
        "GPL-3.0.txt",
        "LGPL-3.0.txt",
    ]
    assert dialog.findChild(QPushButton, "openLicensesButton").isEnabled()
    assert "GPL version 3 or later" in dialog.findChild(QLabel, "aboutLicenceNotice").text()


@pytest.mark.req("F24")
def test_about_without_a_licences_folder_or_ffmpeg(qtbot, tmp_path: Path) -> None:
    dialog = about.AboutDialog("1.1.0b2", readiness.NotFound(()), tmp_path / "missing")
    qtbot.addWidget(dialog)
    assert dialog.findChild(QListWidget, "licenseList").count() == 0
    assert not dialog.findChild(QPushButton, "openLicensesButton").isEnabled()


@pytest.mark.req("F24")
def test_the_source_offer_points_at_the_issue_tracker() -> None:
    offer = Path(__file__).resolve().parents[2] / "packaging" / "licenses"
    text = (offer / "FFmpeg-source-offer.txt").read_text(encoding="utf-8")
    assert about.ISSUES_URL in text
    assert "@" not in text


@pytest.mark.req("F24")
def test_reported_versions_are_shown_as_text_not_markup(qtbot, tmp_path: Path) -> None:
    dialog = about.AboutDialog(
        "1.1.0b2", readiness.Ready(TOOLS, None, '<a href="https://evil.example">n8</a>'), tmp_path
    )
    qtbot.addWidget(dialog)
    text = dialog.findChild(QLabel, "aboutSummary").text()
    assert "evil.example" in text
    assert '<a href="https://evil.example">' not in text


@pytest.mark.req("F24", "F14")
def test_about_marks_an_ffmpeg_that_is_too_old(qtbot, tmp_path: Path) -> None:
    ffmpeg = readiness.Unsupported(Path("ffmpeg"), (5, 1), "5.1.2")
    dialog = about.AboutDialog("1.1.0b2", ffmpeg, tmp_path)
    qtbot.addWidget(dialog)
    assert "5.1.2 (unsupported)" in dialog.findChild(QLabel, "aboutSummary").text()
