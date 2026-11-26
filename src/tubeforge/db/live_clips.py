"""Live clipping tables: recordings (with a fenced lease), rolling-buffer segments, captures, creator profiles, moments."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from tubeforge.db.models import Base


class LiveRecorderRecord(Base):
    """One row per recorder process; its heartbeat is what the dashboard calls "recorder online"."""
    __tablename__ = "live_recorders"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    detail: Mapped[str | None] = mapped_column(String(300))


class LiveRecordingRecord(Base):
    __tablename__ = "live_recordings"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_ref: Mapped[str] = mapped_column(String(2000), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    creator_id: Mapped[str | None] = mapped_column(String(32), index=True)
    origin: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")  # manual | monitor
    # requested -> recording <-> reconnecting -> stopped | failed
    state: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    stop_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error: Mapped[str | None] = mapped_column(String(500))
    segment_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    lease_fence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    next_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    media_end: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)   # seconds of media recorded so far (gap-free timeline)
    gaps_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")      # [{"at": media seconds, "seconds": wall gap}]
    run_wall_start: Mapped[float | None] = mapped_column(Float)                    # epoch seconds when the current ffmpeg run began
    run_media_base: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    reconnects: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bytes_on_disk: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    analyzed_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=-1)     # last segment the automatic triggers have looked at
    analysis_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")     # what each trigger is really doing (on, delayed, unavailable and why)
    last_segment_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LiveCreatorRecord(Base):
    """A saved public channel and the operator's live-recording preferences (monitoring is opt-in per creator)."""
    __tablename__ = "live_creators"
    __table_args__ = (UniqueConstraint("owner_user_id", "channel_ref", name="uq_live_creator_channel"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    channel_ref: Mapped[str] = mapped_column(String(2000), nullable=False)
    account_group_id: Mapped[str | None] = mapped_column(String(64))   # an existing account (label only; nothing is posted)
    monitoring_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    prefs_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    # off | offline | recording | reconnecting | delayed | failed
    monitor_state: Mapped[str] = mapped_column(String(16), nullable=False, default="off")
    monitor_error: Mapped[str | None] = mapped_column(String(500))
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_recording_id: Mapped[str | None] = mapped_column(String(32))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_live_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    check_lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LiveSegmentRecord(Base):
    __tablename__ = "live_segments"
    recording_id: Mapped[str] = mapped_column(String(32), ForeignKey("live_recordings.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String(64), nullable=False)
    start_offset: Mapped[float] = mapped_column(Float, nullable=False)   # seconds on the recording's media timeline
    duration: Mapped[float] = mapped_column(Float, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LiveCaptureRecord(Base):
    __tablename__ = "live_captures"
    __table_args__ = (UniqueConstraint("owner_user_id", "request_key", name="uq_live_capture_request"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    recording_id: Mapped[str] = mapped_column(String(32), ForeignKey("live_recordings.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    request_key: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(String(300), nullable=False, default="manual")
    trigger_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")  # manual | loudness | phrase | chat
    seconds_requested: Mapped[int] = mapped_column(Integer, nullable=False)
    start_offset: Mapped[float] = mapped_column(Float, nullable=False)   # the selected moment, on the media timeline
    end_offset: Mapped[float] = mapped_column(Float, nullable=False)
    has_gap: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # waiting_segment -> queued -> assembling -> stored -> job_created | failed | cancelled
    state: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    error: Mapped[str | None] = mapped_column(String(500))
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    upload_id: Mapped[str | None] = mapped_column(String(32))
    job_id: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LiveTriggerRecord(Base):
    """An automatic moment the detectors found, kept until its capture exists so a restart cannot lose or repeat it.

    ``state``: pending -> captured | merged | suppressed | failed. ``(recording_id, kind, time_key)`` is unique, so a
    detector that replays a stretch of audio after a restart finds the same trigger again and it is stored once.
    """
    __tablename__ = "live_triggers"
    __table_args__ = (UniqueConstraint("recording_id", "kind", "time_key", name="uq_live_trigger_moment"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    recording_id: Mapped[str] = mapped_column(String(32), ForeignKey("live_recordings.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)          # loudness | phrase | chat
    event_time: Mapped[float] = mapped_column(Float, nullable=False)       # media seconds on the recording's timeline
    time_key: Mapped[int] = mapped_column(Integer, nullable=False)         # event_time in tenths of a second
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    capture_id: Mapped[str | None] = mapped_column(String(32))
    error: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
