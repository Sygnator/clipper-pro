from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.support.phase import require

cache = require("clipper.core.cache", phase=3)


@pytest.mark.req("F18")
def test_digest_is_stable_file_name_safe_and_sensitive() -> None:
    key = cache.digest("thumbnail", "a.mp4", 1, 2)
    assert key == cache.digest("thumbnail", "a.mp4", 1, 2)
    assert key.isalnum() and len(key) == 32
    assert key != cache.digest("thumbnail", "a.mp4", 1, 3)


@pytest.mark.req("F18")
def test_round_trip_in_shards_without_leftovers(tmp_path: Path) -> None:
    disk = cache.DiskCache(tmp_path / "c")
    assert disk.read("ab12", ".png") is None
    disk.write("ab12", ".png", b"data")
    assert disk.read("ab12", ".png") == b"data"
    assert disk.path_for("ab12", ".png") == tmp_path / "c" / "ab" / "ab12.png"
    assert [p.name for p in (tmp_path / "c").rglob("*") if p.is_file()] == ["ab12.png"]


@pytest.mark.req("F18")
def test_write_failure_is_silent(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_bytes(b"")
    disk = cache.DiskCache(blocker)  # a file where the folder should be
    disk.write("ab12", ".png", b"data")
    assert disk.read("ab12", ".png") is None


@pytest.mark.req("F18")
def test_prune_deletes_the_oldest_entries_first(tmp_path: Path) -> None:
    disk = cache.DiskCache(tmp_path)
    for i, key in enumerate(("aa01", "bb02", "cc03")):
        disk.write(key, ".png", b"x" * 100)
        os.utime(disk.path_for(key, ".png"), ns=(i * 10**9, i * 10**9))
    assert disk.prune(250) == 1
    assert disk.read("aa01", ".png") is None
    assert disk.read("bb02", ".png") is not None
    assert disk.prune(1000) == 0


@pytest.mark.req("F18")
def test_file_identity_follows_size_and_mtime(tmp_path: Path) -> None:
    video = tmp_path / "film.mp4"
    assert cache.file_identity(video) is None
    video.write_bytes(b"1234")
    first = cache.file_identity(video)
    assert first is not None and first[1] == 4
    os.utime(video, ns=(10**9, 10**9))
    assert cache.file_identity(video) != first


@pytest.mark.req("F18")
def test_file_identity_is_the_same_for_two_paths_to_one_file(tmp_path: Path) -> None:
    video = tmp_path / "film.mp4"
    video.write_bytes(b"1234")
    (tmp_path / "sub").mkdir()
    assert cache.file_identity(tmp_path / "sub" / ".." / "film.mp4") == cache.file_identity(video)


@pytest.mark.req("F18")
def test_derived_key_is_stable_and_sensitive_to_every_input() -> None:
    identity = cache.FileIdentity("a.mp4", 1, 2)
    key = cache.derived_key("thumbnail", identity, 5000, 72)
    assert key == cache.derived_key("thumbnail", identity, 5000, 72)
    assert key.isalnum() and len(key) == 32
    others = [
        cache.derived_key("keyframes", identity, 5000, 72),
        cache.derived_key("thumbnail", identity._replace(path="b.mp4"), 5000, 72),
        cache.derived_key("thumbnail", identity._replace(size=3), 5000, 72),
        cache.derived_key("thumbnail", identity._replace(mtime_ns=3), 5000, 72),
        cache.derived_key("thumbnail", identity, 5001, 72),
        cache.derived_key("thumbnail", identity, 5000, 96),
    ]
    assert key not in others
