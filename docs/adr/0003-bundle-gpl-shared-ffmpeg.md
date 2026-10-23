---
status: accepted
---

# Bundle BtbN's GPL shared FFmpeg build

Accurate mode re-encodes, and the best encoders for it (libx264, libx265) are GPL. We ship BtbN's `gpl-shared` build of the FFmpeg 8.1 release branch in an `ffmpeg/` folder next to the app. It is pinned by tag and SHA-256 in `scripts/fetch_ffmpeg.py`. This departs from BLUEPRINT §7.4, which suggests an LGPL build. The shared build is about half the size of two static executables, and it runs only as a separate program (ADR 0002), so Clipper Pro's own code isn't a derivative work.

## Consequences

- Every release ships the GPL text, FFmpeg's `LICENSE`, the exact build tag and a written source offer (REBUILD_PLAN §8.4).
- Qt Multimedia ships its own LGPL FFmpeg DLLs. Ours stay in `ffmpeg/` and are never loaded into the app process (REBUILD_PLAN §8.5).
- BtbN prunes old autobuild tags, so the pin has to be bumped when its URL disappears. The script's docstring says how.

## Considered options

- **LGPL build plus the native `mpeg4`/AAC encoders:** simpler licensing, but noticeably worse Accurate-mode quality. This is the fallback if GPL distribution becomes a problem.
