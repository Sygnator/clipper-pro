# Several clips from one Source go through a Cut queue of snapshots

Issue #1: to get five clips out of a long recording, the user repeated the whole cycle (Range, Output name, Cut, wait) five times. The editor stays a draft, and **Add to queue** takes a snapshot of its Range as a Queued cut, so the single Cut is unchanged. Each Queued cut is named `clip_NN_<source name>`; NN is given once and never reused.

The Cut queue lives in the Session, in memory only. It is lost when another Source is opened or the app quits, so the app asks first when entries are not yet cut.

**Cut all** cuts the pending entries one at a time through the same CutRunner, each with its own temp file (ADR 0005). A failure does not stop the run: the entry is marked failed and the next one starts. Cancel stops the current entry and skips the rest. The source goes to the Recycle Bin only when every entry of the run was saved, decided when the run starts (ADR 0011).

The whole queue has one folder. It follows the Output field's folder until the user picks one, and an optional new subfolder named after the Source can be added. Overlapping entries are allowed and drawn in one lane on the timeline.

## Considered options

- **The editor edits the selected entry live:** changes the single Cut for everyone.
- **Stop the run at the first failure:** one bad entry would cost the rest.
- **Keep the queue across restarts:** needs a file format and stale-path handling for a list that is quick to rebuild.
- **A folder per entry:** clips would scatter as the Output field changes.
- **Several lanes for overlaps:** the timeline grows with every overlap.
- **Join the ranges into one file (cut list):** a different feature with its own Fast-mode keyframe problems; may come later as its own issue.
