from __future__ import annotations

import pytest

from tests.support.phase import require

updates = require("clipper.core.updates", phase=6)
Version = updates.Version
Release = updates.Release
parse_version = updates.parse_version


@pytest.mark.req("F29")
@pytest.mark.parametrize("text", ["1.2.0", "v1.2.0", " v1.2.0 "])
def test_parse_version_final(text):
    assert parse_version(text) == Version((1, 2, 0))


@pytest.mark.req("F29")
def test_parse_version_pre_releases():
    assert parse_version("1.1.0b2") == parse_version("v1.1.0-beta.2")
    assert str(parse_version("1.1.0b2")) == "1.1.0-beta.2"
    assert parse_version("1.3.0rc1").pre[0] == 2


@pytest.mark.req("F29")
@pytest.mark.parametrize(
    "text",
    [
        "0+unknown",
        "",
        "1.2",
        "1.2.0.1",
        "v1.2.0; rm -rf /",
        "1.2.0-gamma.1",
        "v\u0661.\u0663.\u0660",
    ],
)
def test_parse_version_rejects(text):
    assert parse_version(text) is None


@pytest.mark.req("F29")
def test_version_ordering():
    ordered = [
        "1.1.0-alpha.1",
        "1.1.0-beta.1",
        "1.1.0-beta.2",
        "1.1.0-rc.1",
        "1.1.0",
        "1.1.1",
        "1.2.0",
        "2.0.0",
    ]
    versions = [parse_version(t) for t in ordered]
    assert versions == sorted(versions)
    assert len(set(versions)) == len(versions)
    assert parse_version("1.10.0") > parse_version("1.9.0")


@pytest.mark.req("F29")
def test_version_str():
    assert str(Version((1, 3, 0))) == "1.3.0"


@pytest.mark.req("F29")
def test_parse_latest_release_uses_tag_not_html_url():
    body = (
        b'{"tag_name": "v1.3.0", "draft": false, "prerelease": false, '
        b'"html_url": "https://evil.example/"}'
    )
    release = updates.parse_latest_release(body)
    assert release == Release(Version((1, 3, 0)), "v1.3.0")
    assert release.page_url == "https://github.com/Sygnator/clipper-pro/releases/tag/v1.3.0"


@pytest.mark.req("F29")
@pytest.mark.parametrize(
    "body",
    [
        b'{"tag_name": "v1.3.0", "prerelease": true}',
        b'{"tag_name": "v1.3.0", "draft": true}',
        b"{}",
        b'{"tag_name": 5}',
        b'{"tag_name": "nightly"}',
        b"not json",
        b"[1, 2]",
        b"\xff\xfe",
        b"[" * 100_000,
    ],
    ids=lambda body: f"{len(body)}-bytes-{body[:12]!r}",  # a 100k id would overflow the env var
)
def test_parse_latest_release_rejects(body):
    assert updates.parse_latest_release(body) is None


@pytest.mark.req("F29")
def test_is_due():
    day = updates.CHECK_INTERVAL_S
    assert updates.is_due(1000.0, None)
    assert not updates.is_due(1000.0, 1000.0 - day + 1)
    assert updates.is_due(1000.0 + day, 1000.0)
    assert updates.is_due(1000.0, 5000.0)  # the clock went back


@pytest.mark.req("F29")
@pytest.mark.parametrize(
    ("running", "newer"),
    [("1.2.0", True), ("1.3.0", False), ("1.4.0", False), ("1.3.0b1", True), ("0+unknown", False)],
)
def test_newer_release(running, newer):
    latest = Release(Version((1, 3, 0)), "v1.3.0")
    assert (updates.newer_release(latest, running) == latest) is newer
    if not newer:
        assert updates.newer_release(latest, running) is None
