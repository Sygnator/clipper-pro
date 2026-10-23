from __future__ import annotations

import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from tests.support.phase import require

pytestmark = [pytest.mark.phase(2)]

I18N = Path(__file__).resolve().parents[2] / "src" / "clipper" / "i18n"


def lrelease() -> str:
    exe = shutil.which("pyside6-lrelease") or shutil.which(
        "pyside6-lrelease", path=str(Path(sys.executable).parent)
    )
    if exe is None:
        pytest.fail("pyside6-lrelease not found (it ships with PySide6)")
    return exe


def unfinished(ts: Path) -> list[str]:
    root = ET.parse(ts).getroot()
    bad = []
    for message in root.iter("message"):
        translation = message.find("translation")
        source = message.findtext("source", "")
        if translation is None or translation.get("type") == "unfinished":
            bad.append(source)
        elif translation.get("type") in ("obsolete", "vanished"):
            continue
        elif not (translation.text or "").strip() and translation.find("numerusform") is None:
            bad.append(source)
    return bad


@pytest.fixture
def compiled(tmp_path: Path) -> Path:
    for ts in I18N.glob("clipper_*.ts"):
        qm = tmp_path / ts.with_suffix(".qm").name
        subprocess.run([lrelease(), str(ts), "-qm", str(qm)], check=True,
                       capture_output=True)  # fmt: skip
    return tmp_path


@pytest.mark.req("F21")
def test_polish_catalogue_is_complete() -> None:
    ts = I18N / "clipper_pl.ts"
    assert ts.is_file()
    assert unfinished(ts) == []


@pytest.mark.phase(5)
@pytest.mark.req("F21")
def test_english_catalogue_is_complete() -> None:
    ts = I18N / "clipper_en.ts"
    assert ts.is_file()
    assert unfinished(ts) == []


@pytest.mark.req("F21", "A13")
def test_legacy_label_typo_is_gone() -> None:
    assert "Nazwa/pliki" not in (I18N / "clipper_pl.ts").read_text(encoding="utf-8")


@pytest.mark.req("F21")
@pytest.mark.parametrize(
    ("language", "cut", "cancel"), [("pl", "Przytnij", "Anuluj"), ("en", "Cut", "Cancel")]
)
def test_window_is_translated(
    qapp: QApplication, harness, compiled: Path, language: str, cut: str, cancel: str
) -> None:
    i18n = require("clipper.ui.i18n", phase=2)
    translator = i18n.load_translator(language, compiled)
    if language == "pl":
        assert translator is not None
    app = qapp
    if translator is not None:
        app.installTranslator(translator)
    try:
        h = harness()
        assert h.child("cutButton").text().replace("&", "") == cut
        assert h.child("cancelButton").text().replace("&", "") == cancel
    finally:
        if translator is not None:
            app.removeTranslator(translator)


@pytest.mark.req("F21")
def test_unknown_language_has_no_translator(compiled: Path) -> None:
    i18n = require("clipper.ui.i18n", phase=2)
    assert i18n.load_translator("xx", compiled) is None


@pytest.mark.req("F21")
@pytest.mark.parametrize(
    ("locale_name", "expected"), [("pl_PL", "pl"), ("pl", "pl"), ("en_US", "en"), ("de_DE", "en")]
)
def test_system_language_choice(locale_name: str, expected: str) -> None:
    i18n = require("clipper.ui.i18n", phase=2)
    assert i18n.language_for_locale(locale_name) == expected
