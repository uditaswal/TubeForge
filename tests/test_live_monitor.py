"""Creator profiles, opt-in monitoring and the platform provider: truthful states, no duplicate starts, backoff."""
from __future__ import annotations

import os
import stat
from datetime import timedelta

import pytest

from tubeforge.core.config import DatabaseConfig
from tubeforge.db.live_clips import LiveCreatorRecord, LiveRecordingRecord
from tubeforge.db.models import Base
from tubeforge.db.repositories import AccountGroupRepository
from tubeforge.db.session import create_database
from tubeforge.live_clips import creators as creators_module
from tubeforge.live_clips.creators import CreatorStore, Monitor, merge_prefs
from tubeforge.live_clips.limits import LiveLimits
from tubeforge.live_clips.sources import SourceError, SourceOffline, StreamHandle, YtDlpLiveProvider
from tubeforge.live_clips.store import LiveConflict, LiveInvalid, LiveNotFound, LiveStore

LIMITS = LiveLimits(buffer_seconds=60, max_buffer_bytes=10**9, segment_seconds=2, max_capture_seconds=60, max_recordings=1, retention_seconds=3600,
                    min_free_bytes=0, reconnect_attempts=3, poll_seconds=10, offline_stop_seconds=30)


class Clock:
    def __init__(self):
        self.t = 2_000_000.0

    def __call__(self):
        return self.t


class FakeProvider:
    name = "fake"

    def __init__(self):
        self.mode = "offline"
        self.calls = 0

    def can_handle(self, ref):
        return ref.startswith("https://fake.example/")

    def resolve(self, ref):
        self.calls += 1
        if self.mode == "offline":
            raise SourceOffline("not live")
        if self.mode == "error":
            raise SourceError("the platform answered 503")
        return StreamHandle(("-i", "x"), title="Live now")


@pytest.fixture
def world(tmp_path, monkeypatch):
    database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'm.db'}"))
    Base.metadata.create_all(database.engine)
    clock = Clock()
    store = LiveStore(database.session_factory, tmp_path / "live", clock=clock)
    provider = FakeProvider()
    monkeypatch.setattr(creators_module, "provider_for", lambda ref: provider if provider.can_handle(ref) else None)
    monkeypatch.setattr(creators_module, "current_limits", lambda: LIMITS)
    monkeypatch.setattr("tubeforge.live_clips.store.current_limits", lambda: LIMITS)
    creators = CreatorStore(database.session_factory, store)
    monitor = Monitor(creators, store, lambda ref: provider if provider.can_handle(ref) else None)
    return store, creators, monitor, provider, clock, database


def heartbeat(store):
    store.heartbeat("recorder-x", store.now())


def test_profiles_validate_isolate_and_start_with_monitoring_off(world):
    store, creators, monitor, provider, clock, db = world
    group = AccountGroupRepository(db.session_factory).create("g" * 32, name="Main account")
    made = creators.create("u1", "Alice", "https://fake.example/alice", account_group_id=group.id, prefs={"capture_seconds": 45})
    assert made["monitoring"] is False and made["state"] == "off" and made["account_name"] == "Main account" and made["prefs"]["capture_seconds"] == 45
    assert made["prefs"]["auto"]["loudness"]["enabled"] is False                  # automatic triggers are opt-in
    with pytest.raises(LiveInvalid):
        creators.create("u1", "Nope", "https://unsupported.example/x")
    with pytest.raises(LiveConflict):
        creators.create("u1", "Alice again", "https://fake.example/alice")
    with pytest.raises(LiveInvalid, match="account does not exist"):
        creators.create("u1", "Bob", "https://fake.example/bob", account_group_id="f" * 32)
    for bad in ({"capture_seconds": 1}, {"nonsense": 1}, {"auto": {"magic": {"enabled": True}}}, {"auto": {"loudness": {"delta_db": 99}}},
                {"auto": {"phrases": {"list": ["x"]}}}, {"auto": {"chat": {"distinct": 1}}}):
        with pytest.raises(LiveInvalid):
            merge_prefs({}, bad)
    updated = creators.update("u1", made["id"], prefs={"auto": {"phrases": {"enabled": True, "list": ["clip that"]}}})
    assert updated["prefs"]["auto"]["phrases"] == {"enabled": True, "list": ["clip that"]}
    with pytest.raises(LiveNotFound):
        creators.get("u2", made["id"])
    with pytest.raises(LiveNotFound):
        creators.update("u2", made["id"], monitoring_enabled=True)
    assert creators.list("u2") == [] and len(creators.list("u1")) == 1


def test_monitor_reports_offline_then_starts_one_recording_and_never_a_second(world):
    store, creators, monitor, provider, clock, db = world
    heartbeat(store)
    made = creators.create("u1", "Alice", "https://fake.example/alice")
    assert monitor.tick(LIMITS) == 0                                                # monitoring is off: nothing is checked
    assert provider.calls == 0
    creators.update("u1", made["id"], monitoring_enabled=True)
    assert monitor.tick(LIMITS) == 1 and creators.get("u1", made["id"])["state"] == "offline"
    assert monitor.tick(LIMITS) == 0                                                # not due again until the poll time
    clock.t += 11
    provider.mode = "live"
    assert monitor.tick(LIMITS) == 1
    view = creators.get("u1", made["id"])
    assert view["state"] == "recording" and view["recording_id"] and view["last_live_at"]
    with db.session_factory() as s:
        rows = s.query(LiveRecordingRecord).all()
        assert len(rows) == 1 and rows[0].origin == "monitor" and rows[0].creator_id == made["id"] and rows[0].title == "Live now"
    calls = provider.calls
    for _ in range(3):                                                              # while it records, the platform is not probed again, and no new recording is made
        clock.t += 11
        monitor.tick(LIMITS)
    assert provider.calls == calls
    with db.session_factory() as s:
        assert s.query(LiveRecordingRecord).count() == 1


def test_two_monitors_never_check_the_same_creator_at_once(world):
    store, creators, monitor, provider, clock, db = world
    made = creators.create("u1", "Alice", "https://fake.example/alice")
    creators.update("u1", made["id"], monitoring_enabled=True)
    first, second = creators.claim_due(), creators.claim_due()
    assert [c["id"] for c in first] == [made["id"]] and second == []
    clock.t += 61                                                                   # the first monitor died: its claim lapses
    assert [c["id"] for c in creators.claim_due()] == [made["id"]]


def test_live_but_recording_limit_reached_is_reported_as_delayed(world):
    store, creators, monitor, provider, clock, db = world
    heartbeat(store)
    store.create_recording("u1", "https://other.example/stream", "direct", "Manual", limits=LIMITS)    # the one allowed recording
    made = creators.create("u1", "Alice", "https://fake.example/alice")
    creators.update("u1", made["id"], monitoring_enabled=True)
    provider.mode = "live"
    monitor.tick(LIMITS)
    view = creators.get("u1", made["id"])
    assert view["state"] == "delayed" and "live, but not recorded" in view["error"] and "limit is 1" in view["error"] and view["recording_id"] is None


def test_platform_errors_back_off_then_fail_with_the_reason_and_recover(world):
    store, creators, monitor, provider, clock, db = world
    heartbeat(store)
    made = creators.create("u1", "Alice", "https://fake.example/alice")
    creators.update("u1", made["id"], monitoring_enabled=True)
    provider.mode = "error"
    seen, gaps = [], []
    for _ in range(3):
        heartbeat(store)                                                             # the recorder is alive; only the platform is failing
        monitor.tick(LIMITS)
        view = creators.get("u1", made["id"])
        seen.append(view["state"])
        with db.session_factory() as s:
            row = s.get(LiveCreatorRecord, made["id"])
            gaps.append((row.next_check_at.replace(tzinfo=None) - store.now().replace(tzinfo=None)).total_seconds())
        clock.t += gaps[-1] + 1
    assert seen == ["delayed", "delayed", "failed"] and "503" in view["error"] and "3 in a row" in view["error"]
    assert gaps[0] < gaps[1] < gaps[2]                                              # the waits grow
    provider.mode = "offline"
    clock.t += 2000                                                                  # past the longest back-off
    heartbeat(store)
    monitor.tick(LIMITS)
    after = creators.get("u1", made["id"])
    assert after["state"] == "offline" and after["failures"] == 0 and after["error"] is None


def test_states_are_truthful_when_the_recorder_is_gone_or_monitoring_is_behind(world):
    store, creators, monitor, provider, clock, db = world
    made = creators.create("u1", "Alice", "https://fake.example/alice")
    creators.update("u1", made["id"], monitoring_enabled=True)
    view = creators.get("u1", made["id"])
    assert view["state"] == "delayed" and "recorder is not running" in view["error"]
    heartbeat(store)
    monitor.tick(LIMITS)
    assert creators.get("u1", made["id"])["state"] == "offline"
    clock.t += 200
    heartbeat(store)
    behind = creators.get("u1", made["id"])
    assert behind["state"] == "delayed" and "monitoring is behind" in behind["error"]
    creators.update("u1", made["id"], monitoring_enabled=False)
    assert creators.get("u1", made["id"])["state"] == "off"


def test_a_creator_whose_recording_lost_its_recorder_is_not_shown_as_recording(world):
    store, creators, monitor, provider, clock, db = world
    heartbeat(store)
    made = creators.create("u1", "Alice", "https://fake.example/alice")
    creators.update("u1", made["id"], monitoring_enabled=True)
    provider.mode = "live"
    monitor.tick(LIMITS)
    recording_id = creators.get("u1", made["id"])["recording_id"]
    claim = store.claim_recordings("recorder-x", 8)[0]                              # a recorder picks it up and records
    store.fenced(claim, "recorder-x", state="recording", run_wall_start=clock.t)
    assert creators.get("u1", made["id"])["state"] == "recording"
    clock.t += 9                                                                     # its lease lapses: the recorder died, but its last heartbeat is still fresh
    heartbeat(store)
    view = creators.get("u1", made["id"])
    assert view["state"] == "delayed" and "Recording is paused" in view["error"] and view["recording_id"] == recording_id


def test_a_failed_recording_backs_off_instead_of_restarting_every_poll_and_turning_monitoring_off_stops_it(world):
    store, creators, monitor, provider, clock, db = world
    heartbeat(store)
    made = creators.create("u1", "Alice", "https://fake.example/alice")
    creators.update("u1", made["id"], monitoring_enabled=True)
    provider.mode = "live"
    monitor.tick(LIMITS)
    recording_id = creators.get("u1", made["id"])["recording_id"]
    with db.session_factory.begin() as s:                                            # it was live but could not be recorded
        row = s.get(LiveRecordingRecord, recording_id)
        row.state, row.error, row.stopped_at = "failed", "ffmpeg could not read the stream", store.now()
    clock.t += 11
    monitor.tick(LIMITS)
    view = creators.get("u1", made["id"])
    assert view["state"] == "failed" and "ffmpeg could not read the stream" in view["error"]
    with db.session_factory() as s:
        assert s.query(LiveRecordingRecord).count() == 1                             # no new recording yet
    clock.t += 200                                                                   # the back-off has passed: try again
    monitor.tick(LIMITS)
    with db.session_factory() as s:
        assert s.query(LiveRecordingRecord).count() == 2
    second = creators.get("u1", made["id"])["recording_id"]
    creators.update("u1", made["id"], monitoring_enabled=False)                      # opting out ends the recording it started
    assert store.get("u1", second)["stop_requested"] is True
    with pytest.raises(LiveConflict, match="being recorded"):
        creators.delete("u1", made["id"])


def make_tool(tmp_path, body: str) -> str:
    path = tmp_path / "fake-yt-dlp"
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def test_ytdlp_provider_recognises_channels_and_classifies_offline_and_errors(tmp_path):
    live = YtDlpLiveProvider("twitch", ("twitch.tv",), make_tool(tmp_path, "echo 'https://cdn.example/live.m3u8?expires=1999999999&sig=a'"))
    assert live.can_handle("https://www.twitch.tv/somechannel") and live.can_handle("https://twitch.tv/x")
    for no in ("http://twitch.tv/x", "https://twitch.tv.evil.example/x", "https://twitch.tv/", "https://notwitch.tv/x", "file:///etc/passwd", "twitch.tv/x"):
        assert not live.can_handle(no)
    handle = live.resolve("https://www.twitch.tv/somechannel")
    assert handle.input_args[-2:] == ("-i", "https://cdn.example/live.m3u8?expires=1999999999&sig=a") and handle.expires_at == 1999999999.0
    offline = YtDlpLiveProvider("kick", ("kick.com",), make_tool(tmp_path, "echo 'ERROR: [kick] x: The channel is not currently live' >&2; exit 1"))
    with pytest.raises(SourceOffline):
        offline.resolve("https://kick.com/x")
    broken = YtDlpLiveProvider("kick", ("kick.com",), make_tool(tmp_path, "echo 'ERROR: HTTP Error 503 for https://secret.example/token=abc' >&2; exit 1"))
    with pytest.raises(SourceError) as caught:
        broken.resolve("https://kick.com/x")
    assert "503" in str(caught.value) and "secret.example" not in str(caught.value)    # links (which can carry tokens) are never repeated
    with pytest.raises(SourceError, match="not installed"):
        YtDlpLiveProvider("kick", ("kick.com",), str(tmp_path / "missing")).resolve("https://kick.com/x")
