from __future__ import annotations

import logging

import pytest

from tests.support.phase import require

logs = require("clipper.platform.logs", phase=2)


class Recorder:
    """A fake dialog that records (message, details)."""

    def __init__(self) -> None:
        self.shown: list[tuple[str, str]] = []

    def __call__(self, message: str, details: str) -> None:
        self.shown.append((message, details))


def raise_and_report(reporter, error: BaseException) -> None:
    try:
        raise error
    except BaseException as exc:  # feed the hook the way sys.excepthook would be called
        reporter(type(exc), exc, exc.__traceback__)


@pytest.mark.req("N4")
def test_reporter_logs_and_shows(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.ERROR)
    show = Recorder()
    reporter = logs.ErrorReporter(show)
    raise_and_report(reporter, ValueError("boom"))
    assert [message for message, _ in show.shown] == ["boom"]
    assert "ValueError: boom" in show.shown[0][1]
    assert "ValueError: boom" in caplog.text


@pytest.mark.req("N4")
def test_exceptions_during_the_dialog_are_not_stacked(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.ERROR)
    shown: list[str] = []

    def show(message: str, details: str) -> None:
        shown.append(message)
        raise_and_report(reporter, RuntimeError("again"))  # a slot fails in the nested loop

    reporter = logs.ErrorReporter(show)
    raise_and_report(reporter, ValueError("boom"))
    assert shown == ["boom"]
    assert reporter.suppressed == 1
    assert "ValueError: boom" in caplog.text
    assert "RuntimeError: again" in caplog.text


@pytest.mark.req("N4")
def test_reporter_shows_again_after_the_dialog_closes() -> None:
    show = Recorder()
    reporter = logs.ErrorReporter(show)
    raise_and_report(reporter, ValueError("one"))
    raise_and_report(reporter, ValueError("two"))
    assert [message for message, _ in show.shown] == ["one", "two"]
    assert reporter.suppressed == 0


@pytest.mark.req("N4")
def test_a_failing_dialog_does_not_disable_later_ones() -> None:
    calls: list[str] = []

    def show(message: str, details: str) -> None:
        calls.append(message)
        if len(calls) == 1:
            raise RuntimeError("the dialog itself failed")

    reporter = logs.ErrorReporter(show)
    with pytest.raises(RuntimeError):
        raise_and_report(reporter, ValueError("one"))
    raise_and_report(reporter, ValueError("two"))
    assert calls == ["one", "two"]


@pytest.mark.req("N4")
def test_empty_message_falls_back_to_the_type_name() -> None:
    show = Recorder()
    raise_and_report(logs.ErrorReporter(show), KeyError())
    assert show.shown[0][0] == "KeyError"
