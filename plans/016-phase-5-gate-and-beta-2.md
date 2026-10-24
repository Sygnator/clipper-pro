# Plan 016: Phase 5 is gated on, the docs are current, and 1.1.0-beta.2 is ready to tag

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`. **Never commit, tag or push**: the repository owner makes
> GPG-signed commits personally. Hand over the commands instead.
>
> **Drift check (run first)**: `git diff --stat b35424a..HEAD -- pyproject.toml uv.lock docs README.md REBUILD_PLAN.md GLOSSARY.md`

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: plans 009–015
- **Category**: docs / release
- **Planned at**: commit `b35424a`, 2026-10-24

## Why this matters

Phase 5's acceptance tests only run once `clipper_phase` says 5. Testers need a second beta with the settings window that beta 1's notes promised. The checklist must make the final 1.1.0 impossible to tag before the project licence is chosen and the licence bundle is reviewed.

## Current state

- `pyproject.toml`: `version = "1.1.0b1"` (line 3) and `clipper_phase = "4"` (line 40).
- `.github/workflows/release.yml` compares the tag with the version as PEP 440 (`v1.1.0-beta.2` = `1.1.0b2`) and publishes `docs/releases/<tag>.md`.
- `docs/release-checklist.md`: the Build, Parity, Desktop integration and Environment sections. The last item is "The app follows the system's dark mode (from Phase 5)".
- `REBUILD_PLAN.md` §6 Phase 6 (Linux) has no target version. Per the owner's decision, it moves to 1.2.0.
- `docs/releases/v1.1.0-beta.1.md` is the style exemplar for notes: English only (plan 009 test).

## Steps

### Step 1: Gate and version
- Set `clipper_phase = "5"` and `version = "1.1.0b2"`, then run `uv lock`.

**Verify**: `uv run pytest -q` → all pass, with no phase-5 test skipped (`uv run pytest -q -rs | grep -c "phase 5"` → 0).

### Step 2: Release notes `docs/releases/v1.1.0-beta.2.md`
Follow beta 1's layout: a one-line intro, Download (the same two files with `1.1.0b2`), What's new since beta 1, Known limitations, Please test. Cover:
- settings (language, theme, default mode, thumbnails, Explorer menu) and their location: `%APPDATA%\ClipperPro\settings.ini`, or next to the exe in the portable ZIP;
- the light, dark and system themes;
- About with the licences;
- thumbnails are off by default and slow on 4K;
- Windows only, Linux in 1.2.

### Step 3: Checklist
Add to `docs/release-checklist.md`:
- **Settings (Phase 5):**
  - File → Settings… opens;
  - Dark and Light apply immediately, including the timeline and the missing-FFmpeg banner;
  - System follows a Windows dark-mode switch while the app runs;
  - Language → English asks to restart and comes back in English;
  - the default mode Accurate is selected after a restart;
  - the Explorer check adds and removes the menu entries;
  - the portable ZIP writes `settings.ini` next to the exe and nothing under `%APPDATA%\ClipperPro`.
- **About:** it shows the version, the FFmpeg build and every licence file.
- **Before the first non-beta release (blocking):**
  - the project licence is chosen: a `LICENSE` file, `license` in `pyproject.toml`, and its name in About;
  - someone qualified has reviewed the licence bundle.

### Step 4: Docs
- `README.md`: a short "Settings" paragraph (where they're stored, and portable mode).
- `REBUILD_PLAN.md` §6 Phase 6 heading: add "(target: 1.2.0)".
- `GLOSSARY.md`: add **Theme** (light, dark or system, applied live) only if the code now uses the word in names (`ThemeMode`). Follow the existing entry style.

### Step 5: Review before handover
- Run `/code-review` and `/security-review` on `master...release/1.1.0`, and fix confirmed findings.
- Run `/run` to start the app, then check Settings, both themes and About.
- Run `uv run python scripts/build_windows.py`, then `CLIPPER_BUILT_APP=… uv run pytest -m packaging`.

### Step 6: Hand over (owner runs these)
Commit commands per plan or as one commit, then:
`git tag -s v1.1.0-beta.2 -m "Clipper Pro 1.1.0 beta 2"`, `git push origin release/1.1.0`, open the PR, merge it, and `git push origin v1.1.0-beta.2` after the merge.

## Done criteria
- [ ] The gate passes with `clipper_phase = "5"`.
- [ ] The notes test from plan 009 passes for the beta-2 notes.
- [ ] The built app's `--self-test` and packaging tests pass.

## STOP conditions
- The review finds a P1 bug in plans 010–015. Fix it first; this plan waits.
