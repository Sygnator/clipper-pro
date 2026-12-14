"""The main window: composes the views and turns user actions into Session changes.

It owns no media or process logic. Everything slow or modal is injected (player,
runner, prober, dialogs), which is what lets the UI tests drive it with fakes.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Protocol

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QTimer, Signal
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
    QSplitter,
    QStackedWidget,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from clipper import APP_NAME
from clipper.core.ffmpeg.jobs import (
    CutJob,
    QueueIssue,
    QueuePlan,
    QueueProblem,
    plan_cut,
    plan_queue,
)
from clipper.core.ffmpeg.locate import FfmpegTools
from clipper.core.ffmpeg.readiness import (
    DoesNotRun,
    NotFound,
    Readiness,
    Ready,
    Unsupported,
    usable_tools,
)
from clipper.core.ffmpeg.runner import CutResult, CutStatus
from clipper.core.opening import (
    Failed,
    Keyframer,
    Loaded,
    OpenEvent,
    Prober,
    Reading,
    SourceOpener,
)
from clipper.core.queue import QueuedCutState
from clipper.core.queue_run import QueueRun
from clipper.core.session import CutMode, Problem, Session, is_same_file
from clipper.core.timecode import format_time
from clipper.platform.trash import move_to_trash
from clipper.player.base import Player, SignalAttr
from clipper.ui.queue_panel import QueuePanel
from clipper.ui.range_editor import RangeEditor
from clipper.ui.shortcuts_dialog import Section, ShortcutsDialog
from clipper.ui.theme import ThemeTokens, tokens_for
from clipper.ui.timeline import ThumbnailSource, TimelineWidget, WaveformSource
from clipper.ui.update_notice import UpdateNotice

log = logging.getLogger(__name__)

PROGRESS_STEPS = 1000
# A killed keyframe or thumbnail job can hold the source for a moment after it is released.
TRASH_ATTEMPTS = 10
TRASH_RETRY_MS = 300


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
#updateNotice {{ background: palette(alternate-base); border: 1px solid palette(mid);
                border-radius: 4px; }}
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

    def confirm_overwrite_all(self, paths: Sequence[Path]) -> bool: ...

    def confirm_discard_queue(self, count: int) -> bool: ...

    def choose_folder(self, suggested: Path) -> Path | None: ...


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
    update_check_requested = Signal()
    show_in_folder_requested = Signal(object)  # (path: Path) the saved clip
    queue_subfolder_changed = Signal(bool)  # main.py remembers the checkbox
    queue_on_timeline_changed = Signal(bool)  # main.py remembers the menu choice

    def __init__(
        self,
        *,
        session: Session,
        player: Player,
        runner: Runner,
        prober: Prober,
        dialogs: Dialogs,
        ffmpeg: Readiness,
        keyframer: Keyframer | None = None,
        thumbnails: ThumbnailSource | None = None,
        waveform: WaveformSource | None = None,
        trash: Callable[[Path], bool] = move_to_trash,
        trash_source: bool = False,
        queue_subfolder: bool = False,
        queue_on_timeline: bool = True,
    ) -> None:
        super().__init__()
        self.session = session
        self.player = player
        self.runner = runner
        self.opener = SourceOpener(session, prober, keyframer, report=self._on_open_event)
        self.dialogs = dialogs
        self.ffmpeg = ffmpeg
        self.thumbnails = thumbnails
        self.waveform = waveform
        self._close_when_idle = False
        self._running_mode: CutMode | None = None
        self._saved_output: Path | None = None
        self._trash = trash
        self._trash_source_default = trash_source
        self._trash_after = False
        self._running_source: Path | None = None
        self._trash_ticket = 0
        self._shortcuts_dialog: ShortcutsDialog | None = None
        self._queue_subfolder_default = queue_subfolder
        self._queue_on_timeline_default = queue_on_timeline
        self._queue_run: QueueRun | None = None
        self._editing: int | None = None  # the Queued cut whose Range is loaded in the editor
        self._draft: tuple[float, float] | None = None  # the Range to give back afterwards
        self._panel_choice: bool | None = None  # None: the panel shows itself while it has cuts
        self._had_queued_cuts = False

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
        self.banner.setText(self._ffmpeg_problem())
        self.banner.setVisible(self.tools is None)
        root.addWidget(self.banner)
        self.update_notice = UpdateNotice()  # shown by clipper.ui.updates.UpdateChecker
        root.addWidget(self.update_notice)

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
        self.queue_panel = QueuePanel(self.session)
        self.queue_panel.set_add_key(keys(self.add_to_queue_action))
        self.queue_panel.set_subfolder_checked(self._queue_subfolder_default)
        self.queue_panel.subfolder_toggled.connect(self.queue_subfolder_changed)
        self.queue_panel.selected.connect(self._on_queue_selected)
        self.queue_panel.edit_requested.connect(self.edit_queued_cut)
        self.queue_panel.rename_requested.connect(self._rename_queued_cut)
        self.queue_panel.remove_requested.connect(self._remove_queued_cut)
        self.queue_panel.show_requested.connect(self.show_in_folder_requested)
        self.queue_panel.folder_requested.connect(self._choose_queue_folder)
        self.queue_panel.cut_all_requested.connect(self.start_queue)
        self.queue_panel.setMinimumWidth(220)
        self.queue_panel.hide()
        self.preview_splitter = named(QSplitter(Qt.Orientation.Horizontal), "previewSplitter")
        self.preview_splitter.setChildrenCollapsible(False)
        self.preview_splitter.addWidget(self.preview)
        self.preview_splitter.addWidget(self.queue_panel)
        self.preview_splitter.setStretchFactor(0, 1)
        self.preview_splitter.setStretchFactor(1, 0)
        self.preview_splitter.setSizes([720, 280])
        root.addWidget(self.preview_splitter, 1)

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

        self.timeline = TimelineWidget(
            self.session, self.player, thumbnails=self.thumbnails, waveform=self.waveform
        )
        self.timeline.set_show_queue(self._queue_on_timeline_default)
        self.timeline.queued_cut_clicked.connect(self._on_queue_selected)
        root.addWidget(self.timeline)

        # --- range
        range_grid = QGridLayout()
        self.range_editor = RangeEditor(self.session, self)
        self.range_editor.validity_changed.connect(self._refresh_actions)
        set_start = named(
            QPushButton(self._hint(self.tr("Set to playhead"), self.set_start_action)),
            "setStartButton",
        )
        set_start.clicked.connect(self.set_start_action.trigger)
        set_end = named(
            QPushButton(self._hint(self.tr("Set to playhead"), self.set_end_action)),
            "setEndButton",
        )
        set_end.clicked.connect(self.set_end_action.trigger)
        self.length_label = named(QLabel(), "lengthLabel")
        self.effective_start_label = named(QLabel(), "effectiveStartLabel")
        self.effective_start_label.setToolTip(
            self.tr(
                "A lossless copy can only start at a keyframe, so the clip will begin "
                "a little before the start point. Use Accurate mode to start exactly."
            )
        )
        range_grid.addWidget(QLabel(self.tr("Start:")), 0, 0)
        range_grid.addWidget(self.range_editor.start_edit, 0, 1)
        range_grid.addWidget(set_start, 0, 2)
        range_grid.addWidget(QLabel(self.tr("End:")), 0, 3)
        range_grid.addWidget(self.range_editor.end_edit, 0, 4)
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
        self.add_to_queue_button = named(QPushButton(self.tr("Add to queue")), "addToQueueButton")
        self.add_to_queue_button.setToolTip(
            self._hint(self.tr("Add the range to the clip queue"), self.add_to_queue_action)
        )
        self.add_to_queue_button.clicked.connect(self.add_to_queue)
        self.cancel_edit_button = named(QPushButton(self.tr("Cancel edit")), "cancelEditButton")
        self.cancel_edit_button.clicked.connect(self._end_edit)
        self.cancel_edit_button.hide()
        self.cut_button = named(QPushButton(self.tr("Cut")), "cutButton")
        self.cut_button.setDefault(True)
        self.cut_button.clicked.connect(self.start_cut)
        self.cancel_button = named(QPushButton(self.tr("Cancel")), "cancelButton")
        self.cancel_button.clicked.connect(self._cancel)
        self.trash_check = named(QCheckBox(self._trash_text()), "trashSourceCheck")
        self.trash_check.setToolTip(self._trash_tooltip())
        self.trash_check.setChecked(self._trash_source_default)
        run_row.addWidget(self.progress, 1)
        run_row.addWidget(self.trash_check)
        run_row.addWidget(self.cancel_edit_button)
        run_row.addWidget(self.add_to_queue_button)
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
        self.close_action = action(
            self.tr("&Close video"), "closeAction", self.close_file, "Ctrl+W"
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
            lambda: self._set_at_playhead(self.range_editor.set_start),
            "I",
        )
        self.set_end_action = action(
            self.tr("Set the &end at the playhead"),
            "setEndAction",
            lambda: self._set_at_playhead(self.range_editor.set_end),
            "O",
        )
        # Ctrl+Enter comes first, so it's the one menus show; Ctrl+Return is the main Enter key.
        self.cut_action = action(
            self.tr("&Cut"), "cutAction", self.start_cut, "Ctrl+Enter", "Ctrl+Return"
        )
        cancel_action = action(self.tr("C&ancel the cut"), "cancelAction", self._cancel, "Esc")
        self.add_to_queue_action = action(
            self.tr("&Add to queue"), "addToQueueAction", self.add_to_queue, "Q"
        )
        self.rename_queued_action = action(
            self.tr("&Rename queued clip"), "renameQueuedAction", self._rename_selected, "F2"
        )
        self.remove_queued_action = action(
            self.tr("Re&move queued clip"),
            "removeQueuedAction",
            self._remove_selected,
            QKeySequence.StandardKey.Delete,
        )
        self.toggle_queue_action = action(
            self.tr("Show clip &queue"), "toggleQueueAction", self._toggle_queue, "Ctrl+L"
        )
        self.toggle_queue_action.setCheckable(True)
        self.queue_on_timeline_action = action(
            self.tr("Show queued cuts on the &timeline"),
            "queueOnTimelineAction",
            lambda: None,
        )
        self.queue_on_timeline_action.setCheckable(True)
        self.queue_on_timeline_action.setChecked(self._queue_on_timeline_default)
        self.queue_on_timeline_action.toggled.connect(self._on_queue_on_timeline_toggled)
        self.cut_all_action = action(
            self.tr("Cut a&ll"), "cutAllAction", self.start_queue, "Ctrl+Shift+Enter",
            "Ctrl+Shift+Return",
        )  # fmt: skip

        self.shortcuts_action = action(
            self.tr("&Keyboard shortcuts"), "shortcutsAction", self._show_shortcuts, "F1"
        )
        log_action = action(
            self.tr("Open the &log folder"), "logFolderAction", self.log_folder_requested.emit
        )
        check_updates_action = action(
            self.tr("Check for &updates…"), "checkUpdatesAction", self.update_check_requested.emit
        )
        about_action = action(
            self.tr("&About Clipper Pro"), "aboutAction", self.about_requested.emit
        )

        self._menus = (
            menu(
                self.tr("&File"),
                self.open_action,
                self.close_action,
                self.settings_action,
                None,
                quit_action,
            ),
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
                self.add_to_queue_action,
                self.rename_queued_action,
                self.remove_queued_action,
                self.toggle_queue_action,
                self.queue_on_timeline_action,
                None,
                self.cut_action,
                self.cut_all_action,
                cancel_action,
            ),
            menu(
                self.tr("&Help"),
                self.shortcuts_action,
                None,
                log_action,
                check_updates_action,
                about_action,
            ),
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
        if not self._may_discard_queue():
            return
        self._trash_ticket += 1  # pending moves to the trash stop: the old source stays
        self.opener.open(path)

    def close_file(self) -> None:
        """File → Close: release the video and go back to the "no file" state."""
        if self.runner.is_running():
            return
        if not self._may_discard_queue():
            return
        name = self.session.source.name if self.session.source is not None else None
        self._release_source()
        if name is not None:
            self.status.setText(self.tr("Closed {name}.").format(name=name))

    def _release_source(self) -> None:
        """Let go of the file: the player, the probe and the Keyframe scan, then the
        Session (the timeline cancels its thumbnail jobs when the Source goes away)."""
        self._drop_edit()
        self.player.unload()
        self.opener.close()
        self.session.clear()
        self.preview.setCurrentIndex(0)
        self.progress.setValue(0)
        self._refresh()

    def set_trash_source(self, checked: bool) -> None:
        """Settings changed the default: tick or untick the box next to Cut."""
        self.trash_check.setChecked(checked)

    def _trash_text(self) -> str:
        """Short, because the box sits next to Cut; its tooltip explains."""
        if sys.platform == "win32":
            return self.tr("Source to Recycle Bin")
        return self.tr("Source to trash")

    def _trash_tooltip(self) -> str:
        if sys.platform == "win32":
            return self.tr(
                "After a successful cut, the source video goes to the Recycle Bin, "
                "where you can restore it. The clip is kept."
            )
        return self.tr(
            "After a successful cut, the source video goes to the trash, "
            "where you can restore it. The clip is kept."
        )

    def _trashed_text(self) -> str:
        if sys.platform == "win32":
            return self.tr("The source was moved to the Recycle Bin.")
        return self.tr("The source was moved to the trash.")

    def _not_trashed_text(self) -> str:
        if sys.platform == "win32":
            return self.tr("The source could not be moved to the Recycle Bin.")
        return self.tr("The source could not be moved to the trash.")

    def _not_trashed_details(self, source: Path) -> str:
        if sys.platform == "win32":
            text = self.tr(
                "The clip was saved, but “{name}” could not be moved to the Recycle Bin. "
                "It was left where it was."
            )
        else:
            text = self.tr(
                "The clip was saved, but “{name}” could not be moved to the trash. "
                "It was left where it was."
            )
        return text.format(name=source.name)

    def _move_to_trash(self, source: Path, saved: str, ticket: int, attempts: int) -> None:
        """``saved`` is the status text that says what was written; the outcome is added to it."""
        if ticket != self._trash_ticket:  # another file was opened meanwhile: keep the source
            return
        if self._trash(source):
            self.status.setText(f"{saved}. {self._trashed_text()}")
            return
        if attempts > 1:
            QTimer.singleShot(  # pyright: ignore[reportUnknownMemberType]
                TRASH_RETRY_MS, lambda: self._move_to_trash(source, saved, ticket, attempts - 1)
            )
            return
        self.status.setText(f"{saved}. {self._not_trashed_text()}")
        self.dialogs.error(
            self.tr("Source not moved"), self._not_trashed_details(source), str(source)
        )

    def _on_open_event(self, event: OpenEvent) -> None:
        match event:
            case Reading(path):
                self.status.setText(self.tr("Reading {name}…").format(name=path.name))
            case Loaded(path):
                self._drop_edit()
                self._set_saved_output(None)
                self.player.load(path)
                self.preview.setCurrentIndex(1)
                self.status.setText(self.tr("Loaded {name}.").format(name=path.name))
            case Failed(path, error):
                self.status.setText(self.tr("Could not read {name}.").format(name=path.name))
                self.dialogs.error(
                    self.tr("Cannot open the video"),
                    self.tr(
                        "FFprobe could not read “{name}”. It may be damaged or not a video."
                    ).format(name=path.name),
                    error.stderr or str(error),
                )
        self._refresh()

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

    @property
    def tools(self) -> FfmpegTools | None:
        """The FFmpeg pair to cut with; None when FFmpeg can't be used."""
        return usable_tools(self.ffmpeg)

    def _ffmpeg_problem(self) -> str:
        """Why FFmpeg can't be used, for the banner; empty when it can."""
        match self.ffmpeg:
            case Ready():
                return ""
            case Unsupported(ffmpeg=path) as unsupported:
                return self.tr(
                    "FFmpeg at {path} is version {version}, but Clipper Pro needs 6.0 or "
                    "newer, so cutting is disabled. Put a newer ffmpeg and ffprobe in the "
                    "“ffmpeg” folder next to the app, or set CLIPPER_FFMPEG_DIR."
                ).format(path=path, version=unsupported.version_text)
            case DoesNotRun(ffmpeg=path):
                return self.tr(
                    "FFmpeg at {path} does not run, so cutting is disabled. Put a working "
                    "ffmpeg and ffprobe in the “ffmpeg” folder next to the app, or set "
                    "CLIPPER_FFMPEG_DIR."
                ).format(path=path)
            case NotFound(searched=searched):
                text = self.tr(
                    "FFmpeg was not found, so cutting is disabled. Put ffmpeg and ffprobe in "
                    "the “ffmpeg” folder next to the app, or set CLIPPER_FFMPEG_DIR."
                )
                if searched:
                    places = ", ".join(searched)
                    text += "\n" + self.tr("Looked in: {places}").format(places=places)
                return text

    # ================================================================== editing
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

    def _set_at_playhead(self, set_bound: Callable[[float], None]) -> None:
        if self.session.source is None or self.runner.is_running():
            return
        set_bound(self.player.position)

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
        if self.runner.is_running() or self.tools is None or self.opener.reading:
            return
        if self.session.source is None:
            return
        # Both fields go into the Session together (A3); one that doesn't parse stops the cut (A4).
        if not self.range_editor.commit():
            self.status.setText(self.tr("Fix the highlighted time before cutting."))
            return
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
        self._running_source = self.session.source
        self._trash_after = self.trash_check.isChecked()
        self._set_saved_output(None)
        self.runner.start(job)
        self._refresh_actions()

    def _cancel(self) -> None:
        if self.runner.is_running():
            self.status.setText(self.tr("Cancelling…"))
            self.runner.cancel()
        elif not self.queue_panel.cancel_rename() and self._editing is not None:
            self._end_edit()

    def _on_progress(self, fraction: float) -> None:
        run = self._queue_run
        if run is not None:
            self.progress.setValue(round(run.overall(fraction) * PROGRESS_STEPS))
            self.queue_panel.set_progress(run.current[0], fraction)
            self.status.setText(self._clip_progress_text(run, fraction))
            return
        self.progress.setValue(round(fraction * PROGRESS_STEPS))
        self.status.setText(self.tr("Cutting… {percent}%").format(percent=round(fraction * 100)))

    def _clip_progress_text(self, run: QueueRun, fraction: float) -> str:
        return self.tr("Clip {index} of {total} · {percent}%").format(
            index=run.index + 1, total=run.total, percent=round(fraction * 100)
        )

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
        if self._queue_run is not None:
            self._on_queued_cut_finished(self._queue_run, result)
            return
        if result.status is CutStatus.SUCCEEDED:
            self.progress.setValue(PROGRESS_STEPS)
            self.status.setText(self.tr("Saved {path}").format(path=result.output))
            self._set_saved_output(result.output)
            QApplication.alert(self)  # flashes the taskbar button only if the window isn't active
            source = self._running_source
            output = result.output
            if (
                self._trash_after
                and source is not None
                and output is not None
                and output.is_file()
                and not is_same_file(output, source)
            ):
                self._release_source()
                self._trash_ticket += 1
                saved = self.tr("Saved {path}").format(path=output)
                self._move_to_trash(source, saved, self._trash_ticket, TRASH_ATTEMPTS)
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

    # ================================================================== cut queue
    def _on_queue_selected(self, number: int) -> None:
        if self._queue_run is not None:
            return
        if self._editing is not None and self._editing != number:
            self._end_edit()
        try:
            cut = self.session.queue.get(number)
        except KeyError:
            return
        self.queue_panel.select(number)
        self.timeline.set_selected_queued_cut(number)
        self._seek_to(cut.start)
        self._refresh_actions()

    def add_to_queue(self) -> None:
        if self._queue_run is not None or self.runner.is_running():
            return
        if self.session.source is None:
            return
        if not self.range_editor.commit():
            self.status.setText(self.tr("Fix the highlighted time before adding it."))
            return
        if self._editing is not None:
            self._update_queued_cut(self._editing)
            return
        self._commit_output()
        if Problem.EMPTY_RANGE in self.session.problems():
            self.status.setText(self._problem_text(Problem.EMPTY_RANGE))
            return
        number = self.session.add_queued_cut()
        if self._panel_choice is False:
            self._panel_choice = None
        self.queue_panel.select(number)
        self.timeline.set_selected_queued_cut(number)
        self.status.setText(
            self.tr("Added clip {number} to the queue.").format(number=f"{number:02d}")
        )
        self._refresh()

    def _update_queued_cut(self, number: int) -> None:
        try:
            self.session.set_queued_cut_range(number, self.session.start, self.session.end)
        except ValueError:
            self.status.setText(self._problem_text(Problem.EMPTY_RANGE))
            return
        self._end_edit()
        self.status.setText(self.tr("Updated clip {number}.").format(number=f"{number:02d}"))

    def edit_queued_cut(self, number: int) -> None:
        """Load a Queued cut's Range into the editor; the Range it had goes to ``_draft``."""
        if self._queue_run is not None or self.runner.is_running() or self._editing == number:
            return
        try:
            cut = self.session.queue.get(number)
        except KeyError:
            return
        if self._editing is not None:
            self._end_edit()
        if not self.range_editor.commit():
            self.status.setText(self.tr("Fix the highlighted time before editing a clip."))
            return
        self._draft = (self.session.start, self.session.end)
        self.session.set_range(cut.start, cut.end)
        self._seek_to(cut.start)
        self._editing = number
        self.queue_panel.set_editing(number)
        self.queue_panel.select(number)
        self.timeline.set_selected_queued_cut(number)
        self._show_edit_state()
        self._refresh_actions()

    def _end_edit(self) -> None:
        """Leave the edit without saving, and give the editor back its Range."""
        draft = self._draft
        self._drop_edit()
        if draft is not None:
            self.session.set_range(*draft)

    def _drop_edit(self) -> None:
        """Forget the edit as it is (the Session was reloaded or cleared, or it is over)."""
        self._editing = None
        self._draft = None
        self.queue_panel.set_editing(None)
        self._show_edit_state()

    def _show_edit_state(self) -> None:
        editing = self._editing
        self.cancel_edit_button.setVisible(editing is not None)
        if editing is None:
            self.add_to_queue_button.setText(self.tr("Add to queue"))
        else:
            self.add_to_queue_button.setText(
                self.tr("Update clip {number}").format(number=f"{editing:02d}")
            )

    def _rename_queued_cut(self, number: int, stem: str) -> None:
        try:
            self.session.rename_queued_cut(number, stem)
        except ValueError:
            self.status.setText(self.tr("That name can't be used for a file."))
            self.queue_panel.start_rename(number)

    def _rename_selected(self) -> None:
        number = self.queue_panel.selected_number()
        if number is not None and self._queue_run is None and not self.runner.is_running():
            self.queue_panel.start_rename(number)

    def _remove_selected(self) -> None:
        number = self.queue_panel.selected_number()
        if number is not None:
            self._remove_queued_cut(number)

    def _remove_queued_cut(self, number: int) -> None:
        if self._queue_run is not None or self.runner.is_running():
            return
        if self._editing == number:
            self._end_edit()
        try:
            self.session.remove_queued_cut(number)
        except KeyError:
            return
        self._refresh()

    def _choose_queue_folder(self) -> None:
        suggested = self.session.queue_folder
        if suggested is None or self._queue_run is not None:
            return
        if (folder := self.dialogs.choose_folder(suggested)) is not None:
            self.session.set_queue_folder(folder)

    def _toggle_queue(self) -> None:
        self._panel_choice = not self._panel_visible()
        self._refresh()

    def _panel_visible(self) -> bool:
        if self._panel_choice is not None:
            return self._panel_choice
        return bool(self.session.queue.cuts)

    def _on_queue_on_timeline_toggled(self, shown: bool) -> None:
        self.timeline.set_show_queue(shown)
        self.queue_on_timeline_changed.emit(shown)

    def _may_discard_queue(self) -> bool:
        """Ask before leaving a Source whose queue still has cuts to do."""
        count = len(self.session.queue.pending())
        return count == 0 or self.dialogs.confirm_discard_queue(count)

    def start_queue(self) -> None:
        """Cut all: run every pending Queued cut one after another through the runner."""
        if self.runner.is_running() or self._queue_run is not None:
            return
        if self.tools is None or self.opener.reading:
            return
        if self.session.source is None or self._editing is not None:
            return
        self._commit_output()  # the queue's folder may follow the Output field
        plan = plan_queue(self.session, self.tools.ffmpeg, self.queue_panel.subfolder())
        if not isinstance(plan, QueuePlan):
            self._report_queue_issues(plan)
            return
        existing = [job.final_output for _, job in plan.jobs if job.final_output.exists()]
        if existing and not self.dialogs.confirm_overwrite_all(existing):
            return
        self.player.pause()
        self.progress.setValue(0)
        run = QueueRun(plan.jobs)
        self._queue_run = run
        self._running_mode = self.session.mode
        self._running_source = self.session.source
        self._trash_after = self.trash_check.isChecked()  # decided now, as for a single cut
        self._set_saved_output(None)
        self.status.setText(self._clip_progress_text(run, 0.0))
        self.queue_panel.set_running(True)
        self.runner.start(run.current[1])
        self._refresh_actions()

    def _report_queue_issues(self, issues: list[QueueIssue]) -> None:
        self.status.setText(self._queue_problem_text(issues[0].problem))
        self.queue_panel.mark_problems({i.number for i in issues if i.number is not None})

    def _queue_problem_text(self, problem: QueueProblem) -> str:
        return {
            QueueProblem.NOTHING_TO_CUT: self.tr("Every queued clip has been cut."),
            QueueProblem.BAD_SUBFOLDER_NAME: self.tr(
                "The new folder's name can't be used. Change it."
            ),
            QueueProblem.FOLDER_IS_FILE: self.tr(
                "The clip folder is a file. Choose another folder."
            ),
            QueueProblem.DUPLICATE_NAME: self.tr(
                "Two queued clips have the same file name. Rename one of them."
            ),
            QueueProblem.OUTPUT_IS_SOURCE: self.tr(
                "A queued clip would overwrite the source video. Rename it."
            ),
        }[problem]

    def _on_queued_cut_finished(self, run: QueueRun, result: CutResult) -> None:
        number, _ = run.current
        if result.status is CutStatus.CANCELLED:
            following = run.record(None, cancelled=True)  # the cut stays pending
        elif result.status is CutStatus.SUCCEEDED and result.output is not None:
            self.session.mark_queued_cut(number, QueuedCutState.DONE, saved=result.output)
            following = run.record(result.output)
        else:
            self.session.mark_queued_cut(number, QueuedCutState.FAILED, error=result.stderr_tail)
            following = run.record(None)
        if following is not None:
            self.progress.setValue(round(run.overall(0.0) * PROGRESS_STEPS))
            self.queue_panel.set_progress(following[0], 0.0)
            self.status.setText(self._clip_progress_text(run, 0.0))
            self.runner.start(following[1])
            return
        self._finish_queue_run(run)

    def _finish_queue_run(self, run: QueueRun) -> None:
        summary = run.summary()
        self._queue_run = None
        self.queue_panel.set_running(False)
        self.queue_panel.set_progress(None, 0.0)
        self.progress.setValue(PROGRESS_STEPS if summary.saved else 0)
        counts = {"saved": len(summary.saved), "total": summary.total}
        if summary.cancelled:
            text = self.tr("Cancelled. Saved clips: {saved} of {total}.").format(**counts)
        elif summary.failed:
            text = self.tr(
                "Saved clips: {saved} of {total}. Failed: {failed}; "
                "point at them in the list for details."
            ).format(**counts, failed=", ".join(f"{n:02d}" for n in summary.failed))
        else:
            text = self.tr("Saved clips: {saved} of {total}, in {folder}.").format(
                **counts, folder=summary.saved[0].parent
            )
        self.status.setText(text)
        self._set_saved_output(summary.saved[0] if summary.saved else None)
        QApplication.alert(self)  # flashes the taskbar button only if the window isn't active
        source = self._running_source
        if (
            self._trash_after
            and summary.all_saved
            and source is not None
            and all(p.is_file() and not is_same_file(p, source) for p in summary.saved)
        ):
            self._release_source()
            self._trash_ticket += 1
            self._move_to_trash(source, text, self._trash_ticket, TRASH_ATTEMPTS)
        self._refresh()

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
            # After "stop the cut and close" the user has already agreed to leave the queue.
            if not self._close_when_idle and not self._may_discard_queue():
                event.ignore()
                return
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
        else:
            self.source_label.setText(self.tr("No video loaded"))
            self.source_label.setToolTip("")
            self.media_info_label.setText("")
            self.length_label.setText("")
            self.position_label.setText("")
        self.effective_start_label.setText(self._effective_start_text())
        self._refresh_queue_views()
        self._refresh_actions()

    def _refresh_queue_views(self) -> None:
        has_cuts = bool(self.session.queue.cuts)
        if self._had_queued_cuts and not has_cuts:
            self._panel_choice = None  # the panel goes back to showing itself on the next Add
        self._had_queued_cuts = has_cuts
        visible = self._panel_visible()
        self.queue_panel.setVisible(visible)
        with QSignalBlocker(self.toggle_queue_action):
            self.toggle_queue_action.setChecked(visible)
        selected = self.queue_panel.selected_number()
        self.timeline.set_selected_queued_cut(selected)

    def _effective_start_text(self) -> str:
        lead = self.session.keyframe_lead
        if not lead:
            return ""
        effective = format_time(self.session.start - lead)
        return self.tr("Fast cut starts at {time} (keyframe)").format(time=effective)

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
            return self.tr("Cutting needs a working FFmpeg.")
        if self.opener.reading:
            return self.tr("Reading the video…")
        if not self.range_editor.is_valid():
            return self.tr("Fix the highlighted time.")
        problems = self.session.problems()
        return self._problem_text(problems[0]) if problems else None

    def _cut_all_reason(self) -> str | None:
        """Why Cut all can't start, or None. Like Cut, but the draft Output doesn't matter."""
        if self.tools is None:
            return self.tr("Cutting needs a working FFmpeg.")
        if self.opener.reading:
            return self.tr("Reading the video…")
        if self.session.source is None:
            return self.tr("Open a video first.")
        if self._editing is not None:
            return self.tr("Finish editing the range first.")
        if not self.range_editor.is_valid():
            return self.tr("Fix the highlighted time.")
        if not self.session.queue.cuts:
            return self.tr("Add a clip to the queue first.")
        if not self.session.queue.pending():
            return self._queue_problem_text(QueueProblem.NOTHING_TO_CUT)
        return None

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
        running = self.runner.is_running() or self._queue_run is not None
        loaded = self.session.source is not None
        reason = self._blocking_reason()
        self.cut_button.setEnabled(not running and reason is None)
        self.cut_button.setToolTip(reason or self._hint(self.tr("Cut the clip"), self.cut_action))
        self.cancel_button.setEnabled(running)
        self.open_button.setEnabled(not running)
        self.open_action.setEnabled(not running)
        self.close_action.setEnabled((loaded or self.opener.reading) and not running)
        self.trash_check.setEnabled(not running)
        self.settings_action.setEnabled(not running)  # a restart must not interrupt a cut
        for widget in (self.output_edit, self.save_as_button, self.mode_combo):
            widget.setEnabled(loaded and not running)
        self.snap_check.setEnabled(not running and self.session.effective_start is not None)
        for widget in (
            self.range_editor.start_edit,
            self.range_editor.end_edit,
            *self.set_buttons,
            self.back_button,
            self.play_button,
            self.forward_button,
            self.timeline,
        ):
            widget.setEnabled(loaded and not running)
        can_add = (
            loaded
            and not running
            and self.range_editor.is_valid()
            and Problem.EMPTY_RANGE not in self.session.problems()
        )
        self.queue_panel.set_running(running)
        self.add_to_queue_button.setEnabled(can_add)
        self.add_to_queue_action.setEnabled(can_add)
        has_selection = self.queue_panel.selected_number() is not None
        self.rename_queued_action.setEnabled(has_selection and not running)
        self.remove_queued_action.setEnabled(has_selection and not running)
        cut_all_reason = self._cut_all_reason()
        cut_all_ok = not running and cut_all_reason is None
        self.cut_all_action.setEnabled(cut_all_ok)
        self.queue_panel.set_cut_all_enabled(
            cut_all_ok,
            cut_all_reason or self._hint(self.tr("Cut all queued clips"), self.cut_all_action),
        )
        show_problem = loaded and not running and reason is not None and self.tools is not None
        self.problem_label.setText((reason or "") if show_problem else "")
