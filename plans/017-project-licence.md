# Plan 017: Clipper Pro's own code is licensed under GPL-3.0-or-later

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`. **Never commit, tag or push**: the repository owner makes
> GPG-signed commits personally. Hand over the commands instead.
>
> **Drift check (run first)**: `git diff --stat 29a5d5a..HEAD -- pyproject.toml README.md packaging/licenses src/clipper/ui/about_dialog.py`

## Status

- **Priority**: P1 (blocks 1.1.0)
- **Effort**: S
- **Risk**: LOW
- **Depends on**: —
- **Category**: legal / docs
- **Planned at**: commit `29a5d5a`, 2026-10-24

## Why this matters

`docs/release-checklist.md` blocks the first non-beta release until the licence for Clipper Pro's own code is chosen (`REBUILD_PLAN.md` §10, question 1). Without a licence the code is "all rights reserved", even though the repository is public.

The owner chose **GPL-3.0-or-later plus protection of the name**. They wanted to forbid selling, but the GPL doesn't allow that:
- GPLv3 §4 allows charging any price for a copy.
- §7 and §10 let a recipient remove any "further restriction".

The protection is practical instead. A seller must hand buyers the source under the GPL. The official build is free. Forks must use a different name and logo.

## Current state

- No `LICENSE` file at the root. `pyproject.toml` has no `license` field, and `[build-system]` requires `hatchling>=1.25`.
- `packaging/licenses/` already contains `GPL-3.0.txt` (for FFmpeg). `scripts/build_windows.py:183` copies the whole folder into `dist/ClipperPro/licenses/`.
- `packaging/licenses/README.txt` describes the third-party parts only. The installer shows it as its licence page (`packaging/windows/clipper.iss:39` `LicenseFile`).
- `src/clipper/ui/about_dialog.py`: the `notice` label talks about FFmpeg and Qt only, and has no object name.
- `README.md` §Licences ends with "The licence for Clipper Pro's own code hasn't been chosen yet".

## Steps

1. **`LICENSE`**: copy `packaging/licenses/GPL-3.0.txt` byte for byte to the root.
2. **`pyproject.toml`**:
   - `license = "GPL-3.0-or-later"` and `license-files = ["LICENSE"]` under `[project]`;
   - `hatchling>=1.27`, which supports PEP 639;
   - no licence classifier, because PEP 639 forbids one alongside an SPDX `license`.
3. **`packaging/licenses/ClipperPro-NOTICE.txt`**:
   - the copyright line "Copyright (C) 2026 Sygnator";
   - the standard GPL notice ("version 3 … or (at your option) any later version", "WITHOUT ANY WARRANTY"), with pointers to GPL-3.0.txt and https://github.com/Sygnator/clipper-pro;
   - a "Name and logo" paragraph.
4. **`packaging/licenses/README.txt`**: add a first section, "Clipper Pro itself", that points to the NOTICE and GPL-3.0.txt.
5. **`about_dialog.py`**:
   - the notice starts with the GPL sentence;
   - `notice.setObjectName("aboutLicenceNotice")`;
   - run `scripts/translations.py update`, translate PL and EN with no `unfinished` left, then run `build`.
6. **`README.md` §Licences** gets the GPL statement, plus a "Name and logo" paragraph. **`REBUILD_PLAN.md` §10 q1** gets the answer. **`docs/release-checklist.md`**: the "licence chosen" item describes what now exists.
7. **Tests**:
   - new `tests/unit/test_licence.py`;
   - a notice assertion in `tests/ui/test_about_dialog.py`;
   - `clipperpro-notice.txt` added to `tests/integration/test_packaging.py::test_folder_build_layout`.

**Verify**: the common gate (`ruff check .`, `ruff format --check .`, `pyright`, `pytest -q`).

## Done criteria
- [ ] `LICENSE` is identical to `packaging/licenses/GPL-3.0.txt` (test).
- [ ] `pyproject.toml` `license == "GPL-3.0-or-later"` (test).
- [ ] About shows the GPL sentence in Polish and English, and the `.ts` files have 0 `type="unfinished"`.

## STOP conditions
- The owner asks for a no-sale clause on top of GPL. That's not possible (see above). Offer a source-available licence instead (Apache-2.0 + Commons Clause, or PolyForm Shield) and wait.

## Maintenance
- A new bundled component needs an entry in `packaging/licenses/README.txt`.
- Changing the copyright holder name means changing the NOTICE only.
