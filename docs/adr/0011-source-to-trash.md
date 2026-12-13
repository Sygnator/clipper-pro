# Optionally move the source to the Recycle Bin after a successful cut

A tester said that once the wanted part is cut out, the source is junk, and removing it takes several steps; Explorer can't even delete it while the video is open, because the player holds the file. Others keep their sources, so from issue #17 on there is a box next to the Cut button, **Source to Recycle Bin** (Linux: **Source to trash**; its tooltip says the rest), and a setting that decides whether it starts ticked. It is off by default. **File → Close video (Ctrl+W)** releases the video on its own.

The safety rules: the file only ever goes to the Recycle Bin or the freedesktop trash (`QFile.moveToTrash`), never to `unlink` or `os.remove`, not even as a fallback when the trash fails. It moves only after a cut that succeeded, whose output exists as a file and is not the source. The decision is taken when the cut starts, so ticking the box during a cut changes nothing (the box is disabled then anyway). The app first releases the video (player, keyframe scan, thumbnails), then moves the file. A killed scan or thumbnail job can hold the file for a moment, so a failed move is retried 10 times, 300 ms apart, with timers on the event loop (ADR 0004). If it still fails, the source stays, the status line says so and an error dialog explains; the clip is never touched. Opening another file stops pending attempts.

## Considered options

- **Permanent delete:** not recoverable, and a wrong tick would lose the user's original video.
- **A "Delete source" button:** an extra step after every cut, and the player still holds the file unless the app closes the video first anyway.
- **On by default:** others keep their sources; moving a user's file must be a choice.
