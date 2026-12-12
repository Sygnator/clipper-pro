"""Download the pinned FFmpeg build into vendor/ffmpeg (ADR 0003).

    uv run python scripts/fetch_ffmpeg.py [--force] [--dest DIR]

The build is BtbN's GPL *shared* build of the FFmpeg 8.1 release branch. The archive's
SHA-256 is pinned below and checked before anything is unpacked. Only the executables,
their shared libraries and the licence files are kept.

BtbN prunes its daily autobuilds after a few weeks but keeps the last autobuild of each
month. Pin a month-end tag (``autobuild-YYYY-MM-<last day>-…``) so the URL keeps working.
To move the pin, run ``gh release view <tag> -R BtbN/FFmpeg-Builds --json assets``, copy the
two asset names and their digests, and update BUILD below in one commit.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEST = REPO_ROOT / "vendor" / "ffmpeg"
STAMP = "BUILD.txt"


@dataclass(frozen=True)
class Asset:
    name: str
    sha256: str


TAG = "autobuild-2026-10-31-12-59"
BUILD = {
    "win32": Asset(
        "ffmpeg-n8.1.3-27-g8dca1586f4-win64-gpl-shared-8.1.zip",
        "3adc00b67118a8c4bdd6624a000e139df283b1eeb8b126fcec4849bd5b778dd4",
    ),
    "linux": Asset(
        "ffmpeg-n8.1.3-27-g8dca1586f4-linux64-gpl-shared-8.1.tar.xz",
        "202fe67679a0860b155817a0907ffcc5c1ea82e186acaa21cb87d307f54fd59a",
    ),
}


def asset_url(asset: Asset) -> str:
    return f"https://github.com/BtbN/FFmpeg-Builds/releases/download/{TAG}/{asset.name}"


def download(url: str, target: Path) -> str:
    """Stream url to target and return the SHA-256 of what was written."""
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as response, target.open("wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while chunk := response.read(1 << 20):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {done * 100 // total:3d}% of {total // (1 << 20)} MB", end="")
    print()
    return digest.hexdigest()


def kept(member: str) -> str | None:
    """Path below the archive's top folder if the member is one we keep, else None."""
    parts = Path(member).parts
    if len(parts) < 2:
        return None
    rel = Path(*parts[1:])
    if rel.name.startswith("ffplay"):  # the app never plays through ffplay
        return None
    if rel.parts[0] == "bin" or (len(rel.parts) == 1 and rel.name.upper().startswith("LICENSE")):
        return rel.as_posix()
    # Linux shared builds load lib/*.so* through an $ORIGIN/../lib rpath.
    if rel.parts[0] == "lib" and len(rel.parts) == 2 and ".so" in rel.name:
        return rel.as_posix()
    return None


def unpack(archive: Path, dest: Path) -> None:
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                rel = kept(info.filename)
                if rel is None or info.is_dir():
                    continue
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, target.open("wb") as out:
                    shutil.copyfileobj(src, out)
    else:
        with tarfile.open(archive) as tf:
            for member in tf.getmembers():
                rel = kept(member.name)
                if rel is None or not (member.isfile() or member.issym()):
                    continue
                member.name = rel
                tf.extract(member, dest, filter="data")


def check(dest: Path) -> str:
    exe = dest / "bin" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    out = subprocess.run([exe, "-version"], capture_output=True, text=True, check=True).stdout
    return out.splitlines()[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    parser.add_argument("--force", action="store_true", help="download even if up to date")
    args = parser.parse_args(argv)

    platform = "win32" if sys.platform == "win32" else sys.platform
    asset = BUILD.get(platform)
    if asset is None:
        print(f"No pinned FFmpeg build for {sys.platform}.", file=sys.stderr)
        return 2

    dest: Path = args.dest
    stamp = f"{TAG}/{asset.name}\n"
    if not args.force and (dest / STAMP).is_file() and (dest / STAMP).read_text() == stamp:
        print(f"{dest} already has {asset.name}")
        return 0

    with tempfile.TemporaryDirectory(prefix="clipper-ffmpeg-") as tmp:
        archive = Path(tmp) / asset.name
        print(f"Downloading {asset.name}")
        actual = download(asset_url(asset), archive)
        if actual != asset.sha256:
            print(f"SHA-256 mismatch: expected {asset.sha256}, got {actual}", file=sys.stderr)
            return 1
        staging = Path(tmp) / "unpacked"
        unpack(archive, staging)
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(staging, dest)

    (dest / STAMP).write_text(stamp)
    print(f"Installed into {dest}: {check(dest)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
