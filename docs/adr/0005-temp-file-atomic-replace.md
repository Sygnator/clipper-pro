# Write cuts to a temp file and commit with an atomic replace

FFmpeg writes to `<stem>.clipper-part<ext>` next to the final Output. The runner promotes it with `os.replace` only when the process exits 0, and deletes it on failure or cancel. The temp name keeps the real extension so FFmpeg still picks the right muxer. An existing file at the Output path is replaced only by a finished clip, and `-y` is safe because it only ever overwrites our own temp file. Cancelled and failed cuts leave nothing behind, which fixes BLUEPRINT §4's leftover partial files.
