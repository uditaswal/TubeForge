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
    poll_seconds: int = 60
    offline_stop_seconds: int = 300
    auto_min_gap_seconds: int = 90
    auto_max_per_hour: int = 6
    moment_before_seconds: int = 20
    moment_after_seconds: int = 10
    loudness_hold_ms: int = 400
    analysis_backlog_seconds: int = 30
    analysis_budget_seconds: int = 20
    phrase_window_seconds: int = 20
    phrase_max_minutes_per_hour: int = 20
    chat_baseline_seconds: int = 120
    db_retry_seconds: int = 10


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
        poll_seconds=int(value("live_clips.poll_seconds", 60)),
        offline_stop_seconds=int(value("live_clips.offline_stop_minutes", 5)) * 60,
        auto_min_gap_seconds=int(value("live_clips.auto_min_gap_seconds", 90)),
        auto_max_per_hour=int(value("live_clips.auto_max_per_hour", 6)),
        moment_before_seconds=int(value("live_clips.moment_before_seconds", 20)),
        moment_after_seconds=int(value("live_clips.moment_after_seconds", 10)),
        loudness_hold_ms=int(value("live_clips.loudness_hold_ms", 400)),
        analysis_backlog_seconds=int(value("live_clips.analysis_backlog_seconds", 30)),
        analysis_budget_seconds=int(value("live_clips.analysis_budget_seconds", 20)),
        phrase_window_seconds=int(value("live_clips.phrase_window_seconds", 20)),
        phrase_max_minutes_per_hour=int(value("live_clips.phrase_max_minutes_per_hour", 20)),
        chat_baseline_seconds=int(value("live_clips.chat_baseline_seconds", 120)),
        db_retry_seconds=int(value("live_clips.db_retry_seconds", 10)),
    )
