"""Every live-clipping limit, read from Settings at the point of use (no restart)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from tubeforge.core import runtime_settings


def live_root() -> Path:
    """Recordings and capture staging live on the data volume, never the RAM-backed /tmp."""
    return Path(os.environ.get("TUBEFORGE_LIVE_ROOT") or "data/live")


@dataclass(frozen=True)
class LiveLimits:
    buffer_seconds: int
    max_buffer_bytes: int
    segment_seconds: int
    max_capture_seconds: int
    max_recordings: int
    retention_seconds: int
    min_free_bytes: int
    reconnect_attempts: int
    lease_seconds: int = 15


def current_limits() -> LiveLimits:
    value = runtime_settings.shared().value
    return LiveLimits(
        buffer_seconds=int(value("live_clips.buffer_minutes", 10)) * 60,
        max_buffer_bytes=int(value("live_clips.max_buffer_gb", 4)) * 1_000_000_000,
        segment_seconds=int(value("live_clips.segment_seconds", 4)),
        max_capture_seconds=min(int(value("live_clips.max_capture_seconds", 120)), int(value("clips.max_clip_seconds", 60))),  # the clip engine cuts no clip longer than this
        max_recordings=int(value("live_clips.max_recordings", 1)),
        retention_seconds=int(value("live_clips.retention_minutes", 60)) * 60,
        min_free_bytes=int(value("live_clips.min_free_gb", 5)) * 1_000_000_000,
        reconnect_attempts=int(value("live_clips.reconnect_attempts", 5)),
        lease_seconds=int(value("live_clips.lease_seconds", 15)),
    )
