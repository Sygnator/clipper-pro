"""A small on-disk cache for things derived from a video (thumbnails, keyframe lists).

Entries are keyed by a digest that includes the file's size and modification time, so
an edited video never gets stale results. Every failure is silent: a cache that can't
be read or written just means the work is done again.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
from pathlib import Path
from typing import NamedTuple


def digest(*parts: object) -> str:
    """A stable hex key for ``parts``; safe to use as a file name."""
    return hashlib.sha256(repr(parts).encode("utf-8")).hexdigest()[:32]


class FileIdentity(NamedTuple):
    """One version of a file: its resolved, case-normalised path, size and mtime."""

    path: str
    size: int
    mtime_ns: int


def file_identity(path: Path) -> FileIdentity | None:
    """The file's identity, or None if the file can't be read."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return FileIdentity(os.path.normcase(str(path.resolve())), stat.st_size, stat.st_mtime_ns)


def derived_key(kind: str, identity: FileIdentity, *parts: object) -> str:
    """The cache key for ``kind`` data derived from one version of a file."""
    return digest(kind, *identity, *parts)


class DiskCache:
    """Files named ``<key><suffix>`` in two-character shards under ``directory``."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def path_for(self, key: str, suffix: str) -> Path:
        return self.directory / key[:2] / f"{key}{suffix}"

    def read(self, key: str, suffix: str) -> bytes | None:
        try:
            return self.path_for(key, suffix).read_bytes()
        except OSError:
            return None

    def write(self, key: str, suffix: str, data: bytes) -> None:
        """Write atomically, so a reader never sees half a file."""
        final = self.path_for(key, suffix)
        temp = final.with_name(f"{final.name}.{os.getpid()}.tmp")
        try:
            final.parent.mkdir(parents=True, exist_ok=True)
            temp.write_bytes(data)
            os.replace(temp, final)
        except OSError:
            # Not just "missing": under a file where a folder should be, Linux says
            # NotADirectoryError.
            with contextlib.suppress(OSError):
                temp.unlink()

    def prune(self, max_bytes: int) -> int:
        """Delete the least recently written entries until at most ``max_bytes`` remain.

        Returns the number of files deleted.
        """
        entries: list[tuple[int, int, Path]] = []
        try:
            for path in self.directory.rglob("*"):
                if path.is_file():
                    stat = path.stat()
                    entries.append((stat.st_mtime_ns, stat.st_size, path))
        except OSError:
            return 0
        total = sum(size for _, size, _ in entries)
        deleted = 0
        for _, size, path in sorted(entries):
            if total <= max_bytes:
                break
            try:
                path.unlink()
            except OSError:
                continue
            total -= size
            deleted += 1
        return deleted
