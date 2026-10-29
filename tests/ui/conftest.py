from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtTest import QTest

from tests.support.fakes import (
    FakeDialogs,
    FakeKeyframer,
    FakePlayer,
    FakeProber,
    FakeRunner,
    FakeThumbnails,
)


@dataclass
class Harness:
    """A MainWindow wired to fakes, plus everything a test needs to drive it."""

    window: Any
    session: Any
    player: FakePlayer
    runner: FakeRunner
    prober: FakeProber
    dialogs: FakeDialogs
    keyframer: FakeKeyframer
    thumbnails: FakeThumbnails
    tmp: Path
    session_mod: Any = field(repr=False)
    qtbot: Any = field(default=None, repr=False)

    def settle(self) -> None:
        """Wait until every automatic probe answer has been delivered."""
        self.qtbot.waitUntil(lambda: not self.prober.answering)

    def child(self, name: str):
        from PySide6.QtWidgets import QWidget

        widget = self.window.findChild(QWidget, name)
        assert widget is not None, f"MainWindow has no child named {name!r}"
        return widget

    def media(self, duration: float = 100.0, keyframes=None):
        m = self.session_mod
        return m.MediaInfo(
            duration=duration,
            container="mov,mp4,m4a,3gp,3g2,mj2",
            streams=(m.StreamInfo(kind="video", codec="h264", width=320, height=240, fps=25.0),),
            keyframes=keyframes,
        )

    def make_source(self, name: str = "film wakacyjny.mp4") -> Path:
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x00" * 16)
        return path

    def load(
        self, duration: float = 100.0, name: str = "film wakacyjny.mp4", keyframes=None
    ) -> Path:
        """Open a file through the window and wait for the probe's answer."""
        path = self.make_source(name)
        self.prober.auto = self.media(duration, keyframes)
        self.window.open_file(path)
        self.settle()
        return path


@pytest.fixture
def harness(qtbot, tmp_path: Path):
    from tests.support.phase import require

    main_window = require("clipper.ui.main_window", phase=2)
    session_mod = require("clipper.core.session", phase=2)
    locate = require("clipper.core.ffmpeg.locate", phase=2)

    built: list[Harness] = []

    def build(tools_found: bool = True) -> Harness:
        session = session_mod.Session()
        player, runner, prober, dialogs = FakePlayer(), FakeRunner(), FakeProber(), FakeDialogs()
        keyframer, thumbnails = FakeKeyframer(), FakeThumbnails()
        tools = (
            locate.FfmpegTools(tmp_path / "bin" / "ffmpeg", tmp_path / "bin" / "ffprobe")
            if tools_found
            else None
        )
        window = main_window.MainWindow(
            session=session,
            player=player,
            runner=runner,
            prober=prober,
            dialogs=dialogs,
            tools=tools,
            keyframer=keyframer,
            thumbnails=thumbnails,
        )
        qtbot.addWidget(window)
        window.resize(1000, 700)
        window.show()
        qtbot.waitExposed(window)
        # Shortcuts and focus-out commits only work in the active window.
        window.activateWindow()
        assert QTest.qWaitForWindowActive(window, 5_000), "MainWindow never became active"
        h = Harness(
            window,
            session,
            player,
            runner,
            prober,
            dialogs,
            keyframer,
            thumbnails,
            tmp_path,
            session_mod,
            qtbot=qtbot,
        )
        built.append(h)
        return h

    yield build
    for h in built:  # deliver answers still scheduled while the window is alive
        h.settle()
