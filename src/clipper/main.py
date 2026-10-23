"""Entry point: parses the command line and wires the application together.

This is the only module that knows every part of the app; the parts only know the
interfaces they are given.
"""

from __future__ import annotations

import argparse
import getpass
import logging
import os
import sys
import time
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
# Off until they load faster and Phase 5 adds a setting for them (plans/README.md):
# on a short 4K video they took far too long to appear.
THUMBNAILS_ENABLED = False
# The primary answers from its event loop, so a forwarded launch waits out its start-up too:
# Explorer starts every selected file's launch at once, and a cold start takes seconds.
FORWARD_TIMEOUT_MS = 20_000


def is_frozen() -> bool:
    """True in the built app (Nuitka sets ``__compiled__``, PyInstaller ``sys.frozen``)."""
    return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


def app_dir() -> Path:
    return resolve_app_dir(
        frozen=is_frozen(),
        executable=Path(sys.executable),
        package_dir=Path(__file__).resolve().parent,
    )


def find_ffmpeg() -> Located:
    return locate(candidate_dirs(app_dir(), os.environ), os.environ.get("PATH"))


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="clipper", description=f"{APP_NAME}: trim videos.")
    parser.add_argument("files", nargs="*", help="video to open (the last one wins)")
    parser.add_argument(
        "--self-test", action="store_true", help="check the FFmpeg pipeline headlessly and exit"
    )
    explorer = parser.add_mutually_exclusive_group()
    explorer.add_argument(
        "--register-explorer",
        action="store_true",
        help='add "Open in Clipper Pro" to the Explorer menu for this user (Windows) and exit',
    )
    explorer.add_argument(
        "--unregister-explorer",
        action="store_true",
        help="remove the Explorer menu entries again (Windows) and exit",
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.self_test:
        from clipper import selftest

        return selftest.run(find_ffmpeg())
    if args.register_explorer or args.unregister_explorer:
        return explorer_integration(register=args.register_explorer)
    return run_gui([Path(f) for f in args.files])


def explorer_integration(*, register: bool) -> int:
    """Headless ``--register-explorer`` / ``--unregister-explorer``, used by the installer."""
    if sys.platform != "win32":
        print("Explorer integration is only available on Windows.", file=sys.stderr)
        return 2
    if register and not is_frozen():
        print("Register the built ClipperPro.exe, not the Python interpreter.", file=sys.stderr)
        return 2
    from PySide6.QtCore import QCoreApplication

    from clipper.platform import shell_integration_win as shell
    from clipper.ui import i18n

    app = QCoreApplication(sys.argv[:1])
    translator = i18n.load_translator(i18n.system_language())
    if translator is not None:
        app.installTranslator(translator)
    registry = shell.WinRegistry()
    try:
        if register:
            label = QCoreApplication.translate("Explorer", "Open in Clipper Pro")
            shell.register(registry, shell.running_executable(), label)
        else:
            shell.unregister(registry)
    except OSError as exc:
        print(f"Could not change the registry: {exc}", file=sys.stderr)
        return 1
    finally:
        shell.notify_shell()
    return 0


def user_name() -> str:
    try:
        return getpass.getuser()
    except (OSError, KeyError, ImportError):  # no login name in this environment
        return str(Path.home())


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


def run_gui(files: list[Path]) -> int:
    started = time.monotonic()
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from clipper.core.cache import DiskCache
    from clipper.core.ffmpeg.probe import KeyframeProber, Prober
    from clipper.core.ffmpeg.runner import CutRunner
    from clipper.core.ffmpeg.thumbnails import ThumbnailService
    from clipper.core.session import Session
    from clipper.platform.logs import ErrorReporter, setup_logging
    from clipper.platform.single_instance import (
        LaunchChooser,
        SingleInstance,
        allow_foreground_switch,
        process_start_time,
        server_name,
    )
    from clipper.player.qt_player import QtPlayer
    from clipper.ui import i18n
    from clipper.ui.dialogs import QtDialogs
    from clipper.ui.main_window import MainWindow

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("ClipperPro")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")

    # A second launch (Explorer starts one per selected file) hands its files to the
    # window that is already open, before doing any slow start-up work.
    instance = SingleInstance(server_name(user_name()), app)
    paths = [str(f.expanduser().resolve()) for f in files]
    if not instance.try_become_primary():
        allow_foreground_switch()
        if instance.forward_or_become_primary(paths, timeout_ms=FORWARD_TIMEOUT_MS):
            return 0
        # This launch took over from a primary that was closing, or the primary didn't
        # answer at all: either way, open a window here.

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
    log.info("language %s, %d translation catalogue(s) loaded", language, len(translators))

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
        thumbnails=ThumbnailService(tools.ffmpeg, thumbnail_dir, parent=app)
        if tools and THUMBNAILS_ENABLED
        else None,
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
    log.info("window shown %.2f s after start-up began", time.monotonic() - started)
    # Trim the thumbnail cache once the window is up, not before.
    QTimer.singleShot(  # pyright: ignore[reportUnknownMemberType]
        10_000, lambda: DiskCache(thumbnail_dir).prune(THUMBNAIL_CACHE_BYTES)
    )

    # Several files selected in Explorer: show the right-clicked one, which Explorer
    # launched first, not whichever launch reached the window last.
    chooser = LaunchChooser()

    def on_launch_received(received: list[str], launched_at: float) -> None:
        if window.isMinimized():
            window.showNormal()
        window.raise_()
        window.activateWindow()
        if received and chooser.accept(launched_at):
            window.open_external(received)

    instance.launch_received.connect(on_launch_received)
    if paths and chooser.accept(process_start_time()):
        QTimer.singleShot(0, lambda: window.open_external(paths))
    try:
        return app.exec()
    finally:
        instance.close()
