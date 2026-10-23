from __future__ import annotations

import configparser
from pathlib import Path

import pytest

pytestmark = [pytest.mark.phase(6)]

DESKTOP = Path(__file__).resolve().parents[2] / "packaging" / "linux" / "clipper.desktop"


@pytest.mark.req("F25")
def test_desktop_entry_registers_open_with_for_video_types() -> None:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # pyright: ignore[reportAttributeAccessIssue]  # case-sensitive keys
    parser.read(DESKTOP, encoding="utf-8")
    entry = parser["Desktop Entry"]
    assert entry["Type"] == "Application"
    assert entry["Name"] == "Clipper Pro"
    assert "%f" in entry["Exec"] or "%F" in entry["Exec"]
    mime = set(filter(None, entry["MimeType"].split(";")))
    assert {
        "video/mp4",
        "video/x-matroska",
        "video/quicktime",
        "video/x-msvideo",
        "video/webm",
    } <= mime
