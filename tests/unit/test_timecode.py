from __future__ import annotations

import random

import pytest

from tests.support.phase import require

timecode = require("clipper.core.timecode", phase=1)
parse_time = timecode.parse_time
format_time = timecode.format_time
ffmpeg_seconds = timecode.ffmpeg_seconds
TimecodeError = timecode.TimecodeError


@pytest.mark.req("F7")
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0", 0.0),
        ("12", 12.0),
        ("12.5", 12.5),
        ("12,5", 12.5),
        ("90", 90.0),  # a bare seconds value may exceed 59
        ("3725.125", 3725.125),
        ("1:02", 62.0),
        ("01:02.5", 62.5),
        ("1:02,250", 62.25),
        ("125:00", 7500.0),  # minutes are unbounded in MM:SS
        ("00:00:00.000", 0.0),
        ("01:02:03.250", 3723.25),
        ("1:2:3", 3723.0),
        ("100:00:00", 360000.0),  # hours are unbounded
        ("  00:01:00.5  ", 60.5),
        ("1.23456", 1.23456),  # extra precision is kept; display rounds it
    ],
)
def test_parse_accepts_supported_formats(text: str, expected: float) -> None:
    assert parse_time(text) == pytest.approx(expected, abs=1e-9)


@pytest.mark.req("F7")
@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "abc",
        "-5",
        "1:-5",
        "1:75",  # seconds field must be < 60 once minutes are given
        "1:60",
        "1:61:00",  # minutes field must be < 60 once hours are given
        "1:2:3:4",
        "1::2",
        ":30",
        "30:",
        "1.2.3",
        "1,2,3",
        "1e3",
        "inf",
        "nan",
        "0x10",
        "12 5",
        "\uff11\uff12",  # full-width digits are not accepted
    ],
)
def test_parse_rejects_invalid_text(text: str) -> None:
    with pytest.raises(TimecodeError):
        parse_time(text)


@pytest.mark.req("F7")
def test_timecode_error_is_a_value_error() -> None:
    assert issubclass(TimecodeError, ValueError)


@pytest.mark.req("F7")
@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "00:00:00.000"),
        (0.0004, "00:00:00.000"),
        (1.5, "00:00:01.500"),
        (62.25, "00:01:02.250"),
        (3723.25, "01:02:03.250"),
        (360000, "100:00:00.000"),
        (-3, "00:00:00.000"),  # negative values clamp to zero
    ],
)
def test_format_time(seconds: float, expected: str) -> None:
    assert format_time(seconds) == expected


@pytest.mark.req("A6", "F7")
@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (59.9996, "00:01:00.000"),
        (3599.9996, "01:00:00.000"),
        (119.9999, "00:02:00.000"),
        (0.9996, "00:00:01.000"),
    ],
)
def test_format_time_carries_rounding_into_the_next_unit(seconds: float, expected: str) -> None:
    """Regression for A6: legacy seconds_to_time produced '00:00:60.000'."""
    assert format_time(seconds) == expected


@pytest.mark.req("A6", "F7")
def test_format_time_never_shows_60_in_a_field() -> None:
    rng = random.Random(6)
    for _ in range(2000):
        value = rng.uniform(0, 30000)
        _hours, minutes, seconds = format_time(value).split(":")
        assert int(minutes) < 60
        assert float(seconds) < 60


@pytest.mark.req("F7")
def test_parse_round_trips_formatted_values() -> None:
    rng = random.Random(7)
    for _ in range(2000):
        value = round(rng.uniform(0, 30000), 3)
        assert parse_time(format_time(value)) == pytest.approx(value, abs=5e-4)


@pytest.mark.req("A6", "F9")
@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(0, "0.000"), (12.3456, "12.346"), (59.9996, "60.000"), (3723.25, "3723.250"), (-1, "0.000")],
)
def test_ffmpeg_seconds_is_plain_seconds_with_millisecond_precision(
    seconds: float, expected: str
) -> None:
    assert ffmpeg_seconds(seconds) == expected
