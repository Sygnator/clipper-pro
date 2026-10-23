# Plan 004: Output paths are resolved next to the source and validated before cutting

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report; do not improvise. When you finish, update this plan's status row in
> `plans/README.md`.
>
> **Drift check (run first)**: `git diff --stat ede318b..HEAD -- src/clipper/core/session.py src/clipper/ui/main_window.py tests/unit/test_session.py tests/ui/test_main_window.py src/clipper/i18n TEST_PLAN.md`
> Plan 001 legitimately changes `session.py` (adds `temp_path_for` and an
> extra `is_same_file` clause in `problems()`). Plans 002 and 003 legitimately
> change `main_window.py`. Any other mismatch is a STOP condition.

## Status

- **Priority**: P1 (becomes critical in Phase 4)
- **Effort**: S
- **Risk**: LOW
- **Depends on**: plans/001-protect-source-from-temp-collision.md (both edit `Session.problems()`)
- **Category**: bug
- **Planned at**: commit `ede318b`, 2026-10-23

## Why this matters

Three related problems with the typed output path:

1. **A relative path resolves against the process's working directory.** If the user types `clip.mp4`, the Session stores `Path("clip.mp4")` and FFmpeg writes it to the current directory. In dev that is the repo. In the frozen app, which Phase 4 launches from Explorer, it is the exe folder or `C:\Windows\System32`. The clip lands in an unexpected place or fails with "permission denied". The source/output collision check also resolves against the wrong folder.
2. **A folder as the output** (e.g. `C:\Videos`):
   - `final_output.exists()` is true, so the app asks "Videos already exists. Replace it?".
   - After Yes, FFmpeg writes `C:\Videos.clipper-part`, which has no extension, and fails with "Unable to choose an output format".
3. **A name with no extension** (`clip`) fails the same cryptic way, but only after the user has clicked Cut.

After this plan:
- relative paths are taken as relative to the source video's folder;
- a folder or a missing extension is a `Problem`, so Cut is disabled and the reason appears in the red problem label, just like the existing "The end must be after the start."

## Current state

- **`src/clipper/core/session.py`** (pure; it must not import Qt or `clipper.core.ffmpeg`):
  - `Problem` enum (lines 25–31):
    ```python
    class Problem(Enum):
        """Why the Session can't be cut right now. The UI turns these into messages."""

        NO_SOURCE = "no_source"
        EMPTY_RANGE = "empty_range"
        NO_OUTPUT = "no_output"
        OUTPUT_IS_SOURCE = "output_is_source"
    ```
  - `problems()` (lines 124–134; after plan 001 the `elif` also checks the temp path):
    ```python
    if self._output is None or not str(self._output).strip():
        found.append(Problem.NO_OUTPUT)
    elif is_same_file(self._output, self._source) ...:
        found.append(Problem.OUTPUT_IS_SOURCE)
    return found
    ```
- **`src/clipper/ui/main_window.py`:**
  - `_commit_output` (lines 421–427):
    ```python
    def _commit_output(self) -> None:
        if not self.output_edit.isModified():
            return
        self.output_edit.setModified(False)
        text = self.output_edit.text().strip().strip('"')
        self.session.set_output(Path(text).expanduser() if text else None)
        self._refresh()
    ```
  - `_problem_text` (lines 610–616) maps every `Problem` to a translated message with a dict literal. **Every enum member must have an entry**, or a `KeyError` follows.
- **Unknown but non-empty extensions are allowed on purpose.** `tests/unit/test_jobs.py` plans a cut to `.ts` ("unknown containers fall back to H.264 + AAC"). Do **not** restrict outputs to `VIDEO_EXTENSIONS`.
- **TEST_PLAN.md §5.2:**
  - lists `Problem.{NO_SOURCE, EMPTY_RANGE, NO_OUTPUT, OUTPUT_IS_SOURCE}`;
  - says `problems()` returns "any of `EMPTY_RANGE` … `NO_OUTPUT` and `OUTPUT_IS_SOURCE`, in that order".
- **Test exemplars:**
  - `tests/unit/test_session.py::test_output_equal_to_source_is_a_problem` (fixtures `loaded` and `source`);
  - `tests/ui/test_main_window.py::test_typed_output_path` (uses the `commit(edit, text)` helper, which types and presses Enter).
- **Translations:** the same procedure as in the other UI plans. Run `uv run python scripts/translations.py update`, then fill in the new entries in `src/clipper/i18n/clipper_pl.ts`, which must be complete, and `clipper_en.ts`, where each translation equals its source.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Lint | `uv run ruff check . && uv run ruff format --check .` | exit 0 |
| Types | `uv run pyright` | `0 errors` |
| Focused | `uv run pytest tests/unit/test_session.py tests/unit/test_jobs.py tests/ui -q` | all pass |
| Catalogues | `uv run python scripts/translations.py update` | exit 0 |
| Full | `uv run pytest -q` | all pass |

## Scope

**In scope:**
- `src/clipper/core/session.py`
- `src/clipper/ui/main_window.py` (`_commit_output` and `_problem_text` only)
- `tests/unit/test_session.py`
- `tests/ui/test_main_window.py`
- `src/clipper/i18n/clipper_pl.ts`
- `src/clipper/i18n/clipper_en.ts`
- `TEST_PLAN.md` (§5.2)

**Out of scope:**
- `jobs.py` and `runner.py`: once `problems()` refuses these outputs, `plan_cut` never sees them.
- `dialogs.py`: the Save-as dialog already returns absolute paths with an extension.
- Auto-appending an extension: rejected. Silent renaming surprises users. Show a problem instead.

## Git workflow

- Current branch. **Do NOT commit or push.** The owner commits (GPG-signed).

## Steps

### Step 1: New problems in the Session

1. Add `OUTPUT_IS_FOLDER = "output_is_folder"` and `OUTPUT_HAS_NO_EXTENSION = "output_has_no_extension"` to `Problem`, after `NO_OUTPUT`.
2. Extend the output branch in `problems()` into one `elif` chain, so that at most one output problem is reported:
   ```python
   if self._output is None or not str(self._output).strip():
       found.append(Problem.NO_OUTPUT)
   elif self._output.is_dir():
       found.append(Problem.OUTPUT_IS_FOLDER)
   elif not self._output.suffix:
       found.append(Problem.OUTPUT_HAS_NO_EXTENSION)
   elif <existing OUTPUT_IS_SOURCE condition, unchanged>:
       found.append(Problem.OUTPUT_IS_SOURCE)
   ```

**Verify**: `uv run pyright` → `0 errors`, and `uv run pytest tests/unit -q` → all pass.

### Step 2: The UI resolves relative paths and names the new problems

1. In `_commit_output`, replace the `set_output` line with:
   ```python
   path = Path(text).expanduser() if text else None
   if path is not None and not path.is_absolute() and self.session.source is not None:
       path = self.session.source.parent / path  # relative to the video, not the process
   self.session.set_output(path)
   ```
2. In `_problem_text`, add:
   - `Problem.OUTPUT_IS_FOLDER: self.tr("The output is a folder. Add a file name, such as clip.mp4.")`
   - `Problem.OUTPUT_HAS_NO_EXTENSION: self.tr("Add a file extension to the output, such as .mp4.")`

**Verify**: `uv run pytest tests/ui/test_main_window.py -q` → all pass.

### Step 3: Translations

1. Run `uv run python scripts/translations.py update`.
2. Fill in the Polish translations:
   - "The output is a folder. Add a file name, such as clip.mp4." → `Wskazano folder. Dopisz nazwę pliku, np. klip.mp4.`
   - "Add a file extension to the output, such as .mp4." → `Dodaj rozszerzenie pliku, np. .mp4.`
3. Fill in the English identity translations.
4. Remove `type="unfinished"` from every new entry.

**Verify**: `uv run pytest tests/ui/test_i18n.py -q` → all pass.

### Step 4: Tests and TEST_PLAN §5.2

1. Write the tests below.
2. Update §5.2 as follows:
   - Extend the `Problem` list with `OUTPUT_IS_FOLDER` and `OUTPUT_HAS_NO_EXTENSION`.
   - State the order: `EMPTY_RANGE`, then at most one of `NO_OUTPUT` / `OUTPUT_IS_FOLDER` / `OUTPUT_HAS_NO_EXTENSION` / `OUTPUT_IS_SOURCE`.
   - Add one line under §5.5: "A relative output path is resolved against the source folder."

**Verify**: `uv run pytest -q` → all pass.

## Test plan

**In `tests/unit/test_session.py`:**
- `test_output_folder_is_a_problem` (`@pytest.mark.req("F8")`): `loaded.set_output(source.parent)` → `problems() == [Problem.OUTPUT_IS_FOLDER]`.
- `test_output_without_extension_is_a_problem` (`F8`): `loaded.set_output(source.parent / "clip")` → `problems() == [Problem.OUTPUT_HAS_NO_EXTENSION]`.
- `test_unknown_extension_is_allowed` (`F8`): `loaded.set_output(source.parent / "clip.ts")` → `problems() == []`.

**In `tests/ui/test_main_window.py`**, next to `test_typed_output_path`:
- `test_relative_output_is_next_to_the_source` (`F8`): `src = h.load()`; `commit(h.child("outputEdit"), "klip.mp4")` → `h.session.output == src.parent / "klip.mp4"`.
- `test_output_folder_disables_cut_with_a_reason` (`F8`):
  - `commit(h.child("outputEdit"), str(h.tmp))`.
  - `not h.child("cutButton").isEnabled()`.
  - `h.child("problemLabel").text() != ""`.

## Done criteria

- [ ] ruff (check and format) exits 0; `uv run pyright` reports `0 errors`
- [ ] `uv run pytest -q` exits 0, with 5 new tests passing and the Polish catalogue complete
- [ ] Manual check:
  1. Load a video and type `clip.mp4` into "Output file", then press Enter. The field shows the full path in the video's folder.
  2. Type the folder path. Cut is disabled and the red hint explains why.
- [ ] Only in-scope files changed, plus `plans/README.md`

## STOP conditions

- Plan 001 has not been applied: `problems()` has no temp-path clause. Do 001 first.
- An existing test relies on a relative output staying relative (for example, `test_relative_paths_are_resolved` for the source path behaves differently from what you expect). Report it; don't edit that test.
- `is_dir()` on a path on a disconnected network drive hangs the UI noticeably in a manual check. Report it; a cache may be needed.

## Maintenance notes

- `problems()` now touches the disk for one more `stat` (`is_dir`). It runs on every Session change, including handle drags. That's fine on local disks. If stuttering shows up on network shares, cache the output checks in `set_output`/`load` (this was considered and deferred in `plans/README.md`).
- Phase 5's "default output folder" setting must produce absolute paths.
