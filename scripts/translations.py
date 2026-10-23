"""Maintain the UI translations in src/clipper/i18n.

    uv run python scripts/translations.py update   # rescan the UI code into the .ts files
    uv run python scripts/translations.py build    # compile .ts -> .qm (needed to run in Polish)

Edit the .ts files with Qt Linguist (``uv run pyside6-linguist``) or by hand.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCES = REPO_ROOT / "src" / "clipper"
I18N = SOURCES / "i18n"
LANGUAGES = ("pl", "en")


def tool(name: str) -> str:
    found = shutil.which(name) or shutil.which(name, path=str(Path(sys.executable).parent))
    if found is None:
        sys.exit(f"{name} not found; run this with `uv run` so PySide6's tools are on PATH")
    return found


def update() -> None:
    # main.py holds the Explorer menu label, which the installer writes via the app.
    files = [*sorted(str(p) for p in (SOURCES / "ui").rglob("*.py")), str(SOURCES / "main.py")]
    for language in LANGUAGES:
        ts = I18N / f"clipper_{language}.ts"
        subprocess.run(
            [tool("pyside6-lupdate"), *files, "-no-obsolete", "-target-language", language,
             "-ts", str(ts)],
            check=True,
        )  # fmt: skip


def build() -> None:
    for ts in sorted(I18N.glob("clipper_*.ts")):
        subprocess.run(
            [tool("pyside6-lrelease"), str(ts), "-qm", str(ts.with_suffix(".qm"))], check=True
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("update", "build"))
    args = parser.parse_args()
    I18N.mkdir(parents=True, exist_ok=True)
    update() if args.command == "update" else build()
    return 0


if __name__ == "__main__":
    sys.exit(main())
