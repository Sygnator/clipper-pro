"""Parsing of ffprobe output. The JSON/CSV files in tests/data/probe are real ffprobe 8.1
output for the synthetic fixtures (10 s, 320x240, 25 fps, keyframe every 2 s)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.support.phase import require

probe = require("clipper.core.ffmpeg.probe", phase=1)
process = require("clipper.core.ffmpeg.process", phase=1)
ProbeError = probe.ProbeError

DATA = Path(__file__).resolve().parents[1] / "data" / "probe"
CONTAINERS = {"mp4": "h264", "mkv": "hevc", "webm": "vp9", "avi": "mpeg4"}


def load(name: str) -> str:
    return (DATA / name).read_text(encoding="utf-8")


@pytest.mark.req("F4")
@pytest.mark.parametrize(("ext", "codec"), CONTAINERS.items())
def test_parse_real_ffprobe_output(ext: str, codec: str) -> None:
    info = probe.parse_probe_json(load(f"{ext}.json"))
    assert info.duration == pytest.approx(10.0, abs=0.1)
    assert info.container
    assert info.video is not None
    assert info.video.codec == codec
    assert (info.video.width, info.video.height) == (320, 240)
    assert info.video.fps == pytest.approx(25.0)
    assert any(s.kind == "audio" for s in info.streams)
    assert info.keyframes is None  # filled by the separate keyframe scan


def _doc(**format_fields) -> dict:
    return {
        "streams": [
            {"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080,
             "avg_frame_rate": "30000/1001", "r_frame_rate": "30000/1001", "duration": "12.000000"},
            {"codec_type": "audio", "codec_name": "aac", "duration": "12.500000"},
        ],
        "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", **format_fields},
    }  # fmt: skip


@pytest.mark.req("F4")
def test_fractional_frame_rate() -> None:
    info = probe.parse_probe_json(json.dumps(_doc(duration="12.5")))
    assert info.video.fps == pytest.approx(29.97, abs=0.01)
    assert info.container == "mov,mp4,m4a,3gp,3g2,mj2"


@pytest.mark.req("F4")
@pytest.mark.parametrize("format_fields", [{}, {"duration": "N/A"}, {"duration": ""}])
def test_missing_format_duration_falls_back_to_longest_stream(format_fields: dict) -> None:
    assert probe.parse_probe_json(json.dumps(_doc(**format_fields))).duration == pytest.approx(12.5)


@pytest.mark.req("F4")
def test_unknown_frame_rate_is_none() -> None:
    doc = _doc(duration="5")
    doc["streams"][0]["avg_frame_rate"] = "0/0"
    doc["streams"][0]["r_frame_rate"] = "0/0"
    assert probe.parse_probe_json(json.dumps(doc)).video.fps is None


@pytest.mark.req("F4")
def test_avg_frame_rate_falls_back_to_r_frame_rate() -> None:
    doc = _doc(duration="5")
    doc["streams"][0]["avg_frame_rate"] = "0/0"
    doc["streams"][0]["r_frame_rate"] = "25/1"
    assert probe.parse_probe_json(json.dumps(doc)).video.fps == pytest.approx(25.0)


@pytest.mark.req("F4", "A9")
@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        "[]",
        json.dumps({"streams": []}),
        json.dumps(
            {
                "format": {"duration": "N/A"},
                "streams": [{"codec_type": "video", "codec_name": "h264"}],
            }
        ),
        json.dumps({"format": {"duration": "0.000000"}, "streams": []}),
        json.dumps({"format": {"duration": "-3"}, "streams": []}),
    ],
)
def test_unusable_output_raises_probe_error(text: str) -> None:
    with pytest.raises(ProbeError):
        probe.parse_probe_json(text)


@pytest.mark.req("A9")
def test_probe_error_carries_stderr() -> None:
    err = ProbeError("ffprobe failed", stderr="moov atom not found")
    assert err.stderr == "moov atom not found"
    assert "ffprobe failed" in str(err)
    assert ProbeError("x").stderr == ""


@pytest.mark.req("F4")
def test_probe_argv(tmp_path: Path) -> None:
    ffprobe, src = tmp_path / "ffprobe", tmp_path / "zażółć 1.mkv"
    argv = probe.probe_argv(ffprobe, src)
    assert argv[0] == str(ffprobe)
    assert argv[-1] == str(src)
    for flag in ("-show_format", "-show_streams"):
        assert flag in argv
    assert argv[argv.index("-print_format") + 1] == "json"
    assert argv[argv.index("-v") + 1] == "error"


# ------------------------------------------------------------------------- keyframes


@pytest.mark.phase(3)
@pytest.mark.req("F18")
@pytest.mark.parametrize(
    ("ext", "expected"),
    [
        ("mp4", [0.0, 2.0, 4.0, 6.0, 8.0]),
        ("mkv", [0.0, 2.0, 4.0, 6.0, 8.0]),
        ("webm", [0.0, 2.0, 4.0, 6.0, 8.0]),
        ("avi", [0.0, 2.04, 4.04, 6.04, 8.04]),
    ],
)
def test_parse_keyframes_from_real_packet_listing(ext: str, expected: list[float]) -> None:
    assert probe.parse_keyframes_csv(load(f"{ext}.keyframes.csv")) == pytest.approx(expected)


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_keyframes_sorted_unique_and_tolerant() -> None:
    text = (
        "4.000000,K__\n0.000000,K_\nN/A,K__\n\n2.000000,K__\n2.000000,K__\n"
        "1.000000,___\n3.0,__D\r\n6.0,KD_\r\n"
    )
    result = probe.parse_keyframes_csv(text)
    assert isinstance(result, tuple)
    assert result == (0.0, 2.0, 4.0, 6.0)


@pytest.mark.phase(3)
@pytest.mark.req("F18")
def test_keyframes_argv(tmp_path: Path) -> None:
    argv = probe.keyframes_argv(tmp_path / "ffprobe", tmp_path / "in.mp4")
    assert "-show_entries" in argv
    assert argv[argv.index("-show_entries") + 1] == "packet=pts_time,flags"
    assert argv[argv.index("-select_streams") + 1] == "v:0"
    assert "-skip_frame" not in argv  # packet scan, no decoding


def outcome(ending: str, exit_code: int | None, stdout: bytes, stderr: str = "") -> Any:
    return process.Outcome(process.Ending[ending], exit_code, stdout, stderr)


@pytest.mark.req("F4", "A9")
def test_probe_result_parses_a_successful_run() -> None:
    done = outcome("EXITED", 0, b"0.000000,K_\n2.000000,K_\n1.000000,__\n")
    assert probe.probe_result(done, probe.parse_keyframes_csv) == (0.0, 2.0)


@pytest.mark.req("F4", "A9")
@pytest.mark.parametrize(
    ("ending", "exit_code", "message"),
    [
        ("EXITED", 1, "ffprobe failed"),
        ("FAILED_TO_START", None, "ffprobe failed"),
        ("TIMED_OUT", None, "ffprobe timed out"),
        ("CANCELLED", None, "ffprobe failed"),
    ],
)
def test_probe_result_reports_a_failed_run_with_its_stderr(
    ending: str, exit_code: int | None, message: str
) -> None:
    result = probe.probe_result(outcome(ending, exit_code, b"", "zażółć: No such file"), str)
    assert isinstance(result, ProbeError)
    assert str(result) == message
    assert result.stderr == "zażółć: No such file"


@pytest.mark.req("F4", "A9")
def test_probe_result_keeps_the_parser_message_and_adds_stderr() -> None:
    result = probe.probe_result(
        outcome("EXITED", 0, b"not json", "a warning"), probe.parse_probe_json
    )
    assert isinstance(result, ProbeError)
    assert "not JSON" in str(result)
    assert result.stderr == "a warning"
