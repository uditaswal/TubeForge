"""Recordings, fenced recording leases, the rolling buffer, pins and idempotent captures (all state is in the database).

Ownership fencing: a recorder may write a recording only while ``(lease_owner, lease_fence)`` is exactly what it was
given when it claimed the lease. Claiming bumps the fence, so a slow or resurrected process that lost its lease can
never write (segments, state or buffer deletes) over its successor. Every method the recorder uses to change a
recording takes the fence and does nothing (returns False) when it no longer matches.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from tubeforge.db.live_clips import LiveCaptureRecord, LiveRecorderRecord, LiveRecordingRecord, LiveSegmentRecord, LiveTriggerRecord
from tubeforge.live_clips.limits import LiveLimits, current_limits

ACTIVE = ("requested", "recording", "reconnecting")
OPEN_CAPTURE = ("waiting_segment", "queued", "assembling")
DONE_CAPTURE = ("stored", "job_created", "failed", "cancelled")
MIN_CAPTURE_SECONDS = 2.0
DEDUPE_OVERLAP = 0.9
DOUBLE_CLICK_SECONDS = 3.0
ASSEMBLY_ATTEMPTS = 3
RECORDER_ONLINE_SECONDS = 20


class LiveError(Exception):
    status = 400


class LiveNotFound(LiveError):
    status = 404


class LiveConflict(LiveError):
    status = 409


class LiveInvalid(LiveError):
    status = 422


class LiveBusy(LiveError):
    """The database stayed locked for the whole retry window; the step is tried again later and the status says so."""
    status = 503


@dataclass(frozen=True)
class Claim:
    recording_id: str
    fence: int


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class LiveStore:
    def __init__(self, session_factory: sessionmaker[Session], root: Path, *, clock: Callable[[], float] = time.time) -> None:
        self.sessions, self.root, self.clock = session_factory, Path(root), clock
        (self.root / "recordings").mkdir(parents=True, exist_ok=True)
        (self.root / "captures").mkdir(parents=True, exist_ok=True)

    def now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), UTC)

    def recording_dir(self, recording_id: str) -> Path:
        return self.root / "recordings" / recording_id

    # ---- recorder presence ----------------------------------------------------------------------------------
    def heartbeat(self, recorder_id: str, started_at: datetime, detail: str | None = None) -> None:
        now = self.now()
        with self.sessions.begin() as db:
            row = db.get(LiveRecorderRecord, recorder_id)
            if row is None:
                db.add(LiveRecorderRecord(id=recorder_id, heartbeat_at=now, started_at=started_at, detail=detail))
            else:
                row.heartbeat_at, row.detail = now, detail
            db.execute(delete(LiveRecorderRecord).where(LiveRecorderRecord.heartbeat_at < now - timedelta(days=1)))

    def recorder_online(self) -> bool:
        with self.sessions() as db:
            latest = db.scalar(select(func.max(LiveRecorderRecord.heartbeat_at)))
        latest = _utc(latest)
        return latest is not None and (self.now() - latest).total_seconds() <= RECORDER_ONLINE_SECONDS

    # ---- operator side: recordings --------------------------------------------------------------------------
    def create_recording(self, owner: str, source_ref: str, provider: str, title: str, *, creator_id: str | None = None, origin: str = "manual",
                         limits: LiveLimits | None = None) -> dict[str, Any]:
        limits = limits or current_limits()
        now = self.now()
        with self.sessions.begin() as db:
            same = db.scalar(select(LiveRecordingRecord).where(LiveRecordingRecord.source_ref == source_ref, LiveRecordingRecord.state.in_(ACTIVE),
                                                               LiveRecordingRecord.stop_requested.is_(False)))
            if same is not None:  # a repeated or racing start for the same source is the same recording
                return self._view(db, same) | {"deduplicated": True}
            active = db.scalar(select(func.count()).select_from(LiveRecordingRecord).where(LiveRecordingRecord.state.in_(ACTIVE))) or 0
            if active >= limits.max_recordings:
                raise LiveConflict(f"{active} recording(s) are already running; the limit is {limits.max_recordings} (Settings, Live clipping). Stop one first.")
            row = LiveRecordingRecord(id=uuid4().hex, owner_user_id=owner, source_ref=source_ref, provider=provider, title=title[:200] or "Live recording",
                                      creator_id=creator_id, origin=origin, state="requested", segment_seconds=limits.segment_seconds,
                                      created_at=now, updated_at=now)
            db.add(row)
            db.flush()
            view = self._view(db, row)
        self.recording_dir(view["id"]).mkdir(parents=True, exist_ok=True)
        return view | {"deduplicated": False}

    def request_stop(self, owner: str | None, recording_id: str) -> dict[str, Any]:
        with self.sessions.begin() as db:
            row = self._recording(db, owner, recording_id)
            if row.state in ACTIVE:
                row.stop_requested, row.updated_at = True, self.now()
            return self._view(db, row)

    def _recording(self, db: Session, owner: str | None, recording_id: str) -> LiveRecordingRecord:
        row = db.get(LiveRecordingRecord, recording_id) if recording_id and len(recording_id) == 32 else None
        if row is None or (owner is not None and row.owner_user_id != owner):
            raise LiveNotFound("recording not found")  # the same answer for a missing and a foreign recording
        return row

    def _view(self, db: Session, row: LiveRecordingRecord) -> dict[str, Any]:
        count, buffered, size = db.execute(select(func.count(), func.coalesce(func.sum(LiveSegmentRecord.duration), 0.0), func.coalesce(func.sum(LiveSegmentRecord.size_bytes), 0))
                                           .where(LiveSegmentRecord.recording_id == row.id)).one()
        captures = db.execute(select(LiveCaptureRecord.state, func.count()).where(LiveCaptureRecord.recording_id == row.id).group_by(LiveCaptureRecord.state)).all()
        return {"id": row.id, "title": row.title, "source": row.source_ref, "provider": row.provider, "origin": row.origin, "creator_id": row.creator_id,
                "state": row.state, "stop_requested": row.stop_requested, "error": row.error, "reconnects": row.reconnects,
                # an active recording whose lease has lapsed is not being recorded: its recorder is gone
                "recorder_alive": bool(row.lease_expires_at and _utc(row.lease_expires_at) > self.now()),
                "segments": int(count), "buffered_seconds": round(float(buffered), 2), "buffer_bytes": int(size), "media_seconds": round(row.media_end, 2),
                "gaps": json.loads(row.gaps_json or "[]"), "captures": {state: n for state, n in captures}, "analysis": json.loads(row.analysis_json or "{}"),
                "created_at": _utc(row.created_at).isoformat(), "last_segment_at": _utc(row.last_segment_at).isoformat() if row.last_segment_at else None}

    def get(self, owner: str | None, recording_id: str) -> dict[str, Any]:
        with self.sessions() as db:
            return self._view(db, self._recording(db, owner, recording_id))

    def list(self, owner: str | None, include_stopped: int = 10) -> list[dict[str, Any]]:
        with self.sessions() as db:
            query = select(LiveRecordingRecord).order_by(LiveRecordingRecord.created_at.desc())
            if owner is not None:
                query = query.where(LiveRecordingRecord.owner_user_id == owner)
            rows = list(db.scalars(query.limit(50)))
            keep = [row for row in rows if row.state in ACTIVE] + [row for row in rows if row.state not in ACTIVE][:include_stopped]
            return [self._view(db, row) for row in keep]

    # ---- recorder side: leases and fencing -----------------------------------------------------------------
    def claim_recordings(self, recorder_id: str, ttl_seconds: int) -> list[Claim]:
        """Claim every active recording whose lease is free or expired (or already ours), bumping its fence."""
        now, claims = self.now(), []
        expires = now + timedelta(seconds=ttl_seconds)
        with self.sessions() as db:
            candidates = db.execute(select(LiveRecordingRecord.id, LiveRecordingRecord.lease_fence).where(
                LiveRecordingRecord.state.in_(ACTIVE),
                or_(LiveRecordingRecord.lease_owner.is_(None), LiveRecordingRecord.lease_expires_at <= now, LiveRecordingRecord.lease_owner == recorder_id))).all()
        for recording_id, fence in candidates:
            with self.sessions.begin() as db:
                done = db.execute(update(LiveRecordingRecord).where(
                    LiveRecordingRecord.id == recording_id, LiveRecordingRecord.lease_fence == fence,
                    or_(LiveRecordingRecord.lease_owner.is_(None), LiveRecordingRecord.lease_expires_at <= now, LiveRecordingRecord.lease_owner == recorder_id))
                    .values(lease_owner=recorder_id, lease_fence=fence + 1, lease_expires_at=expires, updated_at=now)).rowcount
            if done == 1:
                claims.append(Claim(recording_id, fence + 1))
        return claims

    def renew(self, claim: Claim, recorder_id: str, ttl_seconds: int) -> bool:
        return self.fenced(claim, recorder_id, lease_expires_at=self.now() + timedelta(seconds=ttl_seconds))

    def release(self, claim: Claim, recorder_id: str) -> None:
        self.fenced(claim, recorder_id, lease_expires_at=self.now() - timedelta(seconds=1))

    def fenced(self, claim: Claim, recorder_id: str, **values: Any) -> bool:
        """Change the recording only if this recorder still holds the lease with this exact fence."""
        values.setdefault("updated_at", self.now())
        with self.sessions.begin() as db:
            return db.execute(update(LiveRecordingRecord).where(
                LiveRecordingRecord.id == claim.recording_id, LiveRecordingRecord.lease_owner == recorder_id,
                LiveRecordingRecord.lease_fence == claim.fence).values(**values)).rowcount == 1

    def snapshot(self, recording_id: str) -> dict[str, Any] | None:
        with self.sessions() as db:
            row = db.get(LiveRecordingRecord, recording_id)
            if row is None:
                return None
            return {"id": row.id, "state": row.state, "stop_requested": row.stop_requested, "provider": row.provider, "source_ref": row.source_ref,
                    "segment_seconds": row.segment_seconds, "next_seq": row.next_seq, "media_end": row.media_end, "run_media_base": row.run_media_base,
                    "run_wall_start": row.run_wall_start, "reconnects": row.reconnects, "gaps": json.loads(row.gaps_json or "[]"),
                    "title": row.title, "owner": row.owner_user_id, "creator_id": row.creator_id, "origin": row.origin}

    def register_segment(self, claim: Claim, recorder_id: str, *, seq: int, filename: str, start_offset: float, duration: float, size_bytes: int) -> bool:
        now = self.now()
        with self.sessions.begin() as db:
            ok = db.execute(update(LiveRecordingRecord).where(
                LiveRecordingRecord.id == claim.recording_id, LiveRecordingRecord.lease_owner == recorder_id, LiveRecordingRecord.lease_fence == claim.fence)
                .values(next_seq=seq + 1, media_end=start_offset + duration, last_segment_at=now, updated_at=now,
                        bytes_on_disk=LiveRecordingRecord.bytes_on_disk + size_bytes)).rowcount == 1
            if not ok:
                return False
            if db.get(LiveSegmentRecord, (claim.recording_id, seq)) is None:
                db.add(LiveSegmentRecord(recording_id=claim.recording_id, seq=seq, filename=filename, start_offset=start_offset, duration=duration,
                                         size_bytes=size_bytes, created_at=now))
            return True

    # ---- the rolling buffer --------------------------------------------------------------------------------
    def _pinned(self, db: Session, recording_id: str) -> list[tuple[float, float]]:
        return [(start, end) for start, end in db.execute(select(LiveCaptureRecord.start_offset, LiveCaptureRecord.end_offset).where(
            LiveCaptureRecord.recording_id == recording_id, LiveCaptureRecord.state.in_(OPEN_CAPTURE)))]

    def prune(self, claim: Claim, recorder_id: str, limits: LiveLimits) -> list[str]:
        """Delete the oldest segments beyond the buffer (seconds and bytes), never one a queued or running capture needs."""
        with self.sessions.begin() as db:
            row = db.get(LiveRecordingRecord, claim.recording_id)
            if row is None or row.lease_owner != recorder_id or row.lease_fence != claim.fence:
                return []
            pins = self._pinned(db, claim.recording_id)
            segments = list(db.scalars(select(LiveSegmentRecord).where(LiveSegmentRecord.recording_id == claim.recording_id).order_by(LiveSegmentRecord.seq)))
            seconds, size = sum(s.duration for s in segments), sum(s.size_bytes for s in segments)
            removed: list[str] = []
            for segment in segments:
                if seconds <= limits.buffer_seconds and size <= limits.max_buffer_bytes:
                    break
                if any(segment.start_offset < end and segment.start_offset + segment.duration > start for start, end in pins):
                    continue  # pinned: a capture still needs it
                seconds, size = seconds - segment.duration, size - segment.size_bytes
                removed.append(segment.filename)
                row.bytes_on_disk = max(0, row.bytes_on_disk - segment.size_bytes)
                db.delete(segment)
        directory = self.recording_dir(claim.recording_id)
        for name in removed:
            (directory / name).unlink(missing_ok=True)
        return removed

    def retention_purge(self, limits: LiveLimits) -> int:
        """Delete the buffer of recordings that stopped longer ago than the retention time and have no open capture."""
        cutoff, purged = self.now() - timedelta(seconds=limits.retention_seconds), 0
        with self.sessions() as db:
            stale = [row.id for row in db.scalars(select(LiveRecordingRecord).where(
                LiveRecordingRecord.state.in_(("stopped", "failed")), LiveRecordingRecord.stopped_at.is_not(None), LiveRecordingRecord.stopped_at < cutoff,
                LiveRecordingRecord.bytes_on_disk > 0))]
        for recording_id in stale:
            with self.sessions.begin() as db:
                if db.scalar(select(func.count()).select_from(LiveCaptureRecord).where(LiveCaptureRecord.recording_id == recording_id, LiveCaptureRecord.state.in_(OPEN_CAPTURE))):
                    continue
                db.execute(delete(LiveSegmentRecord).where(LiveSegmentRecord.recording_id == recording_id))
                db.execute(update(LiveRecordingRecord).where(LiveRecordingRecord.id == recording_id).values(bytes_on_disk=0))
            directory = self.recording_dir(recording_id)
            for path in directory.glob("*"):
                path.unlink(missing_ok=True)
            purged += 1
        return purged

    def disk_bytes(self, recording_id: str) -> int:
        directory = self.recording_dir(recording_id)
        return sum(p.stat().st_size for p in directory.glob("*") if p.is_file()) if directory.is_dir() else 0

    # ---- captures ------------------------------------------------------------------------------------------
    def create_capture(self, owner: str, recording_id: str, seconds: int, request_key: str, *, reason: str = "manual", trigger_kind: str = "manual",
                       limits: LiveLimits | None = None, end_offset: float | None = None) -> dict[str, Any]:
        """Save the last ``seconds`` of the recording. The same ``request_key`` (a retry) or a moment that already has a
        capture (a double click) returns that capture instead of making another."""
        limits = limits or current_limits()
        if not 2 <= seconds <= limits.max_capture_seconds:
            raise LiveInvalid(f"Choose between 2 and {limits.max_capture_seconds} seconds (Settings, Live clipping).")
        if not request_key or len(request_key) > 64:
            raise LiveInvalid("A request id is required so a repeated request makes one capture.")
        now = self.now()
        with self.sessions.begin() as db:
            recording = self._recording(db, owner if trigger_kind == "manual" else None, recording_id)
            owner = recording.owner_user_id if trigger_kind != "manual" else owner     # an automatic capture belongs to the recording's owner
            existing = db.scalar(select(LiveCaptureRecord).where(LiveCaptureRecord.owner_user_id == owner, LiveCaptureRecord.request_key == request_key))
            if existing is not None:
                return self._capture_view(existing) | {"deduplicated": True}
            first = db.scalar(select(func.min(LiveSegmentRecord.start_offset)).where(LiveSegmentRecord.recording_id == recording_id))
            if first is None:
                raise LiveConflict("Nothing has been recorded yet. Try again in a few seconds.")
            if end_offset is None:
                if recording.state in ACTIVE and recording.run_wall_start is not None:
                    end = min(recording.run_media_base + max(0.0, self.clock() - recording.run_wall_start), recording.media_end + recording.segment_seconds)
                else:
                    end = recording.media_end
            else:
                end = end_offset
            end = max(end, MIN_CAPTURE_SECONDS)
            start = max(first, end - seconds)
            if end - start < MIN_CAPTURE_SECONDS:
                raise LiveConflict("Not enough has been recorded to save yet. Try again in a few seconds.")
            for other in db.scalars(select(LiveCaptureRecord).where(LiveCaptureRecord.recording_id == recording_id, LiveCaptureRecord.state.not_in(("failed", "cancelled")))):
                overlap = max(0.0, min(end, other.end_offset) - max(start, other.start_offset))
                # the same moment (overlapping interval), or the same request again a moment later (a double click on a busy host:
                # the interval has drifted, but it is the same click)
                just_now = (now - _utc(other.created_at)).total_seconds() <= DOUBLE_CLICK_SECONDS and other.seconds_requested == seconds
                if other.trigger_kind == trigger_kind and (just_now or overlap >= DEDUPE_OVERLAP * min(end - start, other.end_offset - other.start_offset)):
                    return self._capture_view(other) | {"deduplicated": True}
            gaps = json.loads(recording.gaps_json or "[]")
            row = LiveCaptureRecord(id=uuid4().hex, recording_id=recording_id, owner_user_id=owner,
                                    request_key=request_key, reason=reason[:300], trigger_kind=trigger_kind, seconds_requested=seconds, start_offset=start,
                                    end_offset=end, has_gap=any(start < gap["at"] < end for gap in gaps),
                                    state="waiting_segment" if end > recording.media_end + 0.05 and recording.state in ACTIVE else "queued", created_at=now, updated_at=now)
            db.add(row)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                raise LiveConflict("That request was already saved.") from None
            return self._capture_view(row) | {"deduplicated": False}

    @staticmethod
    def _capture_view(row: LiveCaptureRecord) -> dict[str, Any]:
        return {"id": row.id, "recording_id": row.recording_id, "state": row.state, "reason": row.reason, "trigger": row.trigger_kind, "seconds_requested": row.seconds_requested,
                "start_offset": round(row.start_offset, 2), "end_offset": round(row.end_offset, 2), "seconds": round(row.end_offset - row.start_offset, 2),
                "has_gap": row.has_gap, "error": row.error, "upload_id": row.upload_id, "job_id": row.job_id, "attempts": row.attempts,
                "created_at": _utc(row.created_at).isoformat()}

    def get_capture(self, owner: str | None, capture_id: str) -> dict[str, Any]:
        with self.sessions() as db:
            row = db.get(LiveCaptureRecord, capture_id)
            if row is None or (owner is not None and row.owner_user_id != owner):
                raise LiveNotFound("capture not found")
            return self._capture_view(row)

    def list_captures(self, owner: str | None, recording_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self.sessions() as db:
            query = select(LiveCaptureRecord).order_by(LiveCaptureRecord.created_at.desc()).limit(limit)
            if owner is not None:
                query = query.where(LiveCaptureRecord.owner_user_id == owner)
            if recording_id:
                query = query.where(LiveCaptureRecord.recording_id == recording_id)
            return [self._capture_view(row) for row in db.scalars(query)]

    def cancel_capture(self, owner: str, capture_id: str) -> dict[str, Any]:
        with self.sessions.begin() as db:
            row = db.get(LiveCaptureRecord, capture_id)
            if row is None or row.owner_user_id != owner:
                raise LiveNotFound("capture not found")
            if row.state in ("waiting_segment", "queued"):
                row.state, row.updated_at = "cancelled", self.now()
            elif row.state == "assembling":
                raise LiveConflict("This capture is being saved right now; it cannot be cancelled.")
            return self._capture_view(row)

    # ---- automatic triggers: merging, the frequency gate and the honest status --------------------------------------
    def merge_into_overlapping(self, recording_id: str, start: float, end: float, reason: str) -> bool:
        """A trigger for a moment that already has a capture adds its reason to it instead of making another."""
        with self.sessions.begin() as db:
            for other in db.scalars(select(LiveCaptureRecord).where(LiveCaptureRecord.recording_id == recording_id, LiveCaptureRecord.state.not_in(("failed", "cancelled")))):
                overlap = max(0.0, min(end, other.end_offset) - max(start, other.start_offset))
                if overlap >= 0.5 * min(end - start, other.end_offset - other.start_offset):
                    if other.trigger_kind != "manual" and reason.split(" (")[0] not in other.reason:
                        other.reason, other.updated_at = f"{other.reason}; {reason}"[:300], self.now()
                    return True
        return False

    def auto_gate(self, recording_id: str, event_time: float, after: float, limits: LiveLimits) -> str | None:
        """None when an automatic capture may be made now, otherwise why not (minimum gap or hourly cap)."""
        hour_ago = self.now() - timedelta(hours=1)
        with self.sessions() as db:
            rows = list(db.scalars(select(LiveCaptureRecord).where(LiveCaptureRecord.recording_id == recording_id, LiveCaptureRecord.trigger_kind != "manual",
                                                                   LiveCaptureRecord.state.not_in(("failed", "cancelled")))))
        if rows and event_time - max(r.end_offset - after for r in rows) < limits.auto_min_gap_seconds:
            return "minimum gap"
        if sum(1 for r in rows if _utc(r.created_at) >= hour_ago) >= limits.auto_max_per_hour:
            return "hourly limit"
        return None

    def save_analysis(self, recording_id: str, seq: int, status: dict[str, Any]) -> None:
        with self.sessions.begin() as db:
            db.execute(update(LiveRecordingRecord).where(LiveRecordingRecord.id == recording_id)
                       .values(analyzed_seq=func.max(LiveRecordingRecord.analyzed_seq, seq), analysis_json=json.dumps(status)))

    # ---- durable automatic triggers ------------------------------------------------------------------------------
    def retrying(self, call: Callable[[], Any], seconds: float, *, sleep: Callable[[float], None] = time.sleep) -> Any:
        """Run a database step, retrying a locked database with growing pauses for at most ``seconds`` before giving up
        with ``LiveBusy`` (never swallowed: the caller reports the delay)."""
        waited, pause = 0.0, 0.05
        while True:
            try:
                return call()
            except OperationalError as error:
                if "locked" not in str(error).lower() and "busy" not in str(error).lower():
                    raise
                if waited >= seconds:
                    raise LiveBusy(f"The database stayed busy for {seconds:.0f} s.") from error
                sleep(pause)
                waited, pause = waited + pause, min(pause * 2, 1.0)

    def advance_analysis(self, recording_id: str, seq: int, events: list[Any]) -> int:
        """One transaction: store the triggers found and move the analysis position past the audio they came from.

        A crash before the commit repeats the audio (the triggers are found again and stored once); after it, nothing is
        lost and nothing is replayed. Returns how many triggers were new."""
        now, added = self.now(), 0
        with self.sessions.begin() as db:
            for event in events:
                key = int(round(event.time * 10))
                inserted = db.execute(sqlite_insert(LiveTriggerRecord).values(
                    id=uuid4().hex, recording_id=recording_id, kind=event.kind, event_time=event.time, time_key=key, reason=event.reason[:300],
                    state="pending", created_at=now, updated_at=now).on_conflict_do_nothing(index_elements=["recording_id", "kind", "time_key"]))
                added += inserted.rowcount or 0
            db.execute(update(LiveRecordingRecord).where(LiveRecordingRecord.id == recording_id)
                       .values(analyzed_seq=func.max(LiveRecordingRecord.analyzed_seq, seq)))
        return added

    def pending_triggers(self, recording_id: str) -> list[dict[str, Any]]:
        with self.sessions() as db:
            return [{"id": r.id, "kind": r.kind, "time": r.event_time, "reason": r.reason} for r in db.scalars(
                select(LiveTriggerRecord).where(LiveTriggerRecord.recording_id == recording_id, LiveTriggerRecord.state == "pending").order_by(LiveTriggerRecord.event_time))]

    def resolve_trigger(self, trigger_id: str, state: str, *, capture_id: str | None = None, error: str | None = None) -> bool:
        """Settle a pending trigger exactly once (compare-and-set on ``pending``); False when someone else already did."""
        with self.sessions.begin() as db:
            return db.execute(update(LiveTriggerRecord).where(LiveTriggerRecord.id == trigger_id, LiveTriggerRecord.state == "pending")
                              .values(state=state, capture_id=capture_id, error=(error or None) and error[:500], updated_at=self.now())).rowcount == 1

    def trigger_counts(self, recording_id: str) -> dict[str, int]:
        with self.sessions() as db:
            rows = db.execute(select(LiveTriggerRecord.state, func.count()).where(LiveTriggerRecord.recording_id == recording_id).group_by(LiveTriggerRecord.state)).all()
        return {state: count for state, count in rows}

    # ---- recorder side: capture processing --------------------------------------------------------------
    def promote_waiting(self) -> int:
        """A capture waits for the segment holding its end; promote it once that segment is on disk or the recording ended."""
        promoted = 0
        with self.sessions.begin() as db:
            for capture in db.scalars(select(LiveCaptureRecord).where(LiveCaptureRecord.state == "waiting_segment")):
                recording = db.get(LiveRecordingRecord, capture.recording_id)
                if recording is None:
                    capture.state, capture.error = "failed", "the recording no longer exists"
                    continue
                if recording.media_end >= capture.end_offset - 0.05 or recording.state not in ACTIVE:
                    capture.end_offset = min(capture.end_offset, recording.media_end)
                    capture.start_offset = min(capture.start_offset, max(0.0, capture.end_offset - capture.seconds_requested))
                    if capture.end_offset - capture.start_offset < MIN_CAPTURE_SECONDS:
                        capture.state, capture.error = "failed", "the stream ended before enough was recorded"
                    else:
                        capture.state = "queued"
                    capture.updated_at = self.now()
                    promoted += 1
        return promoted

    def claim_capture(self, worker_id: str, ttl_seconds: int) -> dict[str, Any] | None:
        now = self.now()
        with self.sessions.begin() as db:
            row = db.scalar(select(LiveCaptureRecord).where(or_(LiveCaptureRecord.state == "queued", and_(LiveCaptureRecord.state == "assembling", LiveCaptureRecord.lease_expires_at <= now)))
                            .order_by(LiveCaptureRecord.created_at).limit(1))
            if row is None:
                return None
            if row.attempts >= ASSEMBLY_ATTEMPTS:
                row.state, row.error, row.lease_owner, row.updated_at = "failed", "saving it failed repeatedly; see the recorder log", None, now
                return None
            done = db.execute(update(LiveCaptureRecord).where(LiveCaptureRecord.id == row.id, LiveCaptureRecord.state == row.state).values(
                state="assembling", lease_owner=worker_id, lease_expires_at=now + timedelta(seconds=ttl_seconds), attempts=row.attempts + 1, updated_at=now)).rowcount
            if done != 1:
                return None
            db.refresh(row)
            return self._capture_view(row) | {"owner": row.owner_user_id}

    def has_claimable_capture(self) -> bool:
        """Cheap check, so the shared heavy-work lease is only taken when there is something to save."""
        now = self.now()
        with self.sessions() as db:
            return db.scalar(select(LiveCaptureRecord.id).where(or_(LiveCaptureRecord.state == "queued", and_(LiveCaptureRecord.state == "assembling", LiveCaptureRecord.lease_expires_at <= now))).limit(1)) is not None

    def renew_capture(self, capture_id: str, worker_id: str, ttl_seconds: int) -> bool:
        with self.sessions.begin() as db:
            return db.execute(update(LiveCaptureRecord).where(LiveCaptureRecord.id == capture_id, LiveCaptureRecord.lease_owner == worker_id,
                                                              LiveCaptureRecord.state == "assembling")
                              .values(lease_expires_at=self.now() + timedelta(seconds=ttl_seconds))).rowcount == 1

    def finish_capture(self, capture_id: str, worker_id: str, *, state: str, error: str | None = None, upload_id: str | None = None, job_id: str | None = None) -> bool:
        with self.sessions.begin() as db:
            return db.execute(update(LiveCaptureRecord).where(LiveCaptureRecord.id == capture_id, LiveCaptureRecord.lease_owner == worker_id).values(
                state=state, error=(error or None) and error[:500], upload_id=upload_id, job_id=job_id, lease_owner=None, lease_expires_at=None, updated_at=self.now())).rowcount == 1

    def requeue_capture(self, capture_id: str, worker_id: str, error: str) -> None:
        with self.sessions.begin() as db:
            db.execute(update(LiveCaptureRecord).where(LiveCaptureRecord.id == capture_id, LiveCaptureRecord.lease_owner == worker_id).values(
                state="queued", error=error[:500], lease_owner=None, lease_expires_at=None, updated_at=self.now()))

    def segments_for(self, recording_id: str, start: float, end: float) -> list[dict[str, Any]]:
        with self.sessions() as db:
            rows = db.scalars(select(LiveSegmentRecord).where(LiveSegmentRecord.recording_id == recording_id, LiveSegmentRecord.start_offset < end,
                                                              LiveSegmentRecord.start_offset + LiveSegmentRecord.duration > start).order_by(LiveSegmentRecord.seq))
            return [{"seq": r.seq, "filename": r.filename, "start_offset": r.start_offset, "duration": r.duration} for r in rows]
