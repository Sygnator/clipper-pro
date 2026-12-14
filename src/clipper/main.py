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

from clipper import APP_ID, APP_NAME, __version__
from clipper.core.ffmpeg.locate import Located, candidate_dirs, locate
from clipper.platform.paths import data_dirs, resolve_app_dir

log = logging.getLogger("clipper")

THUMBNAIL_CACHE_BYTES = 300 * 1024 * 1024
KEYFRAME_CACHE_BYTES = 20 * 1024 * 1024  # an entry is about 65 kB for a two-hour video
WAVEFORM_CACHE_BYTES = 50 * 1024 * 1024  # an entry is about 720 kB for a two-hour video
# The primary answers from its event loop, so a forwarded launch waits out its start-up too:
# Explorer starts every selected file's launch at once, and a cold start takes seconds.
FORWARD_TIMEOUT_MS = 20_000
UPDATE_CHECK_DELAY_MS = 3_000  # after the window is up, so start-up isn't slower


def is_frozen() -> bool:
    """True in the built app (Nuitka sets ``__compiled__``, PyInstaller ``sys.frozen``)."""
    return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


def executable_path() -> Path:
    """The program that was started: ClipperPro.exe when built, else the interpreter."""
    if is_frozen() and sys.platform == "win32":
        from clipper.platform.shell_integration_win import running_executable

        return running_executable()
    return Path(sys.argv[0] if is_frozen() else sys.executable).resolve()


def launcher_path() -> Path:
    """What the user starts: the .AppImage file when running from one, else the executable.

    Inside an AppImage the executable lives under a temporary mount point (``APPDIR``) that
    disappears when the app exits, so restarting and the applications-menu entry must name
    the ``APPIMAGE`` file instead. The variables are only trusted when this executable is
    really inside ``APPDIR``: a child of another AppImage inherits them.
    """
    exe = executable_path()
    appimage, appdir = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if is_frozen() and sys.platform.startswith("linux") and appimage and appdir:
        if exe.is_relative_to(Path(appdir).resolve()):
            return Path(appimage)
    return exe


def relaunch_command() -> tuple[str, list[str]]:
    if is_frozen():
        return str(launcher_path()), []
    return sys.executable, ["-m", "clipper"]


def app_dir() -> Path:
    return resolve_app_dir(
        frozen=is_frozen(),
        executable=executable_path(),  # sys.executable is an 8.3 path to a missing file there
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
    from clipper.ui.explorer_menu import set_registered

    app = QCoreApplication(sys.argv[:1])
    translator = i18n.load_translator(i18n.system_language())
    if translator is not None:
        app.installTranslator(translator)
    try:
        set_registered(shell.WinRegistry(), register, shell.running_executable())
    except OSError as exc:
        print(f"Could not change the registry: {exc}", file=sys.stderr)
        return 1
    return 0


def user_name() -> str:
    try:
        return getpass.getuser()
    except (OSError, KeyError, ImportError):  # no login name in this environment
        return str(Path.home())


def run_gui(files: list[Path]) -> int:
    started = time.monotonic()
    from PySide6.QtCore import QProcess, QTimer, QUrl
    from PySide6.QtGui import QDesktopServices, QIcon
    from PySide6.QtNetwork import QNetworkProxyFactory
    from PySide6.QtWidgets import QApplication, QMessageBox

    from clipper.core.cache import DiskCache
    from clipper.core.ffmpeg import readiness
    from clipper.core.ffmpeg.probe import KeyframeProber, Prober
    from clipper.core.ffmpeg.runner import CutRunner
    from clipper.core.ffmpeg.thumbnails import ThumbnailService
    from clipper.core.ffmpeg.waveform import WaveformService
    from clipper.core.session import Session
    from clipper.platform import desktop_entry_linux
    from clipper.platform import shell_integration_win as shell
    from clipper.platform.logs import ErrorReporter, setup_logging
    from clipper.platform.release_feed import ReleaseFeed, use_system_tls
    from clipper.platform.reveal import reveal
    from clipper.platform.settings import AppSettings
    from clipper.platform.single_instance import (
        LaunchChooser,
        SingleInstance,
        allow_foreground_switch,
        process_start_time,
        server_name,
    )
    from clipper.player.qt_player import QtPlayer
    from clipper.ui import i18n
    from clipper.ui.about_dialog import AboutDialog
    from clipper.ui.applications_menu import ApplicationsMenu
    from clipper.ui.apply_settings import apply_changes, confirm_restart
    from clipper.ui.dialogs import QtDialogs
    from clipper.ui.explorer_menu import ExplorerMenu
    from clipper.ui.main_window import MainWindow
    from clipper.ui.settings_dialog import FileManagerMenu, SettingsDialog
    from clipper.ui.theme import ThemeMode, apply_theme
    from clipper.ui.updates import QtUpdateDialogs, UpdateChecker

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("ClipperPro")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)  # ties the window to APP_ID.desktop on Wayland
    icon = app_dir() / f"{APP_ID}.png"  # only the Linux build ships it; Windows uses the exe's
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))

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

    settings = AppSettings(dirs.settings_file)
    apply_theme(app, ThemeMode(settings.theme))
    language = settings.language if settings.language != "system" else i18n.system_language()
    # Keep references: Qt doesn't own installed translators, so they'd be collected.
    translators = [
        t
        for t in (i18n.load_translator(language), i18n.load_qt_translator(language))
        if t is not None
    ]
    for translator in translators:
        app.installTranslator(translator)
    log.info("language %s, %d translation catalogue(s) loaded", language, len(translators))

    ffmpeg = readiness.check(find_ffmpeg())
    tools = readiness.usable_tools(ffmpeg)
    dialogs = QtDialogs()
    thumbnail_dir = dirs.cache_dir / "thumbnails"
    waveform_dir = dirs.cache_dir / "waveforms"
    keyframe_dir = dirs.cache_dir / "keyframes"
    session = Session()
    session.set_mode(settings.default_mode)
    window = MainWindow(
        session=session,
        player=QtPlayer(app),
        runner=CutRunner(app),
        prober=Prober(tools.ffprobe if tools else None, app),
        dialogs=dialogs,
        ffmpeg=ffmpeg,
        keyframer=KeyframeProber(tools.ffprobe, keyframe_dir, app) if tools else None,
        thumbnails=ThumbnailService(tools.ffmpeg, thumbnail_dir, parent=app)
        if tools and settings.thumbnails
        else None,
        waveform=WaveformService(tools.ffmpeg, waveform_dir, parent=app)
        if tools and settings.waveform
        else None,
        trash_source=settings.trash_source,
        queue_subfolder=settings.queue_subfolder,
        queue_on_timeline=settings.queue_on_timeline,
    )
    dialogs.parent_widget = window

    def remember_queue_subfolder(checked: bool) -> None:
        settings.queue_subfolder = checked

    def remember_queue_on_timeline(shown: bool) -> None:
        settings.queue_on_timeline = shown

    window.queue_subfolder_changed.connect(remember_queue_subfolder)
    window.queue_on_timeline_changed.connect(remember_queue_on_timeline)

    def show_error(message: str, details: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Critical, APP_NAME, message)
        box.setInformativeText(f"Details were written to {log_file}." if log_file else "")
        box.setDetailedText(details)
        box.exec()

    sys.excepthook = ErrorReporter(show_error)

    exe = launcher_path()
    # Registering the interpreter in dev would point the menu at python.
    menu: FileManagerMenu | None = None
    if is_frozen() and sys.platform == "win32":
        menu = ExplorerMenu(shell.WinRegistry(), exe)
    elif is_frozen() and sys.platform.startswith("linux"):
        home = desktop_entry_linux.data_home(os.environ, Path.home())
        menu = ApplicationsMenu(home, exe, app_dir() / f"{APP_ID}.png")
    restart = False

    def open_settings() -> None:
        nonlocal restart
        dialog = SettingsDialog(settings, menu=menu, parent=window)
        accepted = dialog.exec()
        dialog.deleteLater()
        if accepted and dialog.changes.trash_source_changed:
            window.set_trash_source(settings.trash_source)
        if accepted and apply_changes(
            dialog.changes,
            settings,
            app=app,
            session=session,
            ask_restart=lambda: confirm_restart(window),
        ):
            restart = True
            window.close()  # Settings is disabled during a cut, so this closes now

    window.settings_requested.connect(open_settings)
    licenses_dir = app_dir() / "licenses" if is_frozen() else app_dir() / "packaging" / "licenses"

    def open_about() -> None:
        dialog = AboutDialog(__version__, ffmpeg, licenses_dir, window)
        dialog.exec()
        dialog.deleteLater()

    window.about_requested.connect(open_about)
    window.log_folder_requested.connect(
        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(dirs.log_dir)))
    )

    def show_in_folder(path: Path) -> None:
        def open_folder() -> None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))

        reveal(path, open_folder)

    window.show_in_folder_requested.connect(show_in_folder)

    # The update check (ADR 0010): one request to GitHub a day, through the system proxy
    # and, on Windows, the system's TLS.
    QNetworkProxyFactory.setUseSystemConfiguration(True)
    use_system_tls()
    updates = UpdateChecker(
        settings,
        ReleaseFeed(app),
        window.update_notice,
        running=__version__,
        dialogs=QtUpdateDialogs(window),
        open_url=lambda url: QDesktopServices.openUrl(QUrl(url)),
        parent=app,
    )
    window.update_check_requested.connect(updates.check_now)

    window.show()
    log.info("window shown %.2f s after start-up began", time.monotonic() - started)

    # Trim the caches once the window is up, not before. Each has its own budget, so
    # the many cheap thumbnails never push out keyframe lists, which cost a full scan.
    def prune_caches() -> None:
        DiskCache(thumbnail_dir).prune(THUMBNAIL_CACHE_BYTES)
        DiskCache(keyframe_dir).prune(KEYFRAME_CACHE_BYTES)
        DiskCache(waveform_dir).prune(WAVEFORM_CACHE_BYTES)

    QTimer.singleShot(10_000, prune_caches)  # pyright: ignore[reportUnknownMemberType]
    QTimer.singleShot(UPDATE_CHECK_DELAY_MS, updates.check_if_due)  # pyright: ignore[reportUnknownMemberType]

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
        code = app.exec()
    finally:
        instance.close()
    if restart:  # after closing the server, so the new process becomes the primary
        program, arguments = relaunch_command()
        log.info("restarting: %s %s", program, arguments)
        QProcess.startDetached(program, arguments)
    return code
