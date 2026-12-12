# Plan 025: The pinned FFmpeg build is a month-end BtbN autobuild that stays downloadable

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When done, update the status row for this plan
> in `plans/README.md`, unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 56c328b..HEAD -- scripts/fetch_ffmpeg.py packaging/licenses/FFmpeg-source-offer.txt`
> If either file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: dx
- **Planned at**: commit `56c328b`, 2026-11-09
- **Issue**: #7

## Why this matters

`scripts/fetch_ffmpeg.py` downloads one pinned BtbN FFmpeg build, checked by SHA-256, for CI, the release workflow and every developer checkout. The pinned tag `autobuild-2026-10-22-13-06` has **already been deleted** by BtbN. BtbN prunes daily autobuilds after a couple of weeks but keeps the **last autobuild of every month** (the release list shows month-end tags back to `autobuild-2024-12-31-13-02`). CI only passes today because `vendor/ffmpeg` is restored from the Actions cache. Any cache miss fails: a new runner OS, the cache evicted, or the Linux release job of plan 028. Pinning a month-end build fixes this for about a year. The Linux AppImage (issue #7, plans 026–028) needs this first.

## Current state

- `scripts/fetch_ffmpeg.py`: downloads, verifies and unpacks the pinned build into `vendor/ffmpeg`. The pin (lines 40–50):

  ```python
  TAG = "autobuild-2026-10-22-13-06"
  BUILD = {
      "win32": Asset(
          "ffmpeg-n8.1.3-23-g5c4f5744cd-win64-gpl-shared-8.1.zip",
          "da8e09a49faf8eb45dd41bf11d04ab49816df42b72c0850c65843a31f81d2b70",
      ),
      "linux": Asset(
          "ffmpeg-n8.1.3-23-g5c4f5744cd-linux64-gpl-shared-8.1.tar.xz",
          "3987e33e8ce0f7b2483c5c161cc2391525d27a0d7ab633861a478142ebe0d15e",
      ),
  }
  ```

  Its docstring (lines 1–12) says: *"BtbN prunes old autobuild releases. When the pinned URL starts returning 404, pick a newer `autobuild-*` tag … and update BUILD below in one commit."*
- `gh release view autobuild-2026-10-22-13-06 -R BtbN/FFmpeg-Builds` → `release not found` (checked 2026-11-09).
- The replacement, a month-end tag, was read from GitHub on 2026-11-09 with `gh release view autobuild-2026-10-31-12-59 -R BtbN/FFmpeg-Builds --json assets`:
  - `ffmpeg-n8.1.3-27-g8dca1586f4-win64-gpl-shared-8.1.zip`: `sha256:3adc00b67118a8c4bdd6624a000e139df283b1eeb8b126fcec4849bd5b778dd4`
  - `ffmpeg-n8.1.3-27-g8dca1586f4-linux64-gpl-shared-8.1.tar.xz`: `sha256:202fe67679a0860b155817a0907ffcc5c1ea82e186acaa21cb87d307f54fd59a`
- `packaging/licenses/FFmpeg-source-offer.txt` quotes the old build as an example (lines 5–6 and 13–14): `"autobuild-2026-10-22-13-06/ffmpeg-n8.1.3-23-g5c4f5744cd-win64-gpl-shared-8.1.zip"` and `"g5c4f5744cd" means commit 5c4f5744cd`.
- CI's FFmpeg cache key is `ffmpeg-${{ runner.os }}-${{ hashFiles('scripts/fetch_ffmpeg.py') }}` (`.github/workflows/ci.yml`), so editing the script forces a fresh download. That is the real test of this plan.

## Commands you will need

`uv` is not installed on the owner's machine; run everything through the venv (from `CLAUDE.md`).

| Purpose | Command | Expected on success |
|---|---|---|
| Check that the tag still exists | `gh release view autobuild-2026-10-31-12-59 -R BtbN/FFmpeg-Builds --json assets -q '.assets[] \| select(.name \| test("(linux64\|win64)-gpl-shared-8.1")) \| "\(.name) \(.digest)"'` | the two lines above |
| Fetch | `.venv\Scripts\python.exe scripts\fetch_ffmpeg.py --force` | ends with `Installed into …vendor\ffmpeg: ffmpeg version n8.1.3-27-g8dca1586f4 …` |
| Lint | `.venv\Scripts\python.exe -m ruff check .` and `.venv\Scripts\python.exe -m ruff format --check .` | exit 0 |
| Types | `.venv\Scripts\python.exe -m pyright --pythonpath .venv/Scripts/python.exe` | `0 errors` |
| Tests | `.venv\Scripts\python.exe -m pytest -q` | all pass |
| Self-test | `.venv\Scripts\python.exe -m clipper --self-test` | ends with `self-test OK` |

## Scope

**In scope**:
- `scripts/fetch_ffmpeg.py`: `TAG`, `BUILD` and the docstring.
- `packaging/licenses/FFmpeg-source-offer.txt`: the example build name and commit.

**Out of scope**:
- Any other change to `fetch_ffmpeg.py` (download, unpack, `kept()`): the Linux plans rely on its current layout (`bin/` plus `lib/*.so*`).
- `.github/workflows/*`: the cache key already follows the script's hash.
- Moving to FFmpeg 8.2 or another branch: the pin stays on the `8.1` release branch.

## Git workflow

- Branch: `chore/repin-ffmpeg` (or the Linux branch `feature/7-linux-appimage` if the reviewer says so).
- Do NOT commit, push or open a PR. The owner makes GPG-signed commits. Leave the changes in the working tree.

## Steps

### Step 1: Confirm the month-end tag and its digests

Run the "Check that the tag still exists" command.

**Verify**: it prints exactly the two asset names and digests listed in "Current state". If not, see the STOP conditions.

### Step 2: Update the pin

In `scripts/fetch_ffmpeg.py` set:

```python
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
```

Replace the docstring's last paragraph with:

```
BtbN prunes its daily autobuilds after a few weeks but keeps the last autobuild of each
month. Pin a month-end tag (``autobuild-YYYY-MM-<last day>-…``) so the URL keeps working.
To move the pin, run ``gh release view <tag> -R BtbN/FFmpeg-Builds --json assets``, copy the
two asset names and their digests, and update BUILD below in one commit.
```

**Verify**: `.venv\Scripts\python.exe -m ruff check scripts/fetch_ffmpeg.py` → exit 0.

### Step 3: Download it

Run `.venv\Scripts\python.exe scripts\fetch_ffmpeg.py --force`.

**Verify**: exit 0, and `vendor\ffmpeg\BUILD.txt` contains `autobuild-2026-10-31-12-59/ffmpeg-n8.1.3-27-g8dca1586f4-win64-gpl-shared-8.1.zip`.

### Step 4: Update the source offer's example

In `packaging/licenses/FFmpeg-source-offer.txt`, replace `autobuild-2026-10-22-13-06/ffmpeg-n8.1.3-23-g5c4f5744cd-win64-gpl-shared-8.1.zip` with `autobuild-2026-10-31-12-59/ffmpeg-n8.1.3-27-g8dca1586f4-win64-gpl-shared-8.1.zip`, and `"g5c4f5744cd" means commit 5c4f5744cd` with `"g8dca1586f4" means commit 8dca1586f4`. Keep the line wrapping within 92 characters, as in the rest of the file.

**Verify**: `git grep -n "5c4f5744cd\|2026-10-22" -- scripts packaging` → no output.

### Step 5: Run the gate

Run Lint, Types, Tests and Self-test from the table.

**Verify**: all as expected. The self-test prints the `vendor\ffmpeg\bin` paths.

## Test plan

No new tests: this changes data, not code. The proof is a cold download (step 3) plus the full suite and the self-test against the new binaries. CI on the PR re-downloads on both OSes, because the cache key changes.

## Done criteria

- [ ] `git grep -n "autobuild-2026-10-22" -- scripts packaging` → no output
- [ ] `vendor\ffmpeg\BUILD.txt` names `autobuild-2026-10-31-12-59`
- [ ] ruff check, ruff format --check, pyright (0 errors) and pytest all pass; `--self-test` prints `self-test OK`
- [ ] `git status` shows only `scripts/fetch_ffmpeg.py` and `packaging/licenses/FFmpeg-source-offer.txt` modified
- [ ] `plans/README.md` status row updated

## STOP conditions

- Step 1 prints different names or digests, or `release not found`. Don't pick another tag yourself; report what `gh release list -R BtbN/FFmpeg-Builds --limit 40` shows.
- The download's SHA-256 doesn't match (the script prints `SHA-256 mismatch`).
- A test that passed before the change fails after it. That would mean a behaviour change between 8.1.3-23 and 8.1.3-27.

## Maintenance notes

- Month-end tags are kept for at least 23 months (the oldest seen is `autobuild-2024-12-31-13-02`), so the next forced move is about a year away. Moving sooner is only needed for an FFmpeg security fix.
- Every release ships `FFmpeg-BUILD.txt` with this tag; the GPL source offer depends on BtbN keeping it, which month-end tags make likely. Mirroring the archive into this repo's own releases would remove that dependency; it is not planned.
