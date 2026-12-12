"""The release files keep fixed names, because the website links to
https://github.com/Sygnator/clipper-pro/releases/latest/download/<name>. The names live in
scripts/build_common.py; the workflow and the Inno Setup script must use the same ones."""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME_CONSTANTS = ("WINDOWS_PORTABLE_ZIP", "WINDOWS_SETUP_EXE", "LINUX_APPIMAGE")


def asset_names() -> dict[str, str]:
    tree = ast.parse((ROOT / "scripts" / "build_common.py").read_text(encoding="utf-8"))
    names = {
        node.targets[0].id: str(node.value.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in NAME_CONSTANTS
        and isinstance(node.value, ast.Constant)
    }
    assert sorted(names) == sorted(NAME_CONSTANTS)
    return names


def publish_step() -> str:
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    return workflow.split("  publish:", 1)[1]


def test_asset_names_carry_no_version() -> None:
    for name in asset_names().values():
        assert not re.search(r"\d+\.\d+", name), name


def test_release_publishes_every_asset_and_its_checksum() -> None:
    publish = publish_step()
    for name in asset_names().values():
        assert f"dist/{name}" in publish, name
        assert re.search(rf"sha256sum [^\n]*{re.escape(name)}", publish), name
    assert "dist/SHA256SUMS" in publish


def test_installer_default_name_matches() -> None:
    iss = (ROOT / "packaging" / "windows" / "clipper.iss").read_text(encoding="utf-8-sig")
    setup = Path(asset_names()["WINDOWS_SETUP_EXE"]).stem
    assert re.search(rf"^OutputBaseFilename={re.escape(setup)}$", iss, re.MULTILINE)
