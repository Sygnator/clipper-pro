from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QComboBox, QWidget

from tests.support.fakes import MemoryRegistry
from tests.support.phase import require

dialog_mod = require("clipper.ui.settings_dialog", phase=5)
settings_mod = require("clipper.platform.settings", phase=5)
session_mod = require("clipper.core.session", phase=5)
explorer_menu = require("clipper.ui.explorer_menu", phase=5)

pytestmark = [pytest.mark.phase(5)]

EXE = Path(r"C:\Apps\Clipper Pro\ClipperPro.exe")


def child(widget: QWidget, name: str):
    found = widget.findChild(QWidget, name)
    assert found is not None, name
    return found


@pytest.fixture
def make(qtbot, tmp_path: Path):
    def build(menu=None):
        settings = settings_mod.AppSettings(tmp_path / "settings.ini")
        dialog = dialog_mod.SettingsDialog(settings, menu=menu)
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
    dialog, _ = make(explorer_menu.ExplorerMenu(registry, EXE))
    toggle = child(dialog, "menuIntegrationCheck")
    assert not toggle.isChecked()
    toggle.setChecked(True)
    dialog.accept()
    assert shell.status(registry, EXE) is shell.IntegrationStatus.REGISTERED


@pytest.mark.req("F20", "F25")
def test_menu_check_hidden_without_a_menu(make) -> None:
    dialog, _ = make(menu=None)  # Linux, or a sandboxed build
    toggle = dialog.findChild(QWidget, "menuIntegrationCheck")
    assert toggle is None or not toggle.isVisibleTo(dialog)


@pytest.mark.req("F18", "F23")
def test_thumbnails_choice_is_saved_and_needs_a_restart(make) -> None:
    dialog, settings = make()
    child(dialog, "thumbnailsCheck").setChecked(True)
    dialog.accept()
    assert settings.thumbnails is True
    assert dialog.changes.restart_required is True


@pytest.mark.phase(6)
@pytest.mark.req("F23", "F32")
def test_waveform_choice_is_saved_and_needs_a_restart(make) -> None:
    dialog, settings = make()
    assert child(dialog, "waveformCheck").isChecked() is False
    child(dialog, "waveformCheck").setChecked(True)
    dialog.accept()
    assert settings.waveform is True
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
    shell.register(registry, EXE, "Open in Clipper Pro")
    dialog, _ = make(explorer_menu.ExplorerMenu(registry, EXE))
    toggle = child(dialog, "menuIntegrationCheck")
    assert toggle.isChecked()
    toggle.setChecked(False)
    dialog.accept()
    assert shell.status(registry, EXE) is shell.IntegrationStatus.NOT_REGISTERED


@pytest.mark.req("F20")
def test_another_installs_entries_are_left_alone(make) -> None:
    shell = require("clipper.platform.shell_integration_win", phase=5)
    registry = MemoryRegistry()
    other = Path(r"C:\Users\me\AppData\Local\Programs\Clipper Pro\ClipperPro.exe")
    shell.register(registry, other, "Open in Clipper Pro")
    dialog, _ = make(explorer_menu.ExplorerMenu(registry, EXE))  # this copy is at C:\Apps\...
    assert not child(dialog, "menuIntegrationCheck").isChecked()
    dialog.accept()
    assert shell.status(registry, other) is shell.IntegrationStatus.REGISTERED


@pytest.mark.req("F20")
def test_a_stale_registration_is_explained(make) -> None:
    shell = require("clipper.platform.shell_integration_win", phase=5)
    registry = MemoryRegistry()
    shell.register(registry, Path(r"D:\old place\ClipperPro.exe"), "Open in Clipper Pro")
    dialog, _ = make(explorer_menu.ExplorerMenu(registry, EXE))
    assert child(dialog, "menuStaleNote").isVisibleTo(dialog)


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
    dialog = dialog_mod.SettingsDialog(settings, menu=None)
    qtbot.addWidget(dialog)
    choose(child(dialog, "languageCombo"), "pl")
    dialog.accept()
    assert len(warnings) == 1
    assert dialog.changes.restart_required is False


@pytest.fixture
def linux_menu(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    applications_menu = require("clipper.ui.applications_menu", phase=6)
    desktop = require("clipper.platform.desktop_entry_linux", phase=6)
    monkeypatch.setattr(desktop, "refresh_menus", lambda _home: None)
    home = tmp_path / "data"

    def build(program: str):
        return home, applications_menu.ApplicationsMenu(home, Path(program), None), desktop

    return build


@pytest.mark.phase(6)
@pytest.mark.req("F27")
def test_the_applications_menu_check_writes_the_entry(make, linux_menu) -> None:
    home, menu, desktop = linux_menu("/opt/Clipper.AppImage")
    dialog, _ = make(menu)
    toggle = child(dialog, "menuIntegrationCheck")
    assert not toggle.isChecked()
    toggle.setChecked(True)
    dialog.accept()
    status = desktop.status(home, Path("/opt/Clipper.AppImage"))
    assert status is desktop.IntegrationStatus.REGISTERED


@pytest.mark.phase(6)
@pytest.mark.req("F27")
def test_a_moved_appimage_is_explained(make, linux_menu) -> None:
    home, _, desktop = linux_menu("/old/Clipper.AppImage")
    desktop.install(home, Path("/old/Clipper.AppImage"), None)
    _, menu, _ = linux_menu("/new/Clipper.AppImage")
    dialog, _ = make(menu)
    assert child(dialog, "menuStaleNote").isVisibleTo(dialog)
    assert not child(dialog, "menuIntegrationCheck").isChecked()


@pytest.mark.phase(6)
@pytest.mark.req("F23", "F29")
def test_update_check_is_on_by_default_and_needs_no_restart(make) -> None:
    dialog, settings = make()
    box = child(dialog, "updateCheck")
    assert box.isChecked()
    box.setChecked(False)
    dialog.accept()
    assert settings.update_check is False
    assert dialog.changes.restart_required is False


@pytest.mark.phase(6)
@pytest.mark.req("F23", "F29")
def test_update_check_starts_unchecked_when_off(make, tmp_path: Path) -> None:
    (tmp_path / "settings.ini").write_text("[General]\nupdate_check=false\n", encoding="utf-8")
    dialog, _ = make()
    assert not child(dialog, "updateCheck").isChecked()


@pytest.mark.req("F31")
def test_trash_source_box_reflects_the_setting(make) -> None:
    dialog, settings = make()
    assert child(dialog, "trashSourceCheck").isChecked() is False
    settings.trash_source = True
    settings.sync()
    dialog2, _ = make()
    assert child(dialog2, "trashSourceCheck").isChecked() is True


@pytest.mark.req("F31")
def test_trash_source_choice_is_saved(make) -> None:
    dialog, settings = make()
    child(dialog, "trashSourceCheck").setChecked(True)
    dialog.accept()
    assert settings.trash_source is True
    assert dialog.changes.trash_source_changed is True


@pytest.mark.req("F31")
def test_accepting_unchanged_leaves_trash_source_off(make) -> None:
    dialog, settings = make()
    dialog.accept()
    assert settings.trash_source is False
    assert dialog.changes.trash_source_changed is False
