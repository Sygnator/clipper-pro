from __future__ import annotations

import pytest

from tests.support.phase import require

progress = require("clipper.core.ffmpeg.progress", phase=1)
ProgressParser, StderrTail = progress.ProgressParser, progress.StderrTail


def block(
    us: str | None = None, ms: str | None = None, hms: str | None = None, state: str = "continue"
) -> bytes:
    """One `-progress pipe:1` block as FFmpeg 6-8 print it (us before ms before HMS)."""
    lines = ["frame=10", "fps=0.00", "bitrate=N/A", "total_size=48"]
    if us is not None:
        lines.append(f"out_time_us={us}")
    if ms is not None:
        lines.append(f"out_time_ms={ms}")
    if hms is not None:
        lines.append(f"out_time={hms}")
    lines += ["dup_frames=0", "drop_frames=0", "speed=1.5x", f"progress={state}"]
    return ("\n".join(lines) + "\n").encode()


@pytest.mark.req("F10")
def test_one_fraction_per_block() -> None:
    p = ProgressParser(10.0)
    assert p.feed(block("2500000", "2500000", "00:00:02.500000")) == [pytest.approx(0.25)]
    assert p.feed(block("5000000", "5000000", "00:00:05.000000")) == [pytest.approx(0.5)]


@pytest.mark.req("F10")
def test_out_time_ms_is_read_as_microseconds() -> None:
    """FFmpeg's out_time_ms is misnamed: it carries microseconds (legacy app got this right)."""
    assert ProgressParser(10.0).feed(block(ms="7500000")) == [pytest.approx(0.75)]


@pytest.mark.req("F10")
def test_out_time_us_wins_over_out_time_ms() -> None:
    assert ProgressParser(10.0).feed(block(us="1000000", ms="9000000")) == [pytest.approx(0.1)]


@pytest.mark.req("F10")
def test_out_time_hms_is_a_fallback() -> None:
    assert ProgressParser(100.0).feed(block(hms="00:01:15.000000")) == [pytest.approx(0.75)]


@pytest.mark.req("F10")
def test_progress_end_reports_completion() -> None:
    assert ProgressParser(10.0).feed(block("3000000", state="end")) == [1.0]


@pytest.mark.req("F10")
def test_values_are_clamped() -> None:
    p = ProgressParser(10.0)
    assert p.feed(block("25000000")) == [1.0]
    assert p.feed(block("-500000")) == [0.0]


@pytest.mark.req("F10")
def test_na_values_emit_nothing() -> None:
    p = ProgressParser(10.0)
    assert p.feed(block("N/A", "N/A", "N/A")) == []
    assert p.feed(block("N/A", "N/A", "N/A", state="end")) == [1.0]


@pytest.mark.req("F10", "A7")
def test_lines_split_across_chunks() -> None:
    data = block("1000000") + block("4000000") + block("8000000", state="end")
    p = ProgressParser(8.0)
    out: list[float] = []
    for i in range(0, len(data), 7):
        out += p.feed(data[i : i + 7])
    assert out == [pytest.approx(0.125), pytest.approx(0.5), 1.0]


@pytest.mark.req("F10", "A7")
def test_crlf_line_endings() -> None:
    assert ProgressParser(10.0).feed(block("5000000").replace(b"\n", b"\r\n")) == [
        pytest.approx(0.5)
    ]


@pytest.mark.req("A7")
def test_invalid_utf8_never_raises() -> None:
    p = ProgressParser(10.0)
    garbage = b"\xff\xfe\x80 weird=\xc3\n" + block("5000000")
    assert p.feed(garbage) == [pytest.approx(0.5)]


@pytest.mark.req("F10")
def test_incomplete_block_emits_nothing_yet() -> None:
    p = ProgressParser(10.0)
    data = block("5000000")
    head, tail = data[: data.index(b"progress=")], data[data.index(b"progress=") :]
    assert p.feed(head) == []
    assert p.feed(tail) == [pytest.approx(0.5)]


@pytest.mark.req("F10")
@pytest.mark.parametrize("duration", [0, -1])
def test_parser_needs_a_positive_duration(duration: float) -> None:
    with pytest.raises(ValueError):
        ProgressParser(duration)


# ------------------------------------------------------------------------ stderr tail


@pytest.mark.req("F12")
def test_stderr_tail_keeps_last_20_lines_by_default() -> None:
    tail = StderrTail()
    tail.feed("".join(f"line {i}\n" for i in range(50)).encode())
    assert tail.text().splitlines() == [f"line {i}" for i in range(30, 50)]


@pytest.mark.req("F12")
def test_stderr_tail_custom_size_and_partial_last_line() -> None:
    tail = StderrTail(max_lines=3)
    tail.feed(b"a\nb\nc\nd")
    tail.feed(b"e\n")
    tail.feed(b"unterminated")
    assert tail.text().splitlines() == ["c", "de", "unterminated"]


@pytest.mark.req("F12", "A7")
def test_stderr_tail_decodes_utf8_and_survives_garbage() -> None:
    tail = StderrTail()
    text = "C:\\filmy\\zażółć gęślą jaźń.mp4: Invalid data found\r\n".encode()
    split = text.index("ż".encode()) + 1
    tail.feed(text[:split])  # split inside a multi-byte character
    tail.feed(text[split:])
    tail.feed(b"\xff\xfe broken \x80\n")
    lines = tail.text().splitlines()
    assert lines[0] == "C:\\filmy\\zażółć gęślą jaźń.mp4: Invalid data found"
    assert "broken" in lines[1]


@pytest.mark.req("F12")
def test_stderr_tail_empty() -> None:
    assert StderrTail().text() == ""
