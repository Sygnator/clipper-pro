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
    assert dialog.changes.restart_required is True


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


@pytest.mark.req("F18", "F23")
def test_thumbnails_choice_is_saved_and_needs_a_restart(make) -> None:
    dialog, settings = make()
    child(dialog, "thumbnailsCheck").setChecked(True)
    dialog.accept()
    assert settings.thumbnails is True
    assert dialog.changes.restart_required is True


@pytest.mark.req("F22")
def test_theme_change_applies_live_without_a_restart(make) -> None:
    dialog, _ = make()
    choose(child(dialog, "themeCombo"), "dark")
    choose(child(dialog, "modeCombo"), session_mod.CutMode.ACCURATE)
    dialog.accept()
    assert dialog.changes == dialog_mod.SettingsChanges(
        theme_changed=True, mode_changed=True, restart_required=False
    )


@pytest.mark.req("F20")
def test_unticking_the_explorer_toggle_unregisters(make) -> None:
    shell = require("clipper.platform.shell_integration_win", phase=5)
    registry = MemoryRegistry()
    exe = Path(r"C:\Apps\Clipper Pro\ClipperPro.exe")
    shell.register(registry, exe, "Open in Clipper Pro")
    dialog, _ = make(registry)
    toggle = child(dialog, "explorerIntegrationCheck")
    assert toggle.isChecked()
    toggle.setChecked(False)
    dialog.accept()
    assert shell.status(registry, exe) is shell.IntegrationStatus.NOT_REGISTERED


@pytest.mark.req("F20")
def test_another_installs_entries_are_left_alone(make) -> None:
    shell = require("clipper.platform.shell_integration_win", phase=5)
    registry = MemoryRegistry()
    other = Path(r"C:\Users\me\AppData\Local\Programs\Clipper Pro\ClipperPro.exe")
    shell.register(registry, other, "Open in Clipper Pro")
    dialog, _ = make(registry)  # this copy is at C:\Apps\...
    assert not child(dialog, "explorerIntegrationCheck").isChecked()
    dialog.accept()
    assert shell.status(registry, other) is shell.IntegrationStatus.REGISTERED


@pytest.mark.req("F20")
def test_a_stale_registration_is_explained(make) -> None:
    shell = require("clipper.platform.shell_integration_win", phase=5)
    registry = MemoryRegistry()
    shell.register(registry, Path(r"D:\old place\ClipperPro.exe"), "Open in Clipper Pro")
    dialog, _ = make(registry)
    assert child(dialog, "explorerStaleNote").isVisibleTo(dialog)


@pytest.mark.req("F23")
def test_a_failed_save_is_reported_and_no_restart_is_offered(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    warnings: list[str] = []
    monkeypatch.setattr(
        dialog_mod.QMessageBox, "warning", lambda _parent, _title, text: warnings.append(text)
    )
    unwritable = tmp_path / "settings.ini"
    unwritable.mkdir()
    settings = settings_mod.AppSettings(unwritable)
    dialog = dialog_mod.SettingsDialog(settings, registry=None, exe=tmp_path / "ClipperPro.exe")
    qtbot.addWidget(dialog)
    choose(child(dialog, "languageCombo"), "pl")
    dialog.accept()
    assert len(warnings) == 1
    assert dialog.changes.restart_required is False
