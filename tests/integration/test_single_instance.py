"""Single-instance forwarding. Second launches run as real separate processes, as they do
when Explorer starts the app once per selected file: one thread cannot be both ends of
a Windows named pipe while blocking on it."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from tests.support.phase import require

single = require("clipper.platform.single_instance", phase=4)

SRC = Path(__file__).resolve().parents[2] / "src"
SECOND_LAUNCH = """
import json, sys
from PySide6.QtCore import QCoreApplication
from clipper.platform.single_instance import SingleInstance
app = QCoreApplication([])
instance = SingleInstance(sys.argv[1])
if instance.try_become_primary():
    sys.exit(3)
sys.exit(0 if instance.send_to_primary(json.loads(sys.argv[2])) else 4)
"""


@pytest.fixture
def name() -> str:
    return f"ClipperProTest-{uuid.uuid4().hex[:12]}"


def second_launch(qtbot, name: str, paths: list[str]) -> int:
    """Run a second app instance; keeps this thread's event loop spinning meanwhile."""
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(SRC), os.environ.get("PYTHONPATH", "")]),
    }
    proc = subprocess.Popen([sys.executable, "-c", SECOND_LAUNCH, name, json.dumps(paths)], env=env)
    qtbot.waitUntil(lambda: proc.poll() is not None, timeout=30_000)
    return proc.returncode


@pytest.mark.req("F19")
def test_server_name_is_per_user_and_safe() -> None:
    a, b = single.server_name("jan"), single.server_name("anna")
    assert a != b
    assert a == single.server_name("jan")
    assert a.startswith("ClipperPro-")
    assert all(c.isalnum() or c == "-" for c in a)
    assert "jan" not in a  # hashed, not leaked


@pytest.mark.req("F19")
def test_second_instance_forwards_files_to_the_first(qtbot, name: str) -> None:
    primary = single.SingleInstance(name)
    try:
        assert primary.try_become_primary()
        paths = [r"C:\Filmy\zażółć gęślą jaźń 1.mp4", "/home/jan/wideo z wakacji.mkv"]
        with qtbot.waitSignal(primary.files_received, timeout=30_000) as blocker:
            assert second_launch(qtbot, name, paths) == 0
        assert blocker.args[0] == paths
    finally:
        primary.close()


@pytest.mark.req("F19")
def test_several_launches_reach_one_window(qtbot, name: str) -> None:
    primary = single.SingleInstance(name)
    received: list[list[str]] = []
    primary.files_received.connect(received.append)
    try:
        assert primary.try_become_primary()
        for i in range(3):
            assert second_launch(qtbot, name, [f"file{i}.mp4"]) == 0
        qtbot.waitUntil(lambda: len(received) == 3, timeout=5_000)
        assert sorted(p for batch in received for p in batch) == [
            "file0.mp4",
            "file1.mp4",
            "file2.mp4",
        ]
    finally:
        primary.close()


@pytest.mark.req("F19")
def test_send_without_primary_returns_false(qtbot, name: str) -> None:
    lonely = single.SingleInstance(name)
    try:
        assert not lonely.send_to_primary(["x.mp4"], timeout_ms=500)
    finally:
        lonely.close()


@pytest.mark.req("F19")
def test_next_launch_becomes_primary_after_close(qtbot, name: str) -> None:
    first = single.SingleInstance(name)
    assert first.try_become_primary()
    first.close()
    second = single.SingleInstance(name)
    try:
        assert second.try_become_primary()
    finally:
        second.close()


CLOSING_PRIMARY = """
import sys, time
from PySide6.QtCore import QCoreApplication
from clipper.platform.single_instance import SingleInstance
app = QCoreApplication([])
instance = SingleInstance(sys.argv[1])
assert instance.try_become_primary()
instance._server.close()  # shutting down: no longer listening, the lock not yet released
print("ready", flush=True)
time.sleep(1.5)
"""


@pytest.mark.req("F19")
def test_a_launch_takes_over_from_a_primary_that_is_closing(name: str) -> None:
    """Closing the app and opening a file from Explorer right after must not hang."""
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(SRC), os.environ.get("PYTHONPATH", "")]),
    }
    closing = subprocess.Popen(
        [sys.executable, "-c", CLOSING_PRIMARY, name], env=env, stdout=subprocess.PIPE
    )
    try:
        assert closing.stdout is not None and closing.stdout.readline().strip() == b"ready"
        launch = single.SingleInstance(name)
        try:
            assert not launch.try_become_primary()
            assert not launch.forward_or_become_primary(["x.mp4"], timeout_ms=15_000)
            assert launch.is_primary
        finally:
            launch.close()
    finally:
        closing.wait(timeout=30)


@pytest.mark.req("F19")
def test_a_forwarded_launch_carries_its_start_time(qtbot, name: str) -> None:
    """The window picks the right-clicked file by launch time, not by arrival order."""
    import time

    primary = single.SingleInstance(name)
    try:
        assert primary.try_become_primary()
        before = time.time()
        with qtbot.waitSignal(primary.launch_received, timeout=30_000) as blocker:
            assert second_launch(qtbot, name, ["video3.mp4"]) == 0
        paths, launched_at = blocker.args
        assert paths == ["video3.mp4"]
        assert before - 1 <= launched_at <= time.time()  # the process start, not "now"
    finally:
        primary.close()
