# Plan 018: Clipper Pro 1.1.0

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`. **Never commit, tag or push**: the repository owner makes
> GPG-signed commits personally. Hand over the commands instead.
>
> **Drift check (run first)**: `git diff --stat 29a5d5a..HEAD -- pyproject.toml uv.lock docs README.md`

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: plan 017
- **Category**: release
- **Planned at**: commit `29a5d5a`, 2026-10-24

## Why this matters

The owner decided to release 1.1.0 straight after beta 2, with no beta 3. Since beta 2 there are two changes: the light-theme button fix (`29a5d5a`) and the licence (plan 017).

## Current state

- `pyproject.toml` `version = "1.1.0b2"`. `uv.lock` has the same version in the `clipper-pro` entry.
- `.github/workflows/release.yml` checks that the tag matches the version as PEP 440. It publishes a pre-release only when `Version.is_prerelease` is true, and takes the notes from `docs/releases/<tag>.md`.
- `tests/unit/test_release_notes.py` requires English notes. `docs/releases/v1.1.0-beta.2.md` is the style exemplar.

## Steps

1. Set `version = "1.1.0"` in `pyproject.toml` and in the `clipper-pro` entry of `uv.lock`.
   - With `uv` installed, run `uv lock` instead.
   - Without it, edit the lock by hand and rename the dev venv's `clipper_pro-*.dist-info` (`METADATA` `Version:`) so `clipper.__version__` reads 1.1.0.
2. Write `docs/releases/v1.1.0.md` in English, in beta 2's layout:
   - an intro (the first stable release of the rewritten app);
   - Download;
   - What's in it;
   - Changes since beta 2;
   - Known limitations.
3. In `README.md`, remove any wording that says the app is a beta.
4. Gate, then `scripts/build_windows.py`, then `CLIPPER_BUILT_APP=… pytest -m packaging`.
5. Hand over:
   - the commit commands;
   - for the owner, the manual `docs/release-checklist.md` on the built installer;
   - `git tag -s v1.1.0 -m "Clipper Pro 1.1.0"`;
   - `git push origin release/1.1.0 v1.1.0`;
   - the merge into `master`.

## Done criteria
- [ ] The gate passes, and `python -m clipper --version` prints `Clipper Pro 1.1.0`.
- [ ] The built app passes `--self-test` and the packaging tests, and `licenses\ClipperPro-NOTICE.txt` exists.

## STOP conditions
- The build or the packaging tests fail. Fix that first; there is no tag until they pass.
