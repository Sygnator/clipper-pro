"""Helpers shared by build_windows.py and build_linux.py (ADR 0007, ADR 0009)."""

from __future__ import annotations

import os
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD = REPO_ROOT / "build"
DIST = REPO_ROOT / "dist"
FFMPEG = REPO_ROOT / "vendor" / "ffmpeg"
LICENSES = REPO_ROOT / "packaging" / "licenses"
I18N = REPO_ROOT / "src" / "clipper" / "i18n"


def step(message: str) -> None:
    print(f"\n==> {message}", flush=True)


def project_version() -> str:
    with (REPO_ROOT / "pyproject.toml").open("rb") as f:
        return tomllib.load(f)["project"]["version"]


def run(argv: list[str | Path], **kwargs: object) -> None:
    print("   " + " ".join(f'"{a}"' if " " in str(a) else str(a) for a in argv), flush=True)
    subprocess.run([str(a) for a in argv], check=True, **kwargs)  # type: ignore[arg-type]


# ---------------------------------------------------------------------- inputs
def compile_translations() -> None:
    step("Compiling translations")
    run([sys.executable, REPO_ROOT / "scripts" / "translations.py", "build"])


def render_icon(sizes: Sequence[int]) -> list[tuple[int, bytes]]:
    """The app icon: a play button above a timeline with in/out handles, in the accent blue.

    Returns (size, PNG bytes) pairs.
    """
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
    from PySide6.QtGui import (
        QColor,
        QGuiApplication,
        QImage,
        QLinearGradient,
        QPainter,
        QPolygonF,
    )

    _app = QGuiApplication.instance() or QGuiApplication([])
    images: list[tuple[int, bytes]] = []
    for size in sizes:
        image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = float(size)
        gradient = QLinearGradient(0, 0, 0, s)
        gradient.setColorAt(0, QColor("#4f97ff"))
        gradient.setColorAt(1, QColor("#1f5fd6"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        p.drawRoundedRect(QRectF(s * 0.04, s * 0.04, s * 0.92, s * 0.92), s * 0.2, s * 0.2)
        p.setBrush(QColor("white"))
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(s * 0.38, s * 0.18),
                    QPointF(s * 0.38, s * 0.54),
                    QPointF(s * 0.68, s * 0.36),
                ]
            )
        )
        p.setBrush(QColor(255, 255, 255, 110))
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.68, s * 0.72, s * 0.12), s * 0.04, s * 0.04)
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(s * 0.30, s * 0.68, s * 0.40, s * 0.12))
        for x in (0.27, 0.67):
            p.drawRoundedRect(QRectF(s * x, s * 0.62, s * 0.06, s * 0.24), s * 0.02, s * 0.02)
        p.end()
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        images.append((size, bytes(data.data())))
    return images


# ---------------------------------------------------------------------- compile
def nuitka_data_files(version: str) -> list[str]:
    """The --include-data-files options: translations, VERSION and Qt's own catalogues."""
    data_files = [f"--include-data-files={qm}=clipper/i18n/{qm.name}" for qm in I18N.glob("*.qm")]
    version_file = BUILD / "VERSION"  # read by clipper/__init__.py; Nuitka can't map
    version_file.write_text(version, encoding="utf-8")  # an editable install's metadata
    data_files.append(f"--include-data-files={version_file}=clipper/VERSION")
    # Nuitka leaves Qt's translations out; the standard dialogs need these two.
    import PySide6

    # The Windows wheel keeps them in PySide6/translations, the Linux one in Qt/translations.
    pyside_dir = Path(PySide6.__file__).parent
    candidates = [pyside_dir / "translations", pyside_dir / "Qt" / "translations"]
    qt_translations = next((d for d in candidates if (d / "qtbase_pl.qm").is_file()), None)
    if qt_translations is None:
        sys.exit(f"Qt's qtbase_pl.qm is in neither {candidates[0]} nor {candidates[1]}")
    for language in ("pl", "en"):
        qm = qt_translations / f"qtbase_{language}.qm"
        data_files.append(f"--include-data-files={qm}=PySide6/translations/{qm.name}")
    return data_files
