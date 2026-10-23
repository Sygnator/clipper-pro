# Typed times never clamp against each other; an invalid Range blocks Cut

The legacy app clamped the start against the *old* end (and vice versa) as each field was applied, so typing both times could give the wrong Range depending on order (BLUEPRINT §4). `Session.set_start` and `set_end` clamp only to [0, duration]. An inverted or empty Range is reported as `Problem.EMPTY_RANGE`: the fields show an error state and Cut is disabled until the user fixes it. Timeline handles still can't cross, because the drag constraint keeps them one frame apart. That rule belongs to the widget, not the model.

## Considered options

- **Swap or clamp silently:** less friction, but it hides the user's mistake and was the source of the original bug.
