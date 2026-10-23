# Drive FFmpeg as a CLI subprocess, not through libav bindings

All probing, cutting, thumbnails and keyframe scans run `ffmpeg`/`ffprobe` as separate processes (BLUEPRINT §7.1). Process isolation means a crash in a demuxer can't take the UI down, cancel is a kill, and FFmpeg's licence stays separate from ours because nothing links against it (see ADR 0003). The cost is parsing text output (`-progress pipe:1`, ffprobe JSON), which the pure `progress` and `probe` parsers own and the tests cover with real FFmpeg output.

## Considered options

- **PyAV / libav bindings:** finer control and no parsing, but GPL linkage, crashes in-process, and harder cancellation.
