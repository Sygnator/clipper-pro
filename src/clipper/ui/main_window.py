"""The main window: composes the views and turns user actions into Session changes.

It owns no media or process logic. Everything slow or modal is injected (player,
runner, prober, dialogs), which is what lets the UI tests drive it with fakes.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Protocol

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QDragEnterEvent,
    QDropEvent,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from clipper import APP_NAME
from clipper.core.ffmpeg.jobs import CutJob, plan_cut
from clipper.core.ffmpeg.locate import FfmpegTools
from clipper.core.ffmpeg.probe import ProbeError
from clipper.core.ffmpeg.runner import CutResult, CutStatus
from clipper.core.session import CutMode, MediaInfo, Problem, Session
from clipper.core.timecode import TimecodeError, format_time, parse_time
from clipper.player.base import Player, SignalAttr
from clipper.ui.shortcuts_dialog import Section, ShortcutsDialog
from clipper.ui.theme import ThemeTokens, tokens_for
from clipper.ui.timeline import ThumbnailSource, TimelineWidget

log = logging.getLogger(__name__)

PROGRESS_STEPS = 1000


def window_style(tokens: ThemeTokens) -> str:
    t = tokens
    return f"""
QLineEdit[invalid="true"] {{ border: 1px solid {t.error}; background: {t.error_bg}; }}
#ffmpegMissingBanner {{ background: {t.banner_bg}; color: {t.banner_fg};
                       border: 1px solid {t.banner_border}; border-radius: 4px; padding: 8px; }}
#dropHint {{ border: 2px dashed palette(mid); border-radius: 8px; color: palette(placeholder-text);
            font-size: 15px; }}
#problemLabel {{ color: {t.error}; }}
#mediaInfoLabel, #effectiveStartLabel {{ color: palette(placeholder-text); }}
"""


class Runner(Protocol):
    progress: SignalAttr  # (fraction: float)
    finished: SignalAttr  # (result: CutResult)

    def start(self, job: CutJob) -> None: ...

    def cancel(self) -> None: ...

    def is_running(self) -> bool: ...


class Dialogs(Protocol):
    def error(self, title: str, text: str, details: str = "") -> None: ...

    def confirm_overwrite(self, path: Path) -> bool: ...

    def confirm_quit_during_cut(self) -> bool: ...

    def choose_source(self) -> Path | None: ...

    def choose_output(self, suggested: Path) -> Path | None: ...


Prober = Callable[[Path, Callable[[MediaInfo], None], Callable[[ProbeError], None]], None]
Keyframer = Callable[
    [Path, Callable[[tuple[float, ...]], None], Callable[[ProbeError], None]], None
]


def plain(text: str) -> str:
    """A menu label without its mnemonic and trailing ellipsis."""
    return text.replace("&", "").removesuffix("…")


def keys(action: QAction) -> str:
    """The action's main shortcut, written the way menus show it but with arrows as ←/→."""
    native = QKeySequence.SequenceFormat.NativeText
    text = action.shortcut().toString(native)
    for key, arrow in ((Qt.Key.Key_Left, "←"), (Qt.Key.Key_Right, "→")):
        text = text.replace(QKeySequence(key).toString(native), arrow)
    return text


def named[W: QWidget](widget: W, name: str) -> W:
    """Set the objectName that tests and stylesheets use to find a widget."""
    widget.setObjectName(name)
    return widget


class MainWindow(QMainWindow):
    # Menu requests the window can't serve itself; main.py owns settings and the app.
    settings_requested = Signal()
    about_requested = Signal()
    log_folder_requested = Signal()
    show_in_folder_requested = Signal(object)  # (path: Path) the saved clip

    def __init__(
        self,
        *,
        session: Session,
        player: Player,
        runner: Runner,
        prober: Prober,
        dialogs: Dialogs,
        tools: FfmpegTools | None,
        keyframer: Keyframer | None = None,
        thumbnails: ThumbnailSource | None = None,
    ) -> None:
        super().__init__()
        self.session = session
        self.player = player
        self.runner = runner
        self.prober = prober
        self.dialogs = dialogs
        self.tools = tools
        self.keyframer = keyframer
        self.thumbnails = thumbnails
        self._probe_token = 0
        self._probing = False
        self._close_when_idle = False
        self._running_mode: CutMode | None = None
        self._saved_output: Path | None = None
        self._shortcuts_dialog: ShortcutsDialog | None = None

        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self._apply_style()
        self.setMinimumSize(720, 560)
        self._build_menus()  # first: the widgets' hints name the actions' shortcuts
        self._build()

        session.subscribe(self._refresh)
        player.position_changed.connect(self._on_player_position)
        player.playing_changed.connect(self._on_playing_changed)
        player.error.connect(self._on_player_error)
        runner.progress.connect(self._on_progress)
        runner.finished.connect(self._on_finished)
        self._refresh()

    # ================================================================== layout
    def _build(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        self.banner = named(QLabel(), "ffmpegMissingBanner")
        self.banner.setWordWrap(True)
        self.banner.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.set_ffmpeg_search_report(())
        self.banner.setVisible(self.tools is None)
        root.addWidget(self.banner)

        # --- source row
        source_row = QHBoxLayout()
        self.open_button = named(QPushButton(self.tr("Open video…")), "openButton")
        self.open_button.setToolTip(self._hint(self.tr("Open a video file"), self.open_action))
        self.open_button.clicked.connect(self._choose_source)
        self.source_label = named(QLabel(self.tr("No video loaded")), "sourceLabel")
        self.source_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.media_info_label = named(QLabel(), "mediaInfoLabel")
        source_row.addWidget(self.open_button)
        source_row.addWidget(self.source_label, 1)
        source_row.addWidget(self.media_info_label)
        root.addLayout(source_row)

        # --- preview: a drop hint until something is loaded
        self.preview = QStackedWidget()
        self.drop_hint = named(
            QLabel(
                self.tr("Drop a video file here\nor click “Open video…”")
                + "\n\n"
                + self.tr("Press {key} to see the keyboard shortcuts").format(
                    key=keys(self.shortcuts_action)
                )
            ),
            "dropHint",
        )
        self.drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.addWidget(self.drop_hint)
        self.preview.addWidget(self.player.widget())
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        root.addWidget(self.preview, 1)

        # --- transport
        transport = QHBoxLayout()
        style = self.style()
        self.back_button = self._tool_button(
            style.standardIcon(QStyle.StandardPixmap.SP_MediaSeekBackward),
            self._hint(self.tr("Previous frame"), self.frame_back_action),
            lambda: self.player.step_frame(-1),
            "frameBackButton",
        )
        self.play_button = self._tool_button(
            style.standardIcon(QStyle.StandardPixmap.SP_MediaPlay),
            self._hint(self.tr("Play/pause"), self.play_action),
            self._toggle_play,
            "playButton",
        )
        self.forward_button = self._tool_button(
            style.standardIcon(QStyle.StandardPixmap.SP_MediaSeekForward),
            self._hint(self.tr("Next frame"), self.frame_forward_action),
            lambda: self.player.step_frame(1),
            "frameForwardButton",
        )
        self.position_label = named(QLabel(), "positionLabel")
        for widget in (self.back_button, self.play_button, self.forward_button):
            transport.addWidget(widget)
        transport.addSpacing(8)
        transport.addWidget(self.position_label)
        transport.addStretch(1)
        root.addLayout(transport)

        self.timeline = TimelineWidget(self.session, self.player, thumbnails=self.thumbnails)
        root.addWidget(self.timeline)

        # --- range
        range_grid = QGridLayout()
        self.start_edit = self._time_edit("startEdit")
        self.end_edit = self._time_edit("endEdit")
        set_start = named(
            QPushButton(self._hint(self.tr("Set to playhead"), self.set_start_action)),
            "setStartButton",
        )
        set_start.clicked.connect(self._set_start_at_playhead)
        set_end = named(
            QPushButton(self._hint(self.tr("Set to playhead"), self.set_end_action)),
            "setEndButton",
        )
        set_end.clicked.connect(self._set_end_at_playhead)
        self.length_label = named(QLabel(), "lengthLabel")
        self.effective_start_label = named(QLabel(), "effectiveStartLabel")
        self.effective_start_label.setToolTip(
            self.tr(
                "A lossless copy can only start at a keyframe, so the clip will begin "
                "a little before the start point. Use Accurate mode to start exactly."
            )
        )
        range_grid.addWidget(QLabel(self.tr("Start:")), 0, 0)
        range_grid.addWidget(self.start_edit, 0, 1)
        range_grid.addWidget(set_start, 0, 2)
        range_grid.addWidget(QLabel(self.tr("End:")), 0, 3)
        range_grid.addWidget(self.end_edit, 0, 4)
        range_grid.addWidget(set_end, 0, 5)
        range_grid.addWidget(self.length_label, 0, 6)
        range_grid.addWidget(self.effective_start_label, 0, 7)
        range_grid.setColumnStretch(8, 1)
        root.addLayout(range_grid)
        self.set_buttons = (set_start, set_end)

        # --- output
        output_row = QHBoxLayout()
        self.output_edit = named(QLineEdit(), "outputEdit")
        self.output_edit.setPlaceholderText(self.tr("Where to save the clip"))
        self.output_edit.editingFinished.connect(self._commit_output)
        self.save_as_button = named(QPushButton(self.tr("Save as…")), "saveAsButton")
        self.save_as_button.clicked.connect(self._choose_output)
        self.mode_combo = named(QComboBox(), "modeCombo")
        self.mode_combo.addItem(self.tr("Fast (lossless copy)"), CutMode.FAST_COPY)
        self.mode_combo.addItem(self.tr("Accurate (re-encode)"), CutMode.ACCURATE)
        self.mode_combo.setItemData(
            0,
            self.tr(
                "No quality loss and very fast, but the clip starts at the keyframe "
                "before the start point."
            ),
            Qt.ItemDataRole.ToolTipRole,
        )
        self.mode_combo.setItemData(
            1,
            self.tr("Starts exactly at the start point, but re-encodes the video (slower)."),
            Qt.ItemDataRole.ToolTipRole,
        )
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.snap_check = named(QCheckBox(self.tr("Snap start to keyframes")), "snapCheck")
        self.snap_check.setToolTip(
            self.tr(
                "While dragging, the start handle jumps to nearby keyframes, "
                "so a fast cut starts exactly where you see it."
            )
        )
        self.snap_check.toggled.connect(self.timeline.set_snap_to_keyframes)
        output_row.addWidget(QLabel(self.tr("Output file:")))
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(self.save_as_button)
        output_row.addSpacing(12)
        output_row.addWidget(QLabel(self.tr("Mode:")))
        output_row.addWidget(self.mode_combo)
        output_row.addWidget(self.snap_check)
        root.addLayout(output_row)

        self.problem_label = named(QLabel(), "problemLabel")
        root.addWidget(self.problem_label)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        root.addWidget(line)

        # --- run
        run_row = QHBoxLayout()
        self.progress = named(QProgressBar(), "progressBar")
        self.progress.setRange(0, PROGRESS_STEPS)
        self.progress.setValue(0)
        self.cut_button = named(QPushButton(self.tr("Cut")), "cutButton")
        self.cut_button.setDefault(True)
        self.cut_button.clicked.connect(self.start_cut)
        self.cancel_button = named(QPushButton(self.tr("Cancel")), "cancelButton")
        self.cancel_button.clicked.connect(self._cancel)
        run_row.addWidget(self.progress, 1)
        run_row.addWidget(self.cut_button)
        run_row.addWidget(self.cancel_button)
        root.addLayout(run_row)

        status_row = QHBoxLayout()
        self.status = named(QLabel(), "statusLabel")
        self.status.setWordWrap(True)
        self.show_in_folder_button = named(
            QPushButton(self.tr("Show in folder")), "showInFolderButton"
        )
        self.show_in_folder_button.setToolTip(self.tr("Open the folder with the saved clip"))
        self.show_in_folder_button.clicked.connect(self._show_in_folder)
        self.show_in_folder_button.hide()
        status_row.addWidget(self.status, 1)
        status_row.addWidget(self.show_in_folder_button)
        root.addLayout(status_row)

        self.setCentralWidget(central)
        self.resize(1000, 760)

    def _build_menus(self) -> None:
        # Every shortcut lives on a menu action, so the menus, the hints and the
        # shortcuts window all show the same keys. The actions stay enabled: their
        # slots ignore what doesn't apply, and a disabled one would let Space fall
        # through to the focused button.
        def action(
            text: str,
            name: str,
            slot: Callable[[], object],
            *shortcuts: str | QKeySequence.StandardKey,
        ) -> QAction:
            act = QAction(text, self)
            act.setObjectName(name)
            act.setShortcuts([QKeySequence(s) for s in shortcuts])
            act.triggered.connect(slot)
            return act

        def menu(title: str, *actions: QAction | None) -> QMenu:
            added = self.menuBar().addMenu(title)
            for act in actions:
                if act is None:
                    added.addSeparator()
                else:
                    added.addAction(act)
            return added

        self.open_action = action(
            self.tr("&Open video…"),
            "openAction",
            self._choose_source,
            QKeySequence.StandardKey.Open,
        )
        self.settings_action = action(
            self.tr("&Settings…"), "settingsAction", self.settings_requested.emit, "Ctrl+,"
        )
        quit_action = action(self.tr("&Quit"), "quitAction", self.close, "Ctrl+Q")

        self.play_action = action(self.tr("&Play/pause"), "playAction", self._toggle_play, "Space")
        self.frame_back_action = action(
            self.tr("P&revious frame"),
            "frameBackAction",
            lambda: self.player.step_frame(-1),
            "Left",
        )
        self.frame_forward_action = action(
            self.tr("&Next frame"), "frameForwardAction", lambda: self.player.step_frame(1), "Right"
        )
        back_action = action(
            self.tr("&Back 1 second"), "backAction", lambda: self._seek_by(-1.0), "Shift+Left"
        )
        forward_action = action(
            self.tr("&Forward 1 second"), "forwardAction", lambda: self._seek_by(1.0), "Shift+Right"
        )
        to_start_action = action(
            self.tr("Go to the &start"),
            "toStartAction",
            lambda: self._seek_to_bound(self.session.start),
            "Home",
        )
        to_end_action = action(
            self.tr("Go to the &end"),
            "toEndAction",
            lambda: self._seek_to_bound(self.session.end),
            "End",
        )

        self.set_start_action = action(
            self.tr("Set the &start at the playhead"),
            "setStartAction",
            self._set_start_at_playhead,
            "I",
        )
        self.set_end_action = action(
            self.tr("Set the &end at the playhead"), "setEndAction", self._set_end_at_playhead, "O"
        )
        # Ctrl+Enter comes first, so it's the one menus show; Ctrl+Return is the main Enter key.
        self.cut_action = action(
            self.tr("&Cut"), "cutAction", self.start_cut, "Ctrl+Enter", "Ctrl+Return"
        )
        cancel_action = action(self.tr("C&ancel the cut"), "cancelAction", self._cancel, "Esc")

        self.shortcuts_action = action(
            self.tr("&Keyboard shortcuts"), "shortcutsAction", self._show_shortcuts, "F1"
        )
        log_action = action(
            self.tr("Open the &log folder"), "logFolderAction", self.log_folder_requested.emit
        )
        about_action = action(
            self.tr("&About Clipper Pro"), "aboutAction", self.about_requested.emit
        )

        self._menus = (
            menu(self.tr("&File"), self.open_action, self.settings_action, None, quit_action),
            menu(
                self.tr("&Playback"),
                self.play_action,
                self.frame_back_action,
                self.frame_forward_action,
                back_action,
                forward_action,
                None,
                to_start_action,
                to_end_action,
            ),
            menu(
                self.tr("&Clip"),
                self.set_start_action,
                self.set_end_action,
                None,
                self.cut_action,
                cancel_action,
            ),
            menu(self.tr("&Help"), self.shortcuts_action, None, log_action, about_action),
        )

    def _hint(self, text: str, action: QAction) -> str:
        return f"{text} ({keys(action)})"

    def shortcut_sections(self) -> list[Section]:
        """What the shortcuts window lists: each menu's shortcuts, then the mouse."""
        sections: list[Section] = []
        for menu in self._menus:
            rows = [
                (keys(a), plain(a.text())) for a in menu.actions() if not a.shortcut().isEmpty()
            ]
            if rows:
                sections.append((plain(menu.title()), rows))
        sections.append(
            (
                self.tr("Mouse on the timeline"),
                [
                    (self.tr("Click or drag"), self.tr("Move the playhead")),
                    (self.tr("Drag a handle"), self.tr("Move the start or the end")),
                    (self.tr("Ctrl+wheel"), self.tr("Zoom in or out")),
                    (self.tr("Wheel"), self.tr("Scroll when zoomed in")),
                ],
            )
        )
        return sections

    def _show_shortcuts(self) -> None:
        # Not modal, so it can stay open as a cheat sheet next to the window.
        if self._shortcuts_dialog is None:
            self._shortcuts_dialog = ShortcutsDialog(self.shortcut_sections(), self)
        self._shortcuts_dialog.show()
        self._shortcuts_dialog.raise_()
        self._shortcuts_dialog.activateWindow()

    def _tool_button(self, icon: Any, tip: str, slot: Callable[[], None], name: str) -> QToolButton:
        button = named(QToolButton(), name)
        button.setIcon(icon)
        button.setToolTip(tip)
        button.setAutoRaise(True)
        button.clicked.connect(slot)
        return button

    def _time_edit(self, name: str) -> QLineEdit:
        edit = named(QLineEdit(), name)
        edit.setPlaceholderText("HH:MM:SS.mmm")
        edit.setToolTip(self.tr("Seconds, MM:SS or HH:MM:SS, with . or , before fractions"))
        edit.setMaximumWidth(130)
        edit.setProperty("invalid", False)
        edit.editingFinished.connect(lambda: self._on_time_edited(edit))
        return edit

    # ================================================================== loading
    def _choose_source(self) -> None:
        if self.runner.is_running():
            return
        if (path := self.dialogs.choose_source()) is not None:
            self.open_file(path)

    def open_file(self, path: Path) -> None:
        """Probe ``path`` asynchronously and load it into the Session on success."""
        path = Path(path).expanduser().resolve()
        if not path.is_file():
            self.dialogs.error(
                self.tr("Cannot open the video"), self.tr("The file does not exist."), str(path)
            )
            return
        self._probe_token += 1
        token = self._probe_token
        self._probing = True
        self.status.setText(self.tr("Reading {name}…").format(name=path.name))
        self._refresh()

        def succeeded(media: MediaInfo) -> None:
            if token != self._probe_token:
                return
            self._probing = False
            self.session.load(path, media)
            self._set_saved_output(None)
            self.player.load(path)
            self.preview.setCurrentIndex(1)
            self.status.setText(self.tr("Loaded {name}.").format(name=path.name))
            self._refresh()
            if media.keyframes is None:
                self._find_keyframes(path, token)

        def failed(error: ProbeError) -> None:
            if token != self._probe_token:
                return
            self._probing = False
            self.status.setText(self.tr("Could not read {name}.").format(name=path.name))
            self.dialogs.error(
                self.tr("Cannot open the video"),
                self.tr(
                    "FFprobe could not read “{name}”. It may be damaged or not a video."
                ).format(name=path.name),
                error.stderr or str(error),
            )
            self._refresh()

        self.prober(path, succeeded, failed)

    def _find_keyframes(self, path: Path, token: int) -> None:
        """Scan for keyframes in the background; the timeline shows them when they arrive."""
        if self.keyframer is None:
            return

        def succeeded(keyframes: tuple[float, ...]) -> None:
            if token == self._probe_token:
                self.session.set_keyframes(path, keyframes)

        def failed(error: ProbeError) -> None:
            log.warning("keyframe scan failed for %s: %s\n%s", path, error, error.stderr)

        self.keyframer(path, succeeded, failed)

    def open_external(self, paths: Sequence[str]) -> None:
        """Files from the command line or a second launch: the last one wins."""
        if not paths:
            return
        if self.runner.is_running():
            self.status.setText(
                self.tr("A cut is running. Open the file again when it has finished.")
            )
            return
        self.open_file(Path(paths[-1]))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        files = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if not files:
            return
        event.acceptProposedAction()
        if self.runner.is_running():
            self.status.setText(self.tr("Wait for the cut to finish before opening another file."))
            return
        self.open_file(Path(files[0]))

    def set_ffmpeg_search_report(self, searched: Sequence[str]) -> None:
        text = self.tr(
            "FFmpeg was not found, so cutting is disabled. Put ffmpeg and ffprobe in the "
            "“ffmpeg” folder next to the app, or set CLIPPER_FFMPEG_DIR."
        )
        if searched:
            text += "\n" + self.tr("Looked in: {places}").format(places=", ".join(searched))
        self.banner.setText(text)

    # ================================================================== editing
    def _on_time_edited(self, edit: QLineEdit) -> None:
        if edit.isModified() or edit.property("invalid"):
            self._commit_time(edit)

    def _commit_time(self, edit: QLineEdit) -> float | None:
        try:
            value = parse_time(edit.text())
        except TimecodeError:
            self._set_invalid(edit, True)
            return None
        self._set_invalid(edit, False)
        edit.setModified(False)
        if edit is self.start_edit:
            self.session.set_start(value)
        else:
            self.session.set_end(value)
        self._refresh()  # show the normalised text even if the value didn't change
        return value

    def _set_invalid(self, edit: QLineEdit, invalid: bool) -> None:
        if edit.property("invalid") == invalid:
            return
        edit.setProperty("invalid", invalid)
        edit.style().unpolish(edit)
        edit.style().polish(edit)
        self._refresh_actions()

    def _commit_output(self) -> None:
        if not self.output_edit.isModified():
            return
        self.output_edit.setModified(False)
        text = self.output_edit.text().strip().strip('"')
        path = Path(text).expanduser() if text else None
        if path is not None and not path.is_absolute() and self.session.source is not None:
            path = self.session.source.parent / path  # relative to the video, not the process
        self.session.set_output(path)
        self._refresh()

    def _choose_output(self) -> None:
        suggested = self.session.output or self.session.source
        if suggested is None:
            return
        if (path := self.dialogs.choose_output(suggested)) is not None:
            self.output_edit.setModified(False)
            self.session.set_output(path)

    def _on_mode_changed(self) -> None:
        mode = self.mode_combo.currentData()
        if isinstance(mode, CutMode):
            self.session.set_mode(mode)

    # ================================================================== player
    def _toggle_play(self) -> None:
        if self.session.source is None or self.runner.is_running():
            return
        if self.player.playing:
            self.player.pause()
        else:
            self.player.play()

    def _seek_by(self, seconds: float) -> None:
        self._seek_to(self.player.position + seconds)

    def _seek_to(self, seconds: float) -> None:
        if self.session.source is not None:
            self.player.seek(min(max(seconds, 0.0), self.session.duration))

    def _seek_to_bound(self, seconds: float) -> None:
        if not self.runner.is_running():
            self._seek_to(seconds)

    def _set_start_at_playhead(self) -> None:
        if self.session.source is None or self.runner.is_running():
            return
        self._set_invalid(self.start_edit, False)
        self.start_edit.setModified(False)
        self.session.set_start(self.player.position)
        self._refresh()  # show the normalised text even if the value didn't change

    def _set_end_at_playhead(self) -> None:
        if self.session.source is None or self.runner.is_running():
            return
        self._set_invalid(self.end_edit, False)
        self.end_edit.setModified(False)
        self.session.set_end(self.player.position)
        self._refresh()  # show the normalised text even if the value didn't change

    def _on_player_position(self, seconds: float) -> None:
        self.position_label.setText(
            f"{format_time(seconds)} / {format_time(self.session.duration)}"
        )

    def _on_playing_changed(self, playing: bool) -> None:
        icon = (
            QStyle.StandardPixmap.SP_MediaPause if playing else QStyle.StandardPixmap.SP_MediaPlay
        )
        self.play_button.setIcon(self.style().standardIcon(icon))

    def _on_player_error(self, message: str) -> None:
        self.status.setText(
            self.tr("Preview unavailable ({message}). Cutting still works.").format(message=message)
        )

    # ================================================================== cutting
    def start_cut(self) -> None:
        if self.runner.is_running() or self.tools is None or self._probing:
            return
        if self.session.source is None:
            return
        # Commit both fields together, so typing start and end in any order works (A3),
        # and refuse to cut if either one doesn't parse (A4).
        start, end = self.session.start, self.session.end
        failed = False
        for edit in (self.start_edit, self.end_edit):
            if not (edit.isModified() or edit.property("invalid")):
                continue
            try:
                value = parse_time(edit.text())
            except TimecodeError:
                self._set_invalid(edit, True)
                failed = True
                continue
            self._set_invalid(edit, False)
            edit.setModified(False)
            if edit is self.start_edit:
                start = value
            else:
                end = value
        if failed:
            self.status.setText(self.tr("Fix the highlighted time before cutting."))
            return
        self.session.set_range(start, end)
        self._commit_output()
        self._refresh()

        job = plan_cut(self.session, self.tools.ffmpeg)
        if not isinstance(job, CutJob):
            self.status.setText(self._problem_text(job[0]))
            return
        if job.final_output.exists() and not self.dialogs.confirm_overwrite(job.final_output):
            return
        self.player.pause()
        self.progress.setValue(0)
        self.status.setText(self.tr("Cutting…"))
        self._running_mode = job.mode
        self._set_saved_output(None)
        self.runner.start(job)
        self._refresh_actions()

    def _cancel(self) -> None:
        if self.runner.is_running():
            self.status.setText(self.tr("Cancelling…"))
            self.runner.cancel()

    def _on_progress(self, fraction: float) -> None:
        self.progress.setValue(round(fraction * PROGRESS_STEPS))
        self.status.setText(self.tr("Cutting… {percent}%").format(percent=round(fraction * 100)))

    def _set_saved_output(self, path: Path | None) -> None:
        """Remember the last saved clip; the Show in folder button follows it."""
        self._saved_output = path
        self.show_in_folder_button.setVisible(path is not None)

    def _show_in_folder(self) -> None:
        if self._saved_output is not None:
            self.show_in_folder_requested.emit(self._saved_output)

    def _on_finished(self, result: CutResult) -> None:
        if self._close_when_idle:
            self.close()
            return
        if result.status is CutStatus.SUCCEEDED:
            self.progress.setValue(PROGRESS_STEPS)
            self.status.setText(self.tr("Saved {path}").format(path=result.output))
            self._set_saved_output(result.output)
            QApplication.alert(self)  # flashes the taskbar button only if the window isn't active
        elif result.status is CutStatus.CANCELLED:
            self.progress.setValue(0)
            self.status.setText(self.tr("Cancelled. No file was written."))
        else:
            self.progress.setValue(0)
            self.status.setText(self.tr("Cutting failed."))
            hint = ""
            if self._running_mode is CutMode.FAST_COPY:
                hint = "\n\n" + self.tr(
                    "If the format doesn't support a lossless copy, try Accurate mode."
                )
            self.dialogs.error(
                self.tr("Cutting failed"),
                self.tr("FFmpeg could not create the clip.") + hint,
                result.stderr_tail,
            )
        self._refresh_actions()

    # ================================================================== closing
    def _apply_style(self) -> None:
        sheet = window_style(tokens_for(self.palette()))
        if sheet != self.styleSheet():  # setting it again would loop through changeEvent
            self.setStyleSheet(sheet)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self._apply_style()
        super().changeEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Closing during a cut asks first, then cancels so the temp file is removed (ADR 0005)."""
        if not self.runner.is_running():
            event.accept()
            return
        event.ignore()
        if self._close_when_idle or not self.dialogs.confirm_quit_during_cut():
            return
        if not self.runner.is_running():  # the cut ended while the question was open
            event.accept()
            return
        self._close_when_idle = True
        self._cancel()  # the window closes when the runner reports back

    # ================================================================== views
    def _refresh(self) -> None:
        s = self.session
        for edit, value in ((self.start_edit, s.start), (self.end_edit, s.end)):
            if not edit.isModified() and not edit.property("invalid"):
                edit.setText(format_time(value))
        if not self.output_edit.isModified():
            self.output_edit.setText(str(s.output) if s.output else "")
        index = self.mode_combo.findData(s.mode)
        if index != self.mode_combo.currentIndex():
            self.mode_combo.setCurrentIndex(index)

        if s.source is not None:
            self.source_label.setText(s.source.name)
            self.source_label.setToolTip(str(s.source))
            self.media_info_label.setText(self._media_summary())
            self.length_label.setText(
                self.tr("Length: {length}").format(length=format_time(max(0.0, s.end - s.start)))
            )
            self._on_player_position(self.player.position)
        self.effective_start_label.setText(self._effective_start_text())
        self._refresh_actions()

    def _effective_start_text(self) -> str:
        effective = self.timeline.effective_start()
        if effective is None or self.session.start - effective < 0.001:
            return ""
        return self.tr("Fast cut starts at {time} (keyframe)").format(time=format_time(effective))

    def _media_summary(self) -> str:
        media = self.session.media
        if media is None:
            return ""
        parts: list[str] = []
        if (video := media.video) is not None:
            if video.width and video.height:
                parts.append(f"{video.width}×{video.height}")  # noqa: RUF001
            parts.append(video.codec)
            if video.fps:
                parts.append(f"{video.fps:.3g} fps")
        parts.append(format_time(media.duration))
        return " · ".join(parts)

    def _blocking_reason(self) -> str | None:
        if self.tools is None:
            return self.tr("FFmpeg was not found.")
        if self._probing:
            return self.tr("Reading the video…")
        if any(e.property("invalid") for e in (self.start_edit, self.end_edit)):
            return self.tr("Fix the highlighted time.")
        problems = self.session.problems()
        return self._problem_text(problems[0]) if problems else None

    def _problem_text(self, problem: Problem) -> str:
        return {
            Problem.NO_SOURCE: self.tr("Open a video first."),
            Problem.EMPTY_RANGE: self.tr("The end must be after the start."),
            Problem.NO_OUTPUT: self.tr("Choose where to save the clip."),
            Problem.OUTPUT_IS_FOLDER: self.tr(
                "The output is a folder. Add a file name, such as clip.mp4."
            ),
            Problem.OUTPUT_HAS_NO_EXTENSION: self.tr(
                "Add a file extension to the output, such as .mp4."
            ),
            Problem.OUTPUT_IS_SOURCE: self.tr("The clip can't overwrite the source video."),
        }[problem]

    def _refresh_actions(self) -> None:
        running = self.runner.is_running()
        loaded = self.session.source is not None
        reason = self._blocking_reason()
        self.cut_button.setEnabled(not running and reason is None)
        self.cut_button.setToolTip(reason or self._hint(self.tr("Cut the clip"), self.cut_action))
        self.cancel_button.setEnabled(running)
        self.open_button.setEnabled(not running)
        self.open_action.setEnabled(not running)
        self.settings_action.setEnabled(not running)  # a restart must not interrupt a cut
        for widget in (self.output_edit, self.save_as_button, self.mode_combo):
            widget.setEnabled(loaded and not running)
        self.snap_check.setEnabled(not running and self.timeline.effective_start() is not None)
        for widget in (
            self.start_edit,
            self.end_edit,
            *self.set_buttons,
            self.back_button,
            self.play_button,
            self.forward_button,
            self.timeline,
        ):
            widget.setEnabled(loaded and not running)
        show_problem = loaded and not running and reason is not None and self.tools is not None
        self.problem_label.setText((reason or "") if show_problem else "")
