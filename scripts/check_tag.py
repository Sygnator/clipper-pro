"""Check that a release tag matches the version in pyproject.toml.

    python scripts/check_tag.py v1.3.0

Compares them as PEP 440 versions, so the tag v1.1.0-beta.1 matches version = "1.1.0b1".
Prints ``prerelease=true`` or ``prerelease=false`` for $GITHUB_OUTPUT; exits 1 on a mismatch.
Needs only ``packaging``, so the release workflow runs it before it syncs the environment.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

from packaging.version import Version

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def project_version(pyproject: Path = PYPROJECT) -> Version:
    with pyproject.open("rb") as f:
        return Version(tomllib.load(f)["project"]["version"])


def check(tag: str, version: Version) -> bool:
    """True when ``tag`` names ``version`` and it is a pre-release. Raises ``ValueError``
    when it names another version or isn't a version at all."""
    tagged = Version(tag.removeprefix("v"))
    if tagged != version:
        raise ValueError(f"tag {tag} does not match version {version} in pyproject.toml")
    return version.is_prerelease


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        prerelease = check(argv[0], project_version())
    except ValueError as exc:  # InvalidVersion is a ValueError too
        print(exc, file=sys.stderr)
        return 1
    print(f"prerelease={str(prerelease).lower()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
