from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from tests.support import media


@pytest.fixture(scope="session")
def tools() -> media.Tools:
    found = media.find_tools()
    if found is None:
        message = "ffmpeg/ffprobe not found (set CLIPPER_FFMPEG_DIR or run scripts/fetch_ffmpeg.py)"
        if os.environ.get("CLIPPER_REQUIRE_FFMPEG") == "1":
            pytest.fail(message, pytrace=False)
        pytest.skip(message)
    return found


@pytest.fixture(scope="session")
def media_cache(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generated videos are cached in .pytest_cache between runs, keyed by recipe.

    Falls back to a per-run temp folder when the cache plugin is off (-p no:cacheprovider).
    """
    cache = getattr(request.config, "cache", None)
    if cache is None:
        return tmp_path_factory.mktemp("clipper-media")
    return Path(cache.mkdir("clipper-media"))


@pytest.fixture(scope="session")
def make_video(tools: media.Tools, media_cache: Path):
    def make(name: str) -> Path:
        recipe = media.RECIPES[name]
        missing = [e for e in recipe.needs if e not in media.encoders(tools.ffmpeg)]
        if missing:
            pytest.skip(f"this ffmpeg build lacks encoders {missing}")
        return media.generate(recipe, tools, media_cache)

    return make


@pytest.fixture
def video(make_video, tmp_path: Path):
    """Copy a cached fixture into the test's tmp dir under any name (tests may modify it)."""

    def copy(name: str, filename: str | None = None, folder: str | None = None) -> Path:
        src = make_video(name)
        dest_dir = tmp_path / folder if folder else tmp_path
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / (filename or src.name)
        shutil.copyfile(src, dest)
        return dest

    return copy
