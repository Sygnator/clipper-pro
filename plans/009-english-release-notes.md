# Plan 009: Release notes are in English only, and a test keeps them that way

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat b35424a..HEAD -- docs/releases docs/release-checklist.md tests/unit`

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: docs
- **Planned at**: commit `b35424a`, 2026-10-24

## Why this matters

The project is written in English: code, docs, plans, and release notes. The UI is translated to Polish through `.ts` catalogues. `docs/releases/v1.1.0-beta.1.md`, which `release.yml` publishes as the GitHub release body, ends with a Polish summary that repeats the English text. That summary should not have been shipped. The next releases need a guard so this doesn't happen again.

## Current state

- `docs/releases/v1.1.0-beta.1.md`: the English notes, then a `---` line, then a Polish section that starts with `**Clipper Pro 1.1.0 beta 1**: aplikacja napisana od nowa`. Everything from the `---` line onwards is the Polish part.
- `.github/workflows/release.yml:94-96` publishes `docs/releases/<tag>.md` with `--notes-file`.
- `docs/release-checklist.md`, Build section, has the item "Release notes are in `docs/releases/<tag>.md` …".
- Polish text elsewhere in the repo is intentional and out of scope: test data with Polish paths (`zażółć gęślą jaźń`), `src/clipper/i18n/*.ts`, the `pl.` messages in `packaging/windows/clipper.iss`, and quotes of legacy UI strings in `BLUEPRINT.md`/`REBUILD_PLAN.md`/`plans/`.
- Test conventions: every test carries `@pytest.mark.req("<ID>")` from the catalogue in `TEST_PLAN.md` §6. `tests/test_traceability.py` enforces that the ID exists. Docs hygiene fits `N1`-style project rules; use `@pytest.mark.req("N1")`.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Tests | `uv run pytest -q tests/unit/test_release_notes.py` | all pass |
| Full gate | `uv run ruff check . ; uv run ruff format --check . ; uv run pyright ; uv run pytest -q` | exit 0 |

(If `uv` isn't on PATH, use `.venv\Scripts\python.exe -m <tool>`.)

## Scope

**In scope:** `docs/releases/v1.1.0-beta.1.md`, `docs/release-checklist.md`, `tests/unit/test_release_notes.py` (create).
**Out of scope:** every other file with Polish characters (listed above). They are intentional.

## Steps

### Step 1: Remove the Polish section
Delete the `---` line and everything after it from `docs/releases/v1.1.0-beta.1.md`. Make sure the file ends with a single newline.

**Verify**: `grep -c "aplikacja\|Więcej" docs/releases/v1.1.0-beta.1.md` → `0`

### Step 2: Add the guard test
Create `tests/unit/test_release_notes.py`:
- It parametrizes over `sorted((ROOT / "docs" / "releases").glob("*.md"))`, with `ROOT = Path(__file__).resolve().parents[2]`.
- It asserts that no line matches `[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]`, and reports the offending line numbers.
- Mark it `@pytest.mark.req("N1")`. Add a second test asserting that the folder holds at least one file, so the parametrization can't silently become empty.

**Verify**: `uv run pytest -q tests/unit/test_release_notes.py` → passes. Temporarily add `ą` to the notes and confirm it fails, then revert.

### Step 3: Checklist item
In `docs/release-checklist.md`, extend the release-notes item: "… in `docs/releases/<tag>.md`, in English (a test checks this) …".

## Done criteria
- [ ] The gate passes.
- [ ] `docs/releases/v1.1.0-beta.1.md` has no Polish text.
- [ ] Manual, for the repository owner: GitHub → Releases → v1.1.0-beta.1 → Edit, then paste the new file content.

## STOP conditions
- The English part of the notes is missing content that only the Polish part has. Report it instead of translating it silently.

## Maintenance notes
If notes in another language are ever wanted, publish them as a separate file or page. Don't loosen the test.
