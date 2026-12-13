"""Only the no-side-effect case: a test that moved a real file would fill the Recycle Bin."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

trash = require("clipper.platform.trash", phase=6)


@pytest.mark.phase(6)
@pytest.mark.req("F31")
def test_a_missing_file_is_not_moved(tmp_path: Path) -> None:
    assert trash.move_to_trash(tmp_path / "nope.mp4") is False
