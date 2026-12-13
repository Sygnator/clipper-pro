"""Is there a newer Clipper Pro release? (issue #47, ADR 0010)

Pure: no Qt and no I/O. ``clipper.platform.release_feed`` fetches GitHub's answer, and
``clipper.ui.updates`` decides what the user sees.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import cast

RELEASES_URL = "https://github.com/Sygnator/clipper-pro/releases"
LATEST_RELEASE_API = "https://api.github.com/repos/Sygnator/clipper-pro/releases/latest"
CHECK_INTERVAL_S = 24 * 60 * 60

# "1.3.0", "v1.3.0", the app's PEP 440 "1.1.0b2" and the tags' "v1.1.0-beta.2".
_VERSION = re.compile(
    r"v?(\d+)\.(\d+)\.(\d+)(?:-?(a|alpha|b|beta|rc)\.?(\d+))?", re.IGNORECASE | re.ASCII
)
_PRE_RANK = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "rc": 2}
_PRE_NAME = ("alpha", "beta", "rc")
FINAL = 3  # above every pre-release of the same number


@dataclass(frozen=True, order=True)
class Version:
    numbers: tuple[int, int, int]
    pre: tuple[int, int] = (FINAL, 0)  # (rank, n): alpha 0, beta 1, rc 2, final 3

    def __str__(self) -> str:
        text = ".".join(str(n) for n in self.numbers)
        rank, n = self.pre
        return text if rank == FINAL else f"{text}-{_PRE_NAME[rank]}.{n}"


def parse_version(text: str) -> Version | None:
    """A release number, or None for anything else (a source tree reports "0+unknown")."""
    match = _VERSION.fullmatch(text.strip())
    if match is None:
        return None
    major, minor, patch, pre, n = match.groups()
    numbers = (int(major), int(minor), int(patch))
    if pre is None:
        return Version(numbers)
    return Version(numbers, (_PRE_RANK[pre.lower()], int(n)))


@dataclass(frozen=True)
class Release:
    version: Version
    tag: str  # as GitHub names it, e.g. "v1.3.0"; it matched the version pattern

    @property
    def page_url(self) -> str:
        """The release page. Built here, never taken from GitHub's answer."""
        return f"{RELEASES_URL}/tag/{self.tag}"


def parse_latest_release(body: bytes) -> Release | None:
    """GitHub's ``releases/latest`` answer, or None when it isn't one we can use."""
    try:
        data: object = json.loads(body)
    except (ValueError, RecursionError):  # UnicodeDecodeError is a ValueError
        return None
    if not isinstance(data, dict):
        return None
    fields = cast(dict[str, object], data)
    tag = fields.get("tag_name")
    if not isinstance(tag, str) or fields.get("draft") is True or fields.get("prerelease") is True:
        return None
    version = parse_version(tag)
    if version is None:
        return None
    return Release(version, tag.strip())


def is_due(now: float, last_check: float | None, interval_s: float = CHECK_INTERVAL_S) -> bool:
    """Never checked, a day or more since the last answer, or the clock went back."""
    return last_check is None or not 0 <= now - last_check < interval_s


def newer_release(latest: Release, running: str) -> Release | None:
    """``latest`` when it is newer than the running version, else None.

    None too when the running version can't be read: a source tree must not nag.
    """
    current = parse_version(running)
    if current is None or latest.version <= current:
        return None
    return latest
