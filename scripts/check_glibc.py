"""Fail if any ELF file under a folder needs a newer glibc than the baseline (ADR 0009).

    python scripts/check_glibc.py <folder> [--max 2.35]

Reads each file's dynamic symbol versions with ``objdump -T`` (binutils) and reports the
highest GLIBC_x.y found. The AppImage is built on Ubuntu 22.04, whose glibc is 2.35.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

BASELINE = (2, 35)
_GLIBC = re.compile(r"GLIBC_(\d+)\.(\d+)")


def is_elf(path: Path) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as f:
        return f.read(4) == b"\x7fELF"


def glibc_versions(objdump_output: str) -> set[tuple[int, int]]:
    """Every GLIBC_x.y in the output; GLIBC_PRIVATE has no number and never matches."""
    return {(int(a), int(b)) for a, b in _GLIBC.findall(objdump_output)}


def highest_needed(folder: Path) -> dict[Path, tuple[int, int]]:
    """The highest glibc version each ELF file under folder needs (files with none are skipped)."""
    found: dict[Path, tuple[int, int]] = {}
    for path in sorted(folder.rglob("*")):
        if not is_elf(path):
            continue
        proc = subprocess.run(["objdump", "-T", str(path)], capture_output=True, text=True)
        if proc.returncode != 0:  # objdump fails on some non-dynamic objects
            continue
        if versions := glibc_versions(proc.stdout):
            found[path] = max(versions)
    return found


def report(folder: Path, limit: tuple[int, int] = BASELINE) -> bool:
    """Print the highest glibc needed and every file above limit; True when none is."""
    needed = highest_needed(folder)
    if not needed:
        print("   no ELF file needs glibc symbols")
        return True
    worst = max(needed, key=lambda p: needed[p])
    print(f"   highest needed: GLIBC_{needed[worst][0]}.{needed[worst][1]} by {worst}")
    failures = {p: v for p, v in needed.items() if v > limit}
    for path, (major, minor) in failures.items():
        print(f"   too new: GLIBC_{major}.{minor}  {path}")
    return not failures


def _parse_version(text: str) -> tuple[int, int]:
    major, minor = text.split(".")
    return int(major), int(minor)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--max", type=_parse_version, default=BASELINE, help="highest allowed glibc version"
    )
    args = parser.parse_args()

    if shutil.which("objdump") is None:
        print("objdump not found; install binutils")
        return 2
    return 0 if report(args.folder, args.max) else 1


if __name__ == "__main__":
    sys.exit(main())
