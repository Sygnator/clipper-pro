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


@pytest.mark.req("F23")
def test_thumbnails_are_off_by_default_and_persist(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    s = AppSettings(path)
    assert s.thumbnails is False
    s.thumbnails = True
    s.sync()
    assert AppSettings(path).thumbnails is True


@pytest.mark.req("F23")
def test_unreadable_thumbnails_value_means_off(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    path.write_text("[General]\nthumbnails=maybe\n", encoding="utf-8")
    assert AppSettings(path).thumbnails is False


@pytest.mark.req("F23")
def test_sync_creates_missing_folders(tmp_path: Path) -> None:
    path = tmp_path / "Roaming" / "ClipperPro" / "settings.ini"
    s = AppSettings(path)
    s.theme = "light"
    s.sync()
    assert path.is_file()
    assert AppSettings(path).theme == "light"


@pytest.mark.req("F23")
def test_sync_reports_a_file_it_cannot_write(tmp_path: Path) -> None:
    folder = tmp_path / "settings.ini"
    folder.mkdir()  # a folder where the file should be: the write must fail
    s = AppSettings(folder)
    s.theme = "dark"
    with pytest.raises(OSError):
        s.sync()


@pytest.mark.req("F23", "F29")
def test_update_check_defaults(tmp_path: Path) -> None:
    s = AppSettings(tmp_path / "settings.ini")
    assert s.update_check is True
    assert s.last_update_check is None
    assert s.skipped_version == ""


@pytest.mark.req("F23", "F29")
def test_update_check_values_survive_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    s = AppSettings(path)
    s.update_check = False
    s.last_update_check = 1765600000.0
    s.skipped_version = "1.3.0"
    s.sync()
    again = AppSettings(path)
    assert again.update_check is False
    assert again.last_update_check == 1765600000.0
    assert again.skipped_version == "1.3.0"


@pytest.mark.req("F23", "F29")
def test_corrupt_update_check_values_fall_back(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    path.write_text(
        "[General]\nupdate_check=maybe\nlast_update_check=yesterday\n", encoding="utf-8"
    )
    s = AppSettings(path)
    assert s.update_check is True
    assert s.last_update_check is None


@pytest.mark.req("F23", "F29")
def test_update_check_false_written_by_hand(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    path.write_text("[General]\nupdate_check=false\n", encoding="utf-8")
    assert AppSettings(path).update_check is False


@pytest.mark.req("F31")
def test_trash_source_is_off_by_default_and_persists(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    s = AppSettings(path)
    assert s.trash_source is False
    s.trash_source = True
    s.sync()
    assert AppSettings(path).trash_source is True


@pytest.mark.req("F31")
def test_unreadable_trash_source_value_means_off(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    path.write_text("[General]\ntrash_source=maybe\n", encoding="utf-8")
    assert AppSettings(path).trash_source is False


@pytest.mark.req("F23", "F32")
def test_waveform_is_off_by_default_and_persists(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    s = AppSettings(path)
    assert s.waveform is False
    s.waveform = True
    s.sync()
    assert AppSettings(path).waveform is True


@pytest.mark.req("F23", "F32")
def test_unreadable_waveform_value_means_off(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    path.write_text("[General]\nwaveform=maybe\n", encoding="utf-8")
    assert AppSettings(path).waveform is False


@pytest.mark.req("F23", "F33")
@pytest.mark.phase(6)
def test_queue_subfolder_is_off_by_default_and_persists(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    s = AppSettings(path)
    assert s.queue_subfolder is False
    s.queue_subfolder = True
    s.sync()
    assert AppSettings(path).queue_subfolder is True


@pytest.mark.req("F23", "F33")
@pytest.mark.phase(6)
def test_queue_on_timeline_is_on_by_default_and_persists(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    s = AppSettings(path)
    assert s.queue_on_timeline is True
    s.queue_on_timeline = False
    s.sync()
    assert AppSettings(path).queue_on_timeline is False


@pytest.mark.req("F23", "F33")
@pytest.mark.phase(6)
def test_queue_on_timeline_false_written_by_hand(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    path.write_text("[General]\nqueue_on_timeline=false\n", encoding="utf-8")
    assert AppSettings(path).queue_on_timeline is False
