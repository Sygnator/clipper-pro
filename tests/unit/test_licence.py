"""Clipper Pro's own code is GPL-3.0-or-later, and the built app says so in licenses/."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LICENSES = ROOT / "packaging" / "licenses"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


@pytest.mark.req("F24")
def test_the_root_licence_is_the_bundled_gpl_text() -> None:
    assert text(ROOT / "LICENSE") == text(LICENSES / "GPL-3.0.txt")


@pytest.mark.req("F24")
def test_the_package_declares_the_licence() -> None:
    with (ROOT / "pyproject.toml").open("rb") as f:
        project = tomllib.load(f)["project"]
    assert project["license"] == "GPL-3.0-or-later"
    assert project["license-files"] == ["LICENSE"]


@pytest.mark.req("F24")
def test_the_notice_names_the_licence_and_the_source() -> None:
    notice = text(LICENSES / "ClipperPro-NOTICE.txt")
    assert "either version 3" in notice
    assert "any later version" in notice
    assert "https://github.com/Sygnator/clipper-pro" in notice


@pytest.mark.req("F24")
def test_the_licence_overview_points_at_the_notice() -> None:
    assert "ClipperPro-NOTICE.txt" in text(LICENSES / "README.txt")
