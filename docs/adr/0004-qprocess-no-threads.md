# QProcess for every external process; no Python threads

The legacy app started FFmpeg with `subprocess` and read its pipes on worker threads, then hopped back to Tk with `after(0)`. That design caused the cp1250 decode crash, a pipe-fill hang and the race behind the false "error" on cancel (BLUEPRINT §4). Now every process is a `QProcess`, whose output arrives as bytes through signals on the UI thread, so there is no thread synchronisation to get wrong. `tests/unit/test_architecture.py` forbids importing `subprocess`, `threading`, `multiprocessing` and `concurrent` anywhere in `src/clipper`.

## Consequences

- Output decoding (UTF-8 with `errors="replace"`) and line buffering live in the pure parsers, not in the process wrapper.
- Windows console suppression relies on QProcess's default for GUI apps. The fallback is `setCreateProcessArgumentsModifier` with `CREATE_NO_WINDOW`, checked on the frozen build in Phase 4.
