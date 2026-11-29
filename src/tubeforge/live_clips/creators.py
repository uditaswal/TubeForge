"""Creator profiles and opt-in monitoring.

A profile saves a public channel reference and the operator's live-recording preferences. Monitoring is off until the
operator turns it on for that profile. The recorder's monitor thread then checks the channel every ``poll_seconds`` and
starts a recording when it is live, reporting what is really happening: off, offline, recording, reconnecting, delayed
(monitoring or the platform is late) or failed (with the reason). A profile may point at an existing account group; that
is only a label for which account the clips are for, and nothing here posts anywhere.
"""
from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Callable
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from tubeforge.db.live_clips import LiveCreatorRecord, LiveRecordingRecord
from tubeforge.db.models import AccountGroupRecord
from tubeforge.live_clips.limits import LiveLimits, current_limits
from tubeforge.live_clips.sources import LiveSourceProvider, SourceError, SourceOffline, provider_for
from tubeforge.live_clips.store import ACTIVE, LiveConflict, LiveError, LiveInvalid, LiveNotFound, LiveStore

CHECK_LEASE_SECONDS = 60
DELAY_FACTOR = 3          # monitoring is "delayed" when the last check is older than this many poll intervals
DEFAULT_PREFS: dict[str, Any] = {"capture_seconds": 30, "auto": {"loudness": {"enabled": False, "delta_db": 10}, "phrases": {"enabled": False, "list": []},
                                                                  "chat": {"enabled": False, "distinct": 8, "window_seconds": 10}}}


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def merge_prefs(current: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Apply a partial preference update and validate it; unknown keys are rejected rather than stored."""
    merged = json.loads(json.dumps(current or DEFAULT_PREFS))
    for key, value in (patch or {}).items():
        if key == "capture_seconds":
            if not isinstance(value, int) or not 2 <= value <= 600:
                raise LiveInvalid("The default length must be between 2 and 600 seconds.")
            merged[key] = value
        elif key == "auto" and isinstance(value, dict):
            for kind, config in value.items():
                if kind not in ("loudness", "phrases", "chat") or not isinstance(config, dict):
                    raise LiveInvalid(f"Unknown automatic trigger: {kind}.")
                target = merged.setdefault("auto", {}).setdefault(kind, {})
                for name, setting in config.items():
                    if name == "enabled" and isinstance(setting, bool):
                        target[name] = setting
                    elif name == "delta_db" and kind == "loudness" and isinstance(setting, (int, float)) and 3 <= setting <= 30:
                        target[name] = float(setting)
                    elif name == "list" and kind == "phrases" and isinstance(setting, list) and len(setting) <= 20 and all(isinstance(p, str) and 2 <= len(p.strip()) <= 60 for p in setting):
                        target[name] = [p.strip() for p in setting]
                    elif name == "distinct" and kind == "chat" and isinstance(setting, int) and 2 <= setting <= 500:
                        target[name] = setting
                    elif name == "window_seconds" and kind == "chat" and isinstance(setting, int) and 3 <= setting <= 120:
                        target[name] = setting
                    else:
                        raise LiveInvalid(f"Invalid setting {kind}.{name}.")
        else:
            raise LiveInvalid(f"Unknown preference: {key}.")
    return merged


class CreatorStore:
    def __init__(self, session_factory: sessionmaker[Session], store: LiveStore) -> None:
        self.sessions, self.store = session_factory, store

    def now(self) -> datetime:
        return self.store.now()

    # ---- operator side -------------------------------------------------------------------------------------
    def create(self, owner: str, name: str, channel_ref: str, *, account_group_id: str | None = None, prefs: dict[str, Any] | None = None) -> dict[str, Any]:
        provider = provider_for(channel_ref.strip())
        if provider is None:
            raise LiveInvalid("Use a public channel link on a supported platform (YouTube Live, Twitch, Kick) or a public https stream link.")
        name = name.strip()
        if not name or len(name) > 200:
            raise LiveInvalid("Give the creator a name (up to 200 characters).")
        merged = merge_prefs(DEFAULT_PREFS, prefs or {})
        now = self.now()
        with self.sessions.begin() as db:
            if account_group_id and db.get(AccountGroupRecord, account_group_id) is None:
                raise LiveInvalid("That account does not exist.")
            if db.scalar(select(LiveCreatorRecord.id).where(LiveCreatorRecord.owner_user_id == owner, LiveCreatorRecord.channel_ref == channel_ref.strip())):
                raise LiveConflict("This channel already has a creator profile.")
            row = LiveCreatorRecord(id=uuid4().hex, owner_user_id=owner, name=name, platform=provider.name, channel_ref=channel_ref.strip(), account_group_id=account_group_id,
                                    monitoring_enabled=False, prefs_json=json.dumps(merged), monitor_state="off", created_at=now, updated_at=now)
            db.add(row)
            db.flush()
            return self._view(db, row)

    def _row(self, db: Session, owner: str | None, creator_id: str) -> LiveCreatorRecord:
        row = db.get(LiveCreatorRecord, creator_id) if creator_id and len(creator_id) == 32 else None
        if row is None or (owner is not None and row.owner_user_id != owner):
            raise LiveNotFound("creator not found")
        return row

    def update(self, owner: str, creator_id: str, *, name: str | None = None, monitoring_enabled: bool | None = None, prefs: dict[str, Any] | None = None,
               account_group_id: str | None = None, clear_account: bool = False) -> dict[str, Any]:
        stop_recording = None
        with self.sessions.begin() as db:
            row = self._row(db, owner, creator_id)
            if name is not None:
                if not name.strip() or len(name) > 200:
                    raise LiveInvalid("Give the creator a name (up to 200 characters).")
                row.name = name.strip()
            if prefs:
                row.prefs_json = json.dumps(merge_prefs(json.loads(row.prefs_json or "{}"), prefs))
            if account_group_id:
                if db.get(AccountGroupRecord, account_group_id) is None:
                    raise LiveInvalid("That account does not exist.")
                row.account_group_id = account_group_id
            if clear_account:
                row.account_group_id = None
            if monitoring_enabled is not None and monitoring_enabled != row.monitoring_enabled:
                row.monitoring_enabled = monitoring_enabled
                row.consecutive_failures, row.monitor_error, row.next_check_at, row.check_lease_until = 0, None, None, None
                row.monitor_state = "offline" if monitoring_enabled else "off"
                if not monitoring_enabled and row.current_recording_id:
                    stop_recording = row.current_recording_id
            row.updated_at = self.now()
            db.flush()
            view = self._view(db, row)
        if stop_recording:  # turning monitoring off ends the recording it started
            try:
                self.store.request_stop(None, stop_recording)
            except LiveError:
                pass
        return view

    def delete(self, owner: str, creator_id: str) -> dict[str, Any]:
        with self.sessions.begin() as db:
            row = self._row(db, owner, creator_id)
            active = db.scalar(select(LiveRecordingRecord.id).where(LiveRecordingRecord.creator_id == creator_id, LiveRecordingRecord.state.in_(ACTIVE)))
            if active:
                raise LiveConflict("This creator is being recorded. Stop the recording first.")
            db.delete(row)
        return {"id": creator_id, "deleted": True}

    def get(self, owner: str | None, creator_id: str) -> dict[str, Any]:
        with self.sessions() as db:
            return self._view(db, self._row(db, owner, creator_id))

    def list(self, owner: str | None) -> list[dict[str, Any]]:
        with self.sessions() as db:
            query = select(LiveCreatorRecord).order_by(LiveCreatorRecord.name)
            if owner is not None:
                query = query.where(LiveCreatorRecord.owner_user_id == owner)
            return [self._view(db, row) for row in db.scalars(query)]

    def _view(self, db: Session, row: LiveCreatorRecord) -> dict[str, Any]:
        limits, now = current_limits(), self.now()
        state, error = row.monitor_state, row.monitor_error
        checked = _utc(row.last_checked_at)
        if not row.monitoring_enabled:
            state, error = "off", None
        elif not self.store.recorder_online():
            state, error = "delayed", "Monitoring is paused: the recorder is not running."
        elif state in ("offline", "recording", "reconnecting") and (checked is None or (now - checked).total_seconds() > DELAY_FACTOR * limits.poll_seconds + 30):
            state, error = "delayed", f"The last check was {int((now - checked).total_seconds()) if checked else 'never'} s ago; monitoring is behind."
        if row.monitoring_enabled and state in ("recording", "reconnecting") and row.current_recording_id:
            recording = db.get(LiveRecordingRecord, row.current_recording_id)
            lapsed = recording is not None and recording.state in ("recording", "reconnecting") and (recording.lease_expires_at is None or _utc(recording.lease_expires_at) <= now)
            if lapsed:   # the creator is live and was being recorded, but nothing is writing the recording now
                state, error = "delayed", "Recording is paused: its recorder is not running."
        group = db.get(AccountGroupRecord, row.account_group_id) if row.account_group_id else None
        return {"id": row.id, "name": row.name, "platform": row.platform, "channel": row.channel_ref, "account_group_id": row.account_group_id,
                "account_name": group.name if group else None, "monitoring": row.monitoring_enabled, "state": state, "error": error,
                "prefs": json.loads(row.prefs_json or "{}"), "last_checked_at": checked.isoformat() if checked else None,
                "last_live_at": _utc(row.last_live_at).isoformat() if row.last_live_at else None, "recording_id": row.current_recording_id,
                "failures": row.consecutive_failures}

    # ---- recorder side -------------------------------------------------------------------------------------
    def claim_due(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Claim every monitored creator whose check is due. The claim is a compare-and-set, so two recorder processes never
        check (and so never start a recording for) the same creator at once."""
        now = now or self.now()
        claimed: list[dict[str, Any]] = []
        with self.sessions() as db:
            due = [(r.id, r.next_check_at, r.check_lease_until) for r in db.scalars(select(LiveCreatorRecord).where(
                LiveCreatorRecord.monitoring_enabled.is_(True), or_(LiveCreatorRecord.next_check_at.is_(None), LiveCreatorRecord.next_check_at <= now),
                or_(LiveCreatorRecord.check_lease_until.is_(None), LiveCreatorRecord.check_lease_until <= now)))]
        for creator_id, next_check, lease in due:
            with self.sessions.begin() as db:
                done = db.execute(update(LiveCreatorRecord).where(
                    LiveCreatorRecord.id == creator_id, LiveCreatorRecord.monitoring_enabled.is_(True),
                    LiveCreatorRecord.next_check_at.is_(None) if next_check is None else LiveCreatorRecord.next_check_at == next_check,
                    LiveCreatorRecord.check_lease_until.is_(None) if lease is None else LiveCreatorRecord.check_lease_until == lease)
                    .values(check_lease_until=now + timedelta(seconds=CHECK_LEASE_SECONDS))).rowcount
                if done == 1:
                    row = db.get(LiveCreatorRecord, creator_id)
                    claimed.append({"id": row.id, "owner": row.owner_user_id, "name": row.name, "channel_ref": row.channel_ref, "failures": row.consecutive_failures,
                                    "recording_id": row.current_recording_id, "prefs": json.loads(row.prefs_json or "{}")})
        return claimed

    def record_check(self, creator_id: str, *, state: str, error: str | None, next_in: float, failures: int, live: bool = False, recording_id: str | None = None) -> None:
        now = self.now()
        with self.sessions.begin() as db:
            row = db.get(LiveCreatorRecord, creator_id)
            if row is None or not row.monitoring_enabled:
                return
            row.monitor_state, row.monitor_error, row.consecutive_failures = state, error and error[:500], failures
            row.last_checked_at, row.next_check_at, row.check_lease_until = now, now + timedelta(seconds=next_in), None
            row.current_recording_id = recording_id
            if live:
                row.last_live_at = now
            row.updated_at = now


class Monitor:
    """Runs in the recorder process (its own thread): one check per due creator, never blocking recording supervision."""

    def __init__(self, creators: CreatorStore, store: LiveStore, provider_lookup: Callable[[str], LiveSourceProvider | None] = provider_for) -> None:
        self.creators, self.store, self.provider_lookup = creators, store, provider_lookup

    def tick(self, limits: LiveLimits | None = None) -> int:
        limits = limits or current_limits()
        count = 0
        for creator in self.creators.claim_due():
            self.check(creator, limits)
            count += 1
        return count

    def active_recording(self, creator_id: str) -> dict[str, Any] | None:
        with self.store.sessions() as db:
            row = db.scalar(select(LiveRecordingRecord).where(LiveRecordingRecord.creator_id == creator_id, LiveRecordingRecord.state.in_(ACTIVE)).limit(1))
            return {"id": row.id, "state": row.state} if row else None

    def latest_failed(self, creator_id: str) -> dict[str, Any] | None:
        with self.store.sessions() as db:
            row = db.scalar(select(LiveRecordingRecord).where(LiveRecordingRecord.creator_id == creator_id).order_by(LiveRecordingRecord.created_at.desc()).limit(1))
            if row is None or row.state != "failed" or row.stopped_at is None:
                return None
            return {"error": row.error, "stopped_at": _utc(row.stopped_at)}

    def check(self, creator: dict[str, Any], limits: LiveLimits) -> None:
        cid, poll = creator["id"], float(limits.poll_seconds)
        active = self.active_recording(cid)
        if active is not None:                        # already recording: mirror its state, do not probe the platform again
            state = "recording" if active["state"] == "recording" else ("reconnecting" if active["state"] == "reconnecting" else "recording")
            self.creators.record_check(cid, state=state, error=None, next_in=poll, failures=0, live=True, recording_id=active["id"])
            return
        recent = self.latest_failed(cid)
        if recent is not None:                        # it was live but could not be recorded: back off instead of retrying every poll
            failures = creator["failures"] + 1 if creator["failures"] < limits.reconnect_attempts else creator["failures"]
            backoff = min(poll * (2 ** min(failures, 5)), 900.0)
            if (self.store.now() - recent["stopped_at"]).total_seconds() < backoff:
                self.creators.record_check(cid, state="failed", error=f"The last recording failed: {recent['error'] or 'unknown reason'}", next_in=max(poll, backoff - (self.store.now() - recent["stopped_at"]).total_seconds()), failures=failures)
                return
        provider = self.provider_lookup(creator["channel_ref"])
        if provider is None:
            self.creators.record_check(cid, state="failed", error="No provider supports this channel link any more.", next_in=poll * 4, failures=creator["failures"] + 1)
            return
        try:
            handle = provider.resolve(creator["channel_ref"])
        except SourceOffline:
            self.creators.record_check(cid, state="offline", error=None, next_in=poll, failures=0)
            return
        except SourceError as error:
            failures = creator["failures"] + 1
            state = "failed" if failures >= limits.reconnect_attempts else "delayed"
            backoff = min(poll * (2 ** min(failures, 5)), 900.0)
            self.creators.record_check(cid, state=state, error=f"The platform could not be checked ({failures} in a row): {error}"[:500], next_in=backoff, failures=failures)
            return
        try:
            view = self.store.create_recording(creator["owner"], creator["channel_ref"], provider.name, handle.title or creator["name"], creator_id=cid, origin="monitor", limits=limits)
        except LiveConflict as error:                 # live, but the recording limit is reached
            self.creators.record_check(cid, state="delayed", error=f"{creator['name']} is live, but not recorded: {error}", next_in=poll, failures=0, live=True)
            return
        self.creators.record_check(cid, state="recording", error=None, next_in=poll, failures=0, live=True, recording_id=view["id"])
