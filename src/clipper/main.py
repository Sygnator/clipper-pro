"""Entry point: parses the command line and wires the application together.

This is the only module that knows every part of the app; the parts only know the
interfaces they are given.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from clipper import APP_NAME, __version__
from clipper.core.ffmpeg.locate import (
    FfmpegTools,
    Located,
    candidate_dirs,
    is_supported_version,
    locate,
    parse_ffmpeg_version,
)
from clipper.platform.paths import data_dirs, resolve_app_dir

log = logging.getLogger("clipper")

THUMBNAIL_CACHE_BYTES = 300 * 1024 * 1024


def app_dir() -> Path:
    return resolve_app_dir(
        frozen=bool(getattr(sys, "frozen", False)) or "__compiled__" in globals(),
        executable=Path(sys.executable),
        package_dir=Path(__file__).resolve().parent,
    )


def find_ffmpeg() -> Located:
    return locate(candidate_dirs(app_dir(), os.environ), os.environ.get("PATH"))


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="clipper", description=f"{APP_NAME}: trim videos.")
    parser.add_argument("file", nargs="?", help="video to open")
    parser.add_argument(
        "--self-test", action="store_true", help="check the FFmpeg pipeline headlessly and exit"
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.self_test:
        from clipper import selftest

        return selftest.run(find_ffmpeg())
    return run_gui(Path(args.file) if args.file else None)


def _usable_tools(located: Located) -> tuple[FfmpegTools | None, list[str]]:
    """The located tools if their version is supported, plus notes for the banner."""
    from clipper.core.ffmpeg.process import run_sync

    if located.tools is None:
        return None, list(located.searched)
    result = run_sync([str(located.tools.ffmpeg), "-version"], timeout_s=15)
    if result.exit_code != 0:
        log.warning("ffmpeg -version failed: %s", result.stderr[-500:])
        return None, [f"{located.tools.ffmpeg} (does not run)"]
    version = parse_ffmpeg_version(result.stdout.decode("utf-8", "replace"))
    if not is_supported_version(version):
        log.warning("unsupported FFmpeg version %s at %s", version, located.tools.ffmpeg)
        return None, [f"{located.tools.ffmpeg} (version {version}, 6.0 or newer needed)"]
    log.info("ffmpeg %s at %s", version, located.tools.ffmpeg)
    return located.tools, []


def run_gui(file: Path | None) -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from clipper.core.cache import DiskCache
    from clipper.core.ffmpeg.probe import KeyframeProber, Prober
    from clipper.core.ffmpeg.runner import CutRunner
    from clipper.core.ffmpeg.thumbnails import ThumbnailService
    from clipper.core.session import Session
    from clipper.platform.logs import ErrorReporter, setup_logging
    from clipper.player.qt_player import QtPlayer
    from clipper.ui import i18n
    from clipper.ui.dialogs import QtDialogs
    from clipper.ui.main_window import MainWindow

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("ClipperPro")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")

    dirs = data_dirs(app_dir(), platform=sys.platform, env=os.environ, home=Path.home())
    log_file = setup_logging(dirs.log_dir)
    log.info("%s %s starting; log at %s", APP_NAME, __version__, log_file)

    language = i18n.system_language()
    # Keep references: Qt doesn't own installed translators, so they'd be collected.
    translators = [
        t
        for t in (i18n.load_translator(language), i18n.load_qt_translator(language))
        if t is not None
    ]
    for translator in translators:
        app.installTranslator(translator)

    tools, notes = _usable_tools(find_ffmpeg())
    dialogs = QtDialogs()
    thumbnail_dir = dirs.cache_dir / "thumbnails"
    window = MainWindow(
        session=Session(),
        player=QtPlayer(app),
        runner=CutRunner(app),
        prober=Prober(tools.ffprobe if tools else None, app),
        dialogs=dialogs,
        tools=tools,
        keyframer=KeyframeProber(tools.ffprobe, dirs.cache_dir / "keyframes", app)
        if tools
        else None,
        thumbnails=ThumbnailService(tools.ffmpeg, thumbnail_dir, parent=app) if tools else None,
    )
    dialogs.parent_widget = window
    window.set_ffmpeg_search_report(notes)

    def show_error(message: str, details: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Critical, APP_NAME, message)
        box.setInformativeText(f"Details were written to {log_file}." if log_file else "")
        box.setDetailedText(details)
        box.exec()

    sys.excepthook = ErrorReporter(show_error)

    window.show()
    # Trim the thumbnail cache once the window is up, not before.
    QTimer.singleShot(  # pyright: ignore[reportUnknownMemberType]
        10_000, lambda: DiskCache(thumbnail_dir).prune(THUMBNAIL_CACHE_BYTES)
    )
    if file is not None:
        QTimer.singleShot(0, lambda: window.open_file(file))
    return app.exec()
