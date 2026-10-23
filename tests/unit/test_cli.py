from __future__ import annotations

import pytest

from tests.support.phase import require

cli = require("clipper.main", phase=4)


@pytest.mark.req("F19")
def test_several_files_on_the_command_line() -> None:
    assert cli.parse_args([]).files == []
    assert cli.parse_args(["a.mp4", "b film.mkv"]).files == ["a.mp4", "b film.mkv"]


@pytest.mark.req("F20")
def test_register_and_unregister_are_exclusive() -> None:
    assert cli.parse_args(["--register-explorer"]).register_explorer
    assert cli.parse_args(["--unregister-explorer"]).unregister_explorer
    with pytest.raises(SystemExit):
        cli.parse_args(["--register-explorer", "--unregister-explorer"])


@pytest.mark.req("F20")
def test_the_python_interpreter_is_never_registered() -> None:
    """From a source tree the exe would be python.exe, which can't open a video."""
    assert cli.main(["--register-explorer"]) == 2
