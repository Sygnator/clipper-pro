"""Build the Windows release (REBUILD_PLAN §6 Phase 4, ADR 0007).

    uv run python scripts/build_windows.py [--skip-compile] [--sign-pfx FILE]

1. Compile the translations and draw the icon.
2. Compile packaging/ClipperPro.py with Nuitka into a standalone folder.
3. Assemble dist/ClipperPro/: the app, FFmpeg from vendor/ffmpeg in ffmpeg/, the licences.
4. Run the built ClipperPro.exe --self-test against the bundled FFmpeg.
5. Optionally sign the exe (--sign-pfx, password in CLIPPER_SIGN_PASSWORD).
6. Zip the portable build with an empty settings.ini (ADR 0008).
7. Build the installer with Inno Setup's ISCC, if it is installed.

--skip-compile reuses the last Nuitka output, for iterating on steps 3-7.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD = REPO_ROOT / "build"
DIST = REPO_ROOT / "dist"
APP = DIST / "ClipperPro"
EXE_NAME = "ClipperPro.exe"
NUITKA_OUT = BUILD / "nuitka"
NUITKA_DIST = NUITKA_OUT / "ClipperPro.dist"
ICON = BUILD / "icon" / "clipper.ico"
FFMPEG = REPO_ROOT / "vendor" / "ffmpeg"
LICENSES = REPO_ROOT / "packaging" / "licenses"
ISS = REPO_ROOT / "packaging" / "windows" / "clipper.iss"
I18N = REPO_ROOT / "src" / "clipper" / "i18n"
TIMESTAMP_URL = "http://timestamp.digicert.com"


def step(message: str) -> None:
    print(f"\n==> {message}", flush=True)


def project_version() -> str:
    with (REPO_ROOT / "pyproject.toml").open("rb") as f:
        return tomllib.load(f)["project"]["version"]


def windows_version(version: str) -> str:
    """Windows wants four numbers: 0.1.0.dev0 -> 0.1.0.0."""
    numbers = [int(n) for n in re.findall(r"\d+", version.split("dev")[0])][:3]
    return ".".join(str(n) for n in [*numbers, 0, 0, 0][:4])


def run(argv: list[str | Path], **kwargs: object) -> None:
    print("   " + " ".join(f'"{a}"' if " " in str(a) else str(a) for a in argv), flush=True)
    subprocess.run([str(a) for a in argv], check=True, **kwargs)  # type: ignore[arg-type]


# ---------------------------------------------------------------------- 1. inputs
def compile_translations() -> None:
    step("Compiling translations")
    run([sys.executable, REPO_ROOT / "scripts" / "translations.py", "build"])


def draw_icon(target: Path) -> None:
    """The app icon: a play button above a timeline with in/out handles, in the accent blue."""
    step(f"Drawing the icon into {target.relative_to(REPO_ROOT)}")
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
    for size in (16, 24, 32, 48, 64, 128, 256):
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

    # An ICO file is a directory of PNG images (Vista and later read them).
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, blobs = b"", b""
    for size, png in images:
        edge = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", edge, edge, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
        blobs += png
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(header + entries + blobs)


# ---------------------------------------------------------------------- 2. compile
def compile_app(version: str) -> None:
    step("Compiling with Nuitka (this takes a while)")
    numeric = windows_version(version)
    data_files = [f"--include-data-files={qm}=clipper/i18n/{qm.name}" for qm in I18N.glob("*.qm")]
    version_file = BUILD / "VERSION"  # read by clipper/__init__.py; Nuitka can't map
    version_file.write_text(version, encoding="utf-8")  # an editable install's metadata
    data_files.append(f"--include-data-files={version_file}=clipper/VERSION")
    # Nuitka leaves Qt's translations out; the standard dialogs need these two.
    import PySide6

    qt_translations = Path(PySide6.__file__).parent / "translations"
    for language in ("pl", "en"):
        qm = qt_translations / f"qtbase_{language}.qm"
        data_files.append(f"--include-data-files={qm}=PySide6/translations/{qm.name}")
    run([
        sys.executable, "-m", "nuitka",
        "--mode=standalone",
        "--enable-plugin=pyside6",
        "--include-qt-plugins=multimedia",
        "--windows-console-mode=disable",
        f"--windows-icon-from-ico={ICON}",
        *data_files,
        "--company-name=Clipper Pro",
        "--product-name=Clipper Pro",
        "--file-description=Clipper Pro video trimmer",
        f"--file-version={numeric}",
        f"--product-version={numeric}",
        "--assume-yes-for-downloads",
        f"--output-dir={NUITKA_OUT}",
        "--output-folder-name=ClipperPro.dist",
        f"--output-filename={EXE_NAME}",
        f"--report={NUITKA_OUT / 'report.xml'}",
        REPO_ROOT / "packaging" / "ClipperPro.py",
    ])  # fmt: skip


# ---------------------------------------------------------------------- 3. assemble
def assemble() -> None:
    step(f"Assembling {APP.relative_to(REPO_ROOT)}")
    if not (NUITKA_DIST / EXE_NAME).is_file():
        sys.exit(f"{NUITKA_DIST / EXE_NAME} is missing; run without --skip-compile")
    if not (FFMPEG / "bin" / "ffmpeg.exe").is_file():
        sys.exit("vendor/ffmpeg is missing; run: uv run python scripts/fetch_ffmpeg.py")
    if APP.exists():
        shutil.rmtree(APP)
    shutil.copytree(NUITKA_DIST, APP)
    shutil.copytree(FFMPEG / "bin", APP / "ffmpeg")
    shutil.copytree(LICENSES, APP / "licenses")
    shutil.copy2(FFMPEG / "LICENSE.txt", APP / "licenses" / "FFmpeg-LICENSE.txt")
    shutil.copy2(FFMPEG / "BUILD.txt", APP / "licenses" / "FFmpeg-BUILD.txt")
    if (APP / "settings.ini").exists():  # only the portable ZIP may carry the marker
        sys.exit("settings.ini must not be in the folder build")


# ---------------------------------------------------------------------- 4. verify
def self_test() -> None:
    step("Running the built app's --self-test")
    env = {k: v for k, v in os.environ.items() if k != "CLIPPER_FFMPEG_DIR"}
    with tempfile.TemporaryDirectory() as cwd:
        proc = subprocess.run(
            [str(APP / EXE_NAME), "--self-test"],
            capture_output=True, env=env, cwd=cwd, timeout=300, stdin=subprocess.DEVNULL,
        )  # fmt: skip
    output = (proc.stdout + proc.stderr).decode("utf-8", "replace").strip()
    print("\n".join("   " + line for line in output.splitlines()))
    if proc.returncode != 0:
        sys.exit(f"self-test failed with exit code {proc.returncode}")
    if str(APP / "ffmpeg") not in output:
        sys.exit("self-test did not use the bundled FFmpeg")


# ---------------------------------------------------------------------- 5. sign
def find_signtool() -> Path | None:
    if found := shutil.which("signtool"):
        return Path(found)
    kits = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Windows Kits"
    candidates = sorted(kits.glob("10/bin/*/x64/signtool.exe"))
    return candidates[-1] if candidates else None


def sign(files: list[Path], pfx: Path) -> None:
    step("Signing " + ", ".join(f.name for f in files))
    signtool = find_signtool()
    if signtool is None:
        sys.exit("signtool.exe not found (install the Windows SDK)")
    password = os.environ.get("CLIPPER_SIGN_PASSWORD", "")
    run([
        signtool, "sign", "/f", pfx, "/p", password, "/fd", "SHA256",
        "/tr", TIMESTAMP_URL, "/td", "SHA256", *files,
    ])  # fmt: skip


# ---------------------------------------------------------------------- 6. zip
def make_zip(version: str) -> Path:
    target = DIST / f"ClipperPro-{version}-win64-portable.zip"
    step(f"Zipping {target.relative_to(REPO_ROOT)}")
    target.unlink(missing_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(APP.rglob("*")):
            if path.is_file():
                archive.write(path, Path("ClipperPro") / path.relative_to(APP))
        archive.writestr("ClipperPro/settings.ini", "")  # portable mode marker
    return target


# ---------------------------------------------------------------------- 7. installer
def find_iscc() -> Path | None:
    if found := shutil.which("iscc"):
        return Path(found)
    for base in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        root = os.environ.get(base)
        for sub in (r"Inno Setup 6\ISCC.exe", r"Programs\Inno Setup 6\ISCC.exe"):
            if root and (candidate := Path(root) / sub).is_file():
                return candidate
    return None


def make_installer(version: str) -> Path | None:
    iscc = find_iscc()
    if iscc is None:
        step("Skipping the installer: Inno Setup 6 is not installed")
        print("   Install it with: winget install JRSoftware.InnoSetup")
        return None
    step("Building the installer")
    run([
        iscc, "/Qp", f"/DAppVersion={version}", f"/DNumericVersion={windows_version(version)}",
        f"/DSourceDir={APP}", f"/DIconFile={ICON}", f"/O{DIST}", ISS,
    ])  # fmt: skip
    return DIST / f"ClipperPro-{version}-win64-setup.exe"


def main() -> int:
    if sys.platform != "win32":
        sys.exit("This script builds the Windows release; run it on Windows.")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-compile", action="store_true", help="reuse the last Nuitka output")
    parser.add_argument("--sign-pfx", type=Path, help="code-signing certificate (.pfx)")
    args = parser.parse_args()

    version = project_version()
    print(f"Clipper Pro {version}")
    compile_translations()
    draw_icon(ICON)
    if not args.skip_compile:
        compile_app(version)
    assemble()
    self_test()
    if args.sign_pfx:
        sign([APP / EXE_NAME], args.sign_pfx)
    artifacts = [make_zip(version)]
    if (installer := make_installer(version)) is not None:
        if args.sign_pfx:
            sign([installer], args.sign_pfx)
        artifacts.append(installer)
    step("Done")
    for artifact in artifacts:
        print(f"   {artifact.relative_to(REPO_ROOT)}  ({artifact.stat().st_size / 2**20:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
