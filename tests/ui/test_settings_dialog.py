from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QWidget

from tests.support.fakes import MemoryRegistry
from tests.support.phase import require

dialog_mod = require("clipper.ui.settings_dialog", phase=5)
settings_mod = require("clipper.platform.settings", phase=5)
session_mod = require("clipper.core.session", phase=5)

pytestmark = [pytest.mark.phase(5)]


def child(widget: QWidget, name: str):
    found = widget.findChild(QWidget, name)
    assert found is not None, name
    return found


@pytest.fixture
def make(qtbot, tmp_path: Path):
    def build(registry=None):
        settings = settings_mod.AppSettings(tmp_path / "settings.ini")
        dialog = dialog_mod.SettingsDialog(
            settings, registry=registry, exe=Path(r"C:\Apps\Clipper Pro\ClipperPro.exe")
        )
        qtbot.addWidget(dialog)
        return dialog, settings

    return build


def choose(combo: QComboBox, data) -> None:
    index = combo.findData(data)
    assert index >= 0, data
    combo.setCurrentIndex(index)


@pytest.mark.req("F21", "F22", "F23")
def test_accepting_the_dialog_saves_choices(make) -> None:
    dialog, settings = make()
    choose(child(dialog, "languageCombo"), "pl")
    choose(child(dialog, "themeCombo"), "dark")
    choose(child(dialog, "modeCombo"), session_mod.CutMode.ACCURATE)
    dialog.accept()
    assert (settings.language, settings.theme, settings.default_mode) == (
        "pl",
        "dark",
        session_mod.CutMode.ACCURATE,
    )


@pytest.mark.req("F23")
def test_rejecting_the_dialog_saves_nothing(make) -> None:
    dialog, settings = make()
    choose(child(dialog, "languageCombo"), "en")
    dialog.reject()
    assert settings.language == "system"


@pytest.mark.req("F21")
def test_language_change_requires_restart(make) -> None:
    dialog, _ = make()
    choose(child(dialog, "languageCombo"), "pl")
    dialog.accept()
    assert dialog.restart_required is True


@pytest.mark.req("F20")
def test_explorer_integration_toggle(make) -> None:
    shell = require("clipper.platform.shell_integration_win", phase=5)
    registry = MemoryRegistry()
    dialog, _ = make(registry)
    toggle = child(dialog, "explorerIntegrationCheck")
    assert not toggle.isChecked()
    toggle.setChecked(True)
    dialog.accept()
    exe = Path(r"C:\Apps\Clipper Pro\ClipperPro.exe")
    assert shell.status(registry, exe) is shell.IntegrationStatus.REGISTERED


@pytest.mark.req("F20", "F25")
def test_explorer_toggle_hidden_without_registry(make) -> None:
    dialog, _ = make(registry=None)  # Linux, or a sandboxed build
    toggle = dialog.findChild(QWidget, "explorerIntegrationCheck")
    assert toggle is None or not toggle.isVisibleTo(dialog)
