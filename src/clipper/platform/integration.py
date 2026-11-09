"""What the Settings check knows about a file-manager menu entry, on any OS."""

from __future__ import annotations

from enum import Enum


class IntegrationStatus(Enum):
    NOT_REGISTERED = "not_registered"
    REGISTERED = "registered"
    STALE = "stale"  # partly there, or pointing at another copy of the app
