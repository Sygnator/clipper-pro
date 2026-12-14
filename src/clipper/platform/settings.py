"""User settings in an INI file (ADR 0008). Unknown or corrupt values read as defaults."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings

from clipper.core.session import CutMode

LANGUAGES = ("system", "pl", "en")
THEMES = ("system", "light", "dark")


class AppSettings:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._qs = QSettings(str(path), QSettings.Format.IniFormat)

    def _choice(self, key: str, allowed: tuple[str, ...]) -> str:
        value = self._qs.value(key)
        return value if isinstance(value, str) and value in allowed else allowed[0]

    def _set_choice(self, key: str, value: str, allowed: tuple[str, ...]) -> None:
        if value not in allowed:
            raise ValueError(f"{key} must be one of {', '.join(allowed)}, not {value!r}")
        self._qs.setValue(key, value)

    @property
    def language(self) -> str:
        """A language code from ``LANGUAGES``; "system" follows the system locale."""
        return self._choice("language", LANGUAGES)

    @language.setter
    def language(self, value: str) -> None:
        self._set_choice("language", value, LANGUAGES)

    @property
    def theme(self) -> str:
        """One of ``THEMES``, the values of ``clipper.ui.theme.ThemeMode``."""
        return self._choice("theme", THEMES)

    @theme.setter
    def theme(self, value: str) -> None:
        self._set_choice("theme", value, THEMES)

    @property
    def default_mode(self) -> CutMode:
        """The cut mode the app starts in."""
        try:
            return CutMode(self._qs.value("default_mode"))
        except ValueError:
            return CutMode.FAST_COPY

    @default_mode.setter
    def default_mode(self, value: CutMode) -> None:
        if not isinstance(value, CutMode):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise ValueError(f"default_mode must be a CutMode, not {value!r}")
        self._qs.setValue("default_mode", value.value)

    @property
    def thumbnails(self) -> bool:
        """Timeline thumbnails; off by default because they load slowly on 4K videos."""
        value = self._qs.value("thumbnails")
        if isinstance(value, bool):
            return value
        return isinstance(value, str) and value.lower() == "true"

    @thumbnails.setter
    def thumbnails(self, value: bool) -> None:
        self._qs.setValue("thumbnails", "true" if value else "false")

    @property
    def waveform(self) -> bool:
        """The audio waveform under the timeline; off by default, like thumbnails."""
        value = self._qs.value("waveform")
        if isinstance(value, bool):
            return value
        return isinstance(value, str) and value.lower() == "true"

    @waveform.setter
    def waveform(self, value: bool) -> None:
        self._qs.setValue("waveform", "true" if value else "false")

    @property
    def trash_source(self) -> bool:
        """Tick "Move the source to the Recycle Bin" when the app starts. Off by default."""
        value = self._qs.value("trash_source")
        if isinstance(value, bool):
            return value
        return isinstance(value, str) and value.lower() == "true"

    @trash_source.setter
    def trash_source(self, value: bool) -> None:
        self._qs.setValue("trash_source", "true" if value else "false")

    @property
    def queue_subfolder(self) -> bool:
        """Tick "Save in a new folder" under the clip queue. Off by default."""
        value = self._qs.value("queue_subfolder")
        if isinstance(value, bool):
            return value
        return isinstance(value, str) and value.lower() == "true"

    @queue_subfolder.setter
    def queue_subfolder(self, value: bool) -> None:
        self._qs.setValue("queue_subfolder", "true" if value else "false")

    @property
    def queue_on_timeline(self) -> bool:
        """Show the queued cuts as bands under the timeline. On by default."""
        value = self._qs.value("queue_on_timeline")
        if isinstance(value, bool):
            return value
        return not (isinstance(value, str) and value.lower() == "false")

    @queue_on_timeline.setter
    def queue_on_timeline(self, value: bool) -> None:
        self._qs.setValue("queue_on_timeline", "true" if value else "false")

    @property
    def update_check(self) -> bool:
        """Ask GitHub once a day whether a newer release exists (ADR 0010). On by default."""
        value = self._qs.value("update_check")
        if isinstance(value, bool):
            return value
        return not (isinstance(value, str) and value.lower() == "false")

    @update_check.setter
    def update_check(self, value: bool) -> None:
        self._qs.setValue("update_check", "true" if value else "false")

    @property
    def last_update_check(self) -> float | None:
        """When the last update check got an answer, in seconds since the epoch."""
        value = self._qs.value("last_update_check")
        if not isinstance(value, (str, int, float)):
            return None
        try:
            return float(value)
        except ValueError:
            return None

    @last_update_check.setter
    def last_update_check(self, value: float) -> None:
        self._qs.setValue("last_update_check", f"{value:.0f}")

    @property
    def skipped_version(self) -> str:
        """The release the user chose to skip, as the notice showed it ("1.3.0"); "" for none."""
        value = self._qs.value("skipped_version")
        return value if isinstance(value, str) else ""

    @skipped_version.setter
    def skipped_version(self, value: str) -> None:
        self._qs.setValue("skipped_version", value)

    def sync(self) -> None:
        """Write the file now. Raises OSError if it can't be written (a read-only folder)."""
        self._qs.sync()
        if self._qs.status() is not QSettings.Status.NoError:
            raise OSError(f"could not write {self.path} ({self._qs.status().name})")
