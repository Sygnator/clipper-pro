"""Render the website's screenshots from the real app (plan 031).

    uv run python scripts/site_screenshots.py VIDEO [--start S] [--end E] [--playhead T]

1. For each theme (light, dark) and language (en, pl), start a child process that opens VIDEO
   in a real MainWindow and captures main.png, zoom.png and settings.png into
   site/src/assets/screenshots/<language>/<theme>/.
2. Render the social preview images site/public/og-en.png and og-pl.png (1200x630) and
   site/public/apple-touch-icon.png (180x180).

Needs vendor/ffmpeg (scripts/fetch_ffmpeg.py) and compiled translations
(scripts/translations.py build). Your own settings are not touched: the children use a
temporary settings file.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from build_common import REPO_ROOT, render_icon, step

sys.path.insert(0, str(REPO_ROOT / "src"))

SHOTS = REPO_ROOT / "site" / "src" / "assets" / "screenshots"
PUBLIC = REPO_ROOT / "site" / "public"
THEMES = ("light", "dark")
LANGUAGES = ("en", "pl")
TAGLINES = {
    "en": "Cut video clips losslessly, in seconds.",
    "pl": "Przycinaj wideo bez utraty jakości, w kilka sekund.",
}
MAX_WIDTH = 1600
WINDOW_SIZE = (1440, 900)


# ---------------------------------------------------------------------- the child
def pump(app: object, milliseconds: int) -> None:
    """Let Qt run for a while so layouts, the player and the thumbnails catch up."""
    from PySide6.QtTest import QTest

    QTest.qWait(milliseconds)


def wait_until(app: object, condition: object, timeout_ms: int, what: str) -> None:
    waited = 0
    while not condition():  # type: ignore[operator]
        if waited >= timeout_ms:
            raise SystemExit(f"timed out waiting for {what}")
        pump(app, 50)
        waited += 50


def distinct_colours(image: object, rect: object) -> int:
    """How many different colours a 20x20 grid shows over ``rect``, inset by 10 %."""
    left, top = rect.x(), rect.y()  # type: ignore[attr-defined]
    width, height = rect.width(), rect.height()  # type: ignore[attr-defined]
    x0, x1 = left + width // 10, left + width * 9 // 10
    y0, y1 = top + height // 10, top + height * 9 // 10
    colours = set()
    for row in range(20):
        for column in range(20):
            x = x0 + (x1 - x0) * column // 19
            y = y0 + (y1 - y0) * row // 19
            colours.add(image.pixel(x, y))  # type: ignore[attr-defined]
    return len(colours)


def player_frame(app: object, window: object) -> object:
    """The frame the app's player is showing, from the video sink (not from the screen)."""
    sink = window.player.widget().videoSink()  # type: ignore[attr-defined]
    for _ in range(30):
        frame = sink.videoFrame().toImage()
        if not frame.isNull():
            return frame
        pump(app, 100)
    raise SystemExit("no video frame from the player")


def capture_window(app: object, window: object, target: Path) -> None:
    """Qt's rendering of the window plus the player's real frame over the video widget.

    QVideoWidget draws on its own native surface, which neither grab() nor a screen grab
    sees, so the frame is painted on afterwards. Nothing is read from the screen.
    """
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtGui import QColor, QPainter

    image = window.grab().toImage()  # type: ignore[attr-defined]
    video = window.player.widget()  # type: ignore[attr-defined]
    ratio = image.devicePixelRatio()
    origin = video.mapTo(window, QPoint(0, 0))
    rect = QRect(
        round(origin.x() * ratio),
        round(origin.y() * ratio),
        round(video.width() * ratio),
        round(video.height() * ratio),
    )
    frame = player_frame(app, window)
    scaled = frame.scaled(
        rect.size(),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    painter = QPainter(image)
    painter.fillRect(rect, QColor("black"))
    painter.drawImage(
        rect.x() + (rect.width() - scaled.width()) // 2,
        rect.y() + (rect.height() - scaled.height()) // 2,
        scaled,
    )
    painter.end()
    # Check before any scaling: smoothing adds colours and can hide a blank area.
    if distinct_colours(image, rect) < 5:
        raise SystemExit("the video area is blank: the capture missed the video frame")
    save_image(image, target)


def save_image(image: object, target: Path) -> None:
    from PySide6.QtCore import Qt

    if image.width() > MAX_WIDTH:  # type: ignore[attr-defined]
        image = image.scaledToWidth(  # type: ignore[attr-defined]
            MAX_WIDTH, Qt.TransformationMode.SmoothTransformation
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(target), "PNG"):  # type: ignore[attr-defined]
        raise SystemExit(f"could not write {target}")
    print(f"   wrote {target.relative_to(REPO_ROOT)}", flush=True)


def run_child(args: argparse.Namespace) -> int:
    os.environ["QT_SCALE_FACTOR"] = "1"
    theme, language, out_dir, video = args.child
    out = Path(out_dir)

    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from clipper.core.ffmpeg import readiness
    from clipper.core.ffmpeg.probe import KeyframeProber, Prober
    from clipper.core.ffmpeg.runner import CutRunner
    from clipper.core.ffmpeg.thumbnails import ThumbnailService
    from clipper.core.session import CutMode, Session
    from clipper.main import find_ffmpeg
    from clipper.platform.settings import AppSettings
    from clipper.player.qt_player import QtPlayer
    from clipper.ui import i18n
    from clipper.ui.dialogs import QtDialogs
    from clipper.ui.main_window import MainWindow
    from clipper.ui.settings_dialog import SettingsDialog
    from clipper.ui.theme import ThemeMode, apply_theme

    app = QApplication(sys.argv[:1])
    with tempfile.TemporaryDirectory(prefix="clipper-shots-") as tmp:
        tmp_dir = Path(tmp)
        settings = AppSettings(tmp_dir / "settings.ini")
        settings.language = language
        settings.theme = theme
        settings.default_mode = CutMode.FAST_COPY
        settings.thumbnails = True
        settings.sync()

        apply_theme(app, ThemeMode(theme))
        translators = [
            t
            for t in (i18n.load_translator(language), i18n.load_qt_translator(language))
            if t is not None
        ]
        for translator in translators:
            app.installTranslator(translator)

        ffmpeg = readiness.check(find_ffmpeg())
        tools = readiness.usable_tools(ffmpeg)
        if tools is None:
            raise SystemExit(
                "FFmpeg not found: run scripts/fetch_ffmpeg.py or set CLIPPER_FFMPEG_DIR"
            )
        session = Session()
        session.set_mode(settings.default_mode)
        window = MainWindow(
            session=session,
            player=QtPlayer(app),
            runner=CutRunner(app),
            prober=Prober(tools.ffprobe, app),
            dialogs=QtDialogs(),
            ffmpeg=ffmpeg,
            keyframer=KeyframeProber(tools.ffprobe, tmp_dir / "keyframes", app),
            thumbnails=ThumbnailService(tools.ffmpeg, tmp_dir / "thumbnails", parent=app),
        )
        window.resize(*WINDOW_SIZE)
        window.show()
        window.activateWindow()
        QTest.qWaitForWindowExposed(window, 5000)

        window.open_file(Path(video))
        wait_until(
            app,
            lambda: session.media is not None and session.effective_start is not None,
            30_000,
            "the video and its keyframes to load",
        )
        pump(app, 3000)  # thumbnails
        session.set_range(args.start, args.end)
        window.player.seek(args.playhead)
        pump(app, 1500)
        capture_window(app, window, out / "main.png")

        window.snap_check.setChecked(True)
        window.timeline.set_zoom(min(4.0, window.timeline.max_zoom()), anchor=args.start)
        pump(app, 1000)
        capture_window(app, window, out / "zoom.png")

        dialog = SettingsDialog(settings, menu=None, parent=window)
        dialog.show()
        pump(app, 500)
        save_image(dialog.grab().toImage(), out / "settings.png")
        dialog.close()
        window.close()
    return 0


# --------------------------------------------------------------------- the parent
def render_social_images() -> None:
    if sys.platform != "win32":  # the offscreen platform has no fonts on Windows
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPainterPath

    _app = QGuiApplication.instance() or QGuiApplication([])

    step("Rendering the touch icon and the social preview images")
    ((_size, icon_bytes),) = render_icon([180])
    PUBLIC.mkdir(parents=True, exist_ok=True)
    (PUBLIC / "apple-touch-icon.png").write_bytes(icon_bytes)
    print("   wrote site/public/apple-touch-icon.png")

    icon = QImage()
    icon.loadFromData(render_icon([160])[0][1])
    for language in LANGUAGES:
        image = QImage(1200, 630, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor("#111215"))
        p = QPainter(image)
        p.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        p.drawImage(80, 80, icon)

        title_font = QFont()
        title_font.setBold(True)
        title_font.setPixelSize(72)
        p.setFont(title_font)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(80, 330, 560, 100), Qt.AlignmentFlag.AlignLeft, "Clipper Pro")

        tag_font = QFont()
        tag_font.setPixelSize(34)
        p.setFont(tag_font)
        p.setPen(QColor("#9aa0a6"))
        p.drawText(
            QRectF(80, 440, 560, 140),
            Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
            TAGLINES[language],
        )

        shot = QImage(str(SHOTS / language / "dark" / "main.png"))
        if not shot.isNull():
            shot = shot.scaledToWidth(620, Qt.TransformationMode.SmoothTransformation)
            y = (630 - shot.height()) // 2
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(660, y, shot.width(), shot.height()), 12, 12)
            p.setClipPath(clip)
            p.drawImage(660, y, shot)
        p.end()
        target = PUBLIC / f"og-{language}.png"
        if not image.save(str(target), "PNG"):
            raise SystemExit(f"could not write {target}")
        print(f"   wrote {target.relative_to(REPO_ROOT)}")


def run_parent(args: argparse.Namespace) -> int:
    video = Path(args.video).resolve()
    if not video.is_file():
        raise SystemExit(f"no such video: {video}")
    for language in LANGUAGES:
        for theme in THEMES:
            step(f"Capturing {language} / {theme}")
            subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--child",
                    theme,
                    language,
                    str(SHOTS / language / theme),
                    str(video),
                    "--start",
                    str(args.start),
                    "--end",
                    str(args.end),
                    "--playhead",
                    str(args.playhead),
                ],
                check=True,
            )
    render_social_images()
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render the website's screenshots.")
    parser.add_argument("video", nargs="?", help="the clip to open in the app")
    parser.add_argument("--start", type=float, default=12.5, help="range start in seconds")
    parser.add_argument("--end", type=float, default=41.0, help="range end in seconds")
    parser.add_argument("--playhead", type=float, default=31.24, help="playhead in seconds")
    parser.add_argument("--child", nargs=4, metavar=("THEME", "LANG", "OUTDIR", "VIDEO"))
    args = parser.parse_args(argv)
    if args.child is None and args.video is None:
        parser.error("VIDEO is required")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    return run_child(args) if args.child else run_parent(args)


if __name__ == "__main__":
    raise SystemExit(main())
