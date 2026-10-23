from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.support import media
from tests.support.phase import require

require("clipper.main", phase=1)

pytestmark = [pytest.mark.ffmpeg]
SRC = Path(__file__).resolve().parents[2] / "src"


@pytest.mark.req("F24", "F14")
def test_self_test_passes_with_working_ffmpeg(tools: media.Tools, tmp_path: Path) -> None:
    env = {
        **os.environ,
        "CLIPPER_FFMPEG_DIR": str(tools.directory),
        "PYTHONPATH": os.pathsep.join([str(SRC), os.environ.get("PYTHONPATH", "")]),
        "QT_QPA_PLATFORM": "offscreen",
    }
    proc = subprocess.run(
        [sys.executable, "-m", "clipper", "--self-test"],
        capture_output=True, env=env, cwd=tmp_path, timeout=180, stdin=subprocess.DEVNULL,
    )  # fmt: skip
    output = proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")
    assert proc.returncode == 0, output
    assert list(tmp_path.iterdir()) == []  # self-test cleans up after itself
