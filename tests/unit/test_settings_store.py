from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

settings_mod = require("clipper.platform.settings", phase=5)
session_mod = require("clipper.core.session", phase=5)
AppSettings = settings_mod.AppSettings


@pytest.mark.req("F21", "F22", "F23")
def test_defaults(tmp_path: Path) -> None:
    s = AppSettings(tmp_path / "settings.ini")
    assert s.language == "system"
    assert s.theme == "system"
    assert s.default_mode is session_mod.CutMode.FAST_COPY


@pytest.mark.req("F21", "F22", "F23")
def test_values_survive_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    s = AppSettings(path)
    s.language = "pl"
    s.theme = "dark"
    s.default_mode = session_mod.CutMode.ACCURATE
    s.sync()
    assert path.is_file()
    again = AppSettings(path)
    assert (again.language, again.theme, again.default_mode) == (
        "pl",
        "dark",
        session_mod.CutMode.ACCURATE,
    )


@pytest.mark.req("F23")
def test_corrupt_or_unknown_values_fall_back_to_defaults(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    path.write_text("[General]\nlanguage=klingon\ntheme=neon\ndefault_mode=42\n", encoding="utf-8")
    s = AppSettings(path)
    assert (s.language, s.theme, s.default_mode) == (
        "system",
        "system",
        session_mod.CutMode.FAST_COPY,
    )


@pytest.mark.req("F21", "F22")
def test_invalid_assignment_is_rejected(tmp_path: Path) -> None:
    s = AppSettings(tmp_path / "settings.ini")
    with pytest.raises(ValueError):
        s.language = "de"
    with pytest.raises(ValueError):
        s.theme = "blue"
