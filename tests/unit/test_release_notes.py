"""Release notes are published as the GitHub release body, in English only (the UI is
what gets translated)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

RELEASES = Path(__file__).resolve().parents[2] / "docs" / "releases"
POLISH = re.compile("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")


@pytest.mark.req("N1")
def test_there_are_release_notes() -> None:
    assert list(RELEASES.glob("*.md"))


@pytest.mark.req("N1")
@pytest.mark.parametrize("notes", sorted(RELEASES.glob("*.md")), ids=lambda p: p.name)
def test_release_notes_are_in_english(notes: Path) -> None:
    lines = notes.read_text(encoding="utf-8").splitlines()
    polish = [number for number, line in enumerate(lines, 1) if POLISH.search(line)]
    assert polish == [], f"Polish text on lines {polish}"
