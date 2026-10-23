"""Loading translations: Clipper Pro's own catalogues plus Qt's for standard dialogs."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

I18N_DIR = Path(__file__).resolve().parents[1] / "i18n"
LANGUAGES = ("pl", "en")


def language_for_locale(name: str) -> str:
    """Polish locales get Polish; everything else gets English."""
    return "pl" if name.lower().startswith("pl") else "en"


def system_language() -> str:
    return language_for_locale(QLocale.system().name())


def load_translator(language: str, directory: Path | None = None) -> QTranslator | None:
    """The compiled ``clipper_<language>.qm``, or None if there isn't one."""
    translator = QTranslator()
    if translator.load(f"clipper_{language}", str(directory or I18N_DIR)):
        return translator
    return None


def load_qt_translator(language: str) -> QTranslator | None:
    """Qt's own strings (Yes/No, file dialog labels) in ``language``.

    Looks where Qt says its translations are, then in PySide6's package folder, which is
    where the built app keeps the few catalogues it ships.
    """
    import PySide6

    translator = QTranslator()
    for directory in (
        QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath),
        str(Path(PySide6.__file__).parent / "translations"),
    ):
        if translator.load(f"qtbase_{language}", directory):
            return translator
    return None
