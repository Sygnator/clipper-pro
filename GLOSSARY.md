# Clipper Pro

A desktop tool that trims one video at a time by driving the FFmpeg CLI. These are the words the code, tests and docs use for its concepts.

## Language

### Editing

**Source**:
The video file being trimmed. The app reads it and never writes to it.
_Avoid_: input, original, file

**Session**:
The in-memory state for one Source: its media info, Range, Output and Cut mode. Every view reads from it.
_Avoid_: project, document, state

**Range**:
The in-point (start) and out-point (end) in seconds, with 0 ≤ start < end ≤ duration.
_Avoid_: selection, segment, clip range

**Playhead**:
The current playback position, which is independent of the Range.
_Avoid_: cursor, position marker

**Keyframe**:
A frame that decodes without reference to earlier frames. Fast cuts can start only on one.
_Avoid_: I-frame, sync point

**Effective start**:
Where a Fast cut actually begins: the last Keyframe at or before the in-point. It is unknown until the Keyframes are found, and an Accurate cut has none, because it begins at the in-point.
_Avoid_: real start, snapped start

**Keyframe lead**:
How much earlier than the in-point a Fast cut begins (in-point minus Effective start). Below 1 ms it counts as none.
_Avoid_: preroll, offset

### Cutting

**Cut mode**:
Either *Fast* (stream copy: lossless and Keyframe-aligned) or *Accurate* (re-encode: frame-exact).
_Avoid_: copy mode, re-encode mode, quality

**Cut job**:
One planned FFmpeg invocation that produces one Output from a Session.
_Avoid_: task, export, command

**Output**:
The clip file a Cut job produces. It is written to a temp file first and only replaces the final path once the job succeeds.
_Avoid_: target, destination, result file

**Cut queue**:
The Queued cuts planned for one Source, kept in the Session. Cut all cuts the ones not yet done, one after another, each into its own file in one folder. It is lost when another Source is opened.
_Avoid_: batch, playlist, cut list (a cut list would join ranges into one file)

**Queued cut**:
One entry of the Cut queue: a snapshot of a Range, a file name (`clip_NN_<source name>`, NN given when it is added and never changed) and a state: pending, done or failed.
_Avoid_: clip, item, segment

**Problem**:
A reason the current Session can't be cut, such as an empty Range or an Output that is the Source.
_Avoid_: validation error, warning

### Preferences

**Default cut mode**:
The Cut mode a new app start begins with. Opening another Source keeps whatever mode is selected.
_Avoid_: preferred mode, startup mode

**Theme**:
The app's colours: *light*, *dark* or *system* (follows the operating system while the app runs). Switching applies at once.
_Avoid_: skin, style, colour scheme

### Installation

**Portable mode**:
The mode in which settings, cache and logs live next to the executable. It is on when a `settings.ini` file sits beside the exe.
_Avoid_: standalone, USB mode

**App dir**:
The folder holding the executable (frozen build) or the repository root (dev run). Bundled FFmpeg is looked up under it.
_Avoid_: install dir, base path

**Applications-menu entry**:
The Linux counterpart of the Explorer integration: a `clipper-pro.desktop` file in `~/.local/share/applications`, written from Settings, that puts Clipper Pro in the applications menu and in "Open with" for video files. It names the `.AppImage` file.
_Avoid_: shortcut, launcher, desktop integration
