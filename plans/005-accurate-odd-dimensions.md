# Plan 005: Accurate mode works on videos with odd width or height

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ede318b..HEAD -- src/clipper/core/ffmpeg/jobs.py tests/unit/test_jobs.py tests/support/media.py tests/integration/test_cut_accuracy.py`
> Plan 001 legitimately replaces jobs.py's `temp_path_for` definition with an
> import. Any other mismatch with the excerpts is a STOP condition.

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: bug
- **Planned at**: commit `ede318b`, 2026-10-23

## Why this matters

Accurate mode re-encodes to H.264 with `-pix_fmt yuv420p`. 4:2:0 chroma needs an even width and height, so libx264 rejects any odd-sized source (for example, a 1365×767 screen recording) with "width not divisible by 2". Every Accurate cut of such a file fails.

Adding a crop filter that trims at most one pixel column and one pixel row fixes it. For even sizes it changes nothing, and nothing is rescaled. VP9 (the `.webm` branch) handles odd sizes itself, so it stays untouched.

## Current state

- **`src/clipper/core/ffmpeg/jobs.py`**, lines 38–53:
  ```python
  def _accurate_codec_args(extension: str, options: CutOptions) -> list[str]:
      if extension == ".webm":
          return [
              "-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1",
              "-c:a", "libopus", "-b:a", "160k",
          ]  # fmt: skip
      video = [
          "-c:v", "libx264", "-preset", options.x264_preset, "-crf", str(options.x264_crf),
          "-pix_fmt", "yuv420p",
      ]  # fmt: skip
      if extension == ".avi":
          return [*video, "-c:a", "libmp3lame", "-b:a", "192k"]
      args = [*video, "-c:a", "aac", "-b:a", "192k"]
      if extension in (".mp4", ".mov", ".m4v"):
          args += ["-movflags", "+faststart"]
      return args
  ```
  The `# fmt: skip` comments keep argv lists readable, as flag/value pairs on one line. Keep that style.
- **`tests/unit/test_jobs.py`** checks argv with `contains_run(argv, [...])`, which looks for a sub-sequence, not exact equality. Adding a `-vf` pair therefore doesn't break `test_accurate_h264_defaults_and_options` (line ~152) or `test_accurate_mode_encoders_follow_output_container`.
- **`tests/support/media.py`** holds `Recipe` (line 86) and the `RECIPES` dict (line 114). Each recipe generates a synthetic video with lavfi `testsrc2` plus a sine tone. `Recipe` has `size: tuple[int, int] = SIZE` and `duration`. Integration tests get recipes through the `video(name)` fixture (`tests/integration/conftest.py`), which skips if an encoder in `needs` is missing.
- **`tests/integration/test_cut_accuracy.py`:** `cut(qtbot, tools, source, start, end, mode, output)` (line 23) probes, plans and runs a cut, asserts `SUCCEEDED`, and returns the output path. `media.video_stream(tools, path)` returns the ffprobe stream dict, with `width` and `height`.
- The FFmpeg filter expression (verified syntax): `crop=trunc(iw/2)*2:trunc(ih/2)*2`. The default x/y centre the crop, so for an odd size it drops at most one edge pixel per axis.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Lint | `uv run ruff check . && uv run ruff format --check .` | exit 0 |
| Types | `uv run pyright` | `0 errors` |
| Unit | `uv run pytest tests/unit/test_jobs.py -q` | all pass |
| Integration | `uv run pytest tests/integration/test_cut_accuracy.py -q` | all pass |
| Full | `uv run pytest -q` | all pass |
| Self-test | `uv run python -m clipper --self-test` | ends with `self-test OK` |

## Scope

**In scope:**
- `src/clipper/core/ffmpeg/jobs.py`
- `tests/unit/test_jobs.py`
- `tests/support/media.py` (add one recipe)
- `tests/integration/test_cut_accuracy.py`

**Out of scope:**
- the WebM/VP9 branch;
- Fast mode, which is a stream copy where filters don't apply;
- `CutOptions` (no new option);
- TEST_PLAN.md: §5.3 argv rules are unchanged, because the codec arguments still come after `-i`.

## Git workflow

- Current branch. **Do NOT commit or push.** The owner commits (GPG-signed).

## Steps

### Step 1: Add the crop to the H.264 branch

1. In `jobs.py`, add a module constant above `_accurate_codec_args`:
   ```python
   # yuv420p needs even dimensions; trims at most one pixel column/row, never rescales.
   EVEN_SIZE_FILTER = "crop=trunc(iw/2)*2:trunc(ih/2)*2"
   ```
2. Add `"-vf", EVEN_SIZE_FILTER,` to the `video` list, after the `-pix_fmt yuv420p` pair and still inside the `# fmt: skip` block.

**Verify**: `uv run pytest tests/unit/test_jobs.py -q` → all pass.

### Step 2: Unit tests

In `tests/unit/test_jobs.py`, near `test_accurate_h264_defaults_and_options`:
- `test_accurate_h264_crops_to_even_size` (`@pytest.mark.req("F15")`): for `.mp4`, `.mkv`, `.avi` and `.mov` in Accurate mode, `contains_run(job.argv, ["-vf", jobs.EVEN_SIZE_FILTER])`.
- `test_webm_and_fast_mode_have_no_crop` (`F15`, `F9`): `"-vf" not in job.argv` for Accurate `.webm`, and for Fast mode with `.mp4`.

**Verify**: `uv run pytest tests/unit/test_jobs.py -q` → all pass, including 2 new tests.

### Step 3: Integration test with a real odd-sized video

1. Add a recipe to `RECIPES` in `tests/support/media.py`:
   ```python
   # Odd frame size, which yuv420p H.264 can't encode without the even-size crop.
   "odd": Recipe(
       "odd", "mkv", "ffv1",
       ("-c:v", "ffv1", *_KEYINT, "-c:a", "aac"),
       ("ffv1", "aac"),
       duration=4.0,
       size=(161, 121),
   ),
   ```
2. In `tests/integration/test_cut_accuracy.py`, add `test_accurate_cut_of_odd_sized_video` (`@pytest.mark.req("F15")`):
   - `src = video("odd")`.
   - `out = cut(qtbot, tools, src, 1.0, 2.0, CutMode.ACCURATE, tmp_path / "odd.mp4")`.
   - Assert that `media.video_stream(tools, out)` has `width == 160` and `height == 120`.
   - Copy the existing `cut(...)` call style and the module's `CutMode` alias, whatever the module calls it.

**Verify**: `uv run pytest tests/integration/test_cut_accuracy.py -q -k odd` → 1 passed.

## Done criteria

- [ ] ruff (check and format) exits 0; `uv run pyright` reports `0 errors`
- [ ] `uv run pytest -q` exits 0, with 3 new tests passing
- [ ] `uv run python -m clipper --self-test` ends with `self-test OK`
- [ ] Only in-scope files changed, plus `plans/README.md`

## STOP conditions

- Generating the `odd` recipe fails, or the ffv1 encoder is missing from the vendored FFmpeg. Report the stderr. Don't switch the recipe to an even size.
- Any existing accuracy test (`test_accurate_cut_starts_on_the_requested_frame`) fails after Step 1. The crop must not shift frames; report it.
- The odd-size cut still fails with a libx264 error. Report the stderr tail.

## Maintenance notes

- If Phase 5 adds export presets with scaling, merge the scale into the same `-vf` chain (`scale=...,crop=...`). A second `-vf` overrides the first, so two flags must never coexist.
- Reviewer: check that the crop is applied only on the libx264 path.
