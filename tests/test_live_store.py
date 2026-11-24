"""Live recordings: fenced leases, limits, owner isolation, the rolling buffer and pins, idempotent captures (no ffmpeg)."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from tubeforge.core.config import DatabaseConfig
from tubeforge.db.live_clips import LiveCaptureRecord, LiveRecordingRecord
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.live_clips.limits import LiveLimits
from tubeforge.live_clips.store import Claim, LiveConflict, LiveInvalid, LiveNotFound, LiveStore

LIMITS = LiveLimits(buffer_seconds=20, max_buffer_bytes=10_000_000, segment_seconds=2, max_capture_seconds=30, max_recordings=2, retention_seconds=600,
                    min_free_bytes=0, reconnect_attempts=3)


class Clock:
    def __init__(self) -> None:
        self.t = 1_000_000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def world(tmp_path):
    database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'live.db'}"))
    Base.metadata.create_all(database.engine)
    clock = Clock()
    store = LiveStore(database.session_factory, tmp_path / "live", clock=clock)
    return store, clock, database, tmp_path


def make_buffer(store, claim, recorder, count, seg=2.0, size=1000, base_seq=0):
    for i in range(count):
        seq = base_seq + i
        (store.recording_dir(claim.recording_id) / f"seg-{seq:06d}.ts").write_bytes(b"x" * size)
        assert store.register_segment(claim, recorder, seq=seq, filename=f"seg-{seq:06d}.ts", start_offset=seq * seg, duration=seg, size_bytes=size)


def test_duplicate_start_is_one_recording_and_limits_and_owners_hold(world):
    store, clock, db, tmp = world
    first = store.create_recording("u1", "https://example.com/a.m3u8", "direct", "A", limits=LIMITS)
    again = store.create_recording("u1", "https://example.com/a.m3u8", "direct", "A", limits=LIMITS)
    assert again["id"] == first["id"] and again["deduplicated"] is True and first["deduplicated"] is False
    store.create_recording("u1", "https://example.com/b.m3u8", "direct", "B", limits=LIMITS)
    with pytest.raises(LiveConflict, match="limit is 2"):
        store.create_recording("u1", "https://example.com/c.m3u8", "direct", "C", limits=LIMITS)
    with pytest.raises(LiveNotFound):
        store.get("u2", first["id"])
    with pytest.raises(LiveNotFound):
        store.request_stop("u2", first["id"])
    assert store.request_stop("u1", first["id"])["stop_requested"] is True
    assert {r["id"] for r in store.list("u2")} == set()


def test_fencing_a_recorder_that_lost_its_lease_can_no_longer_write(world):
    store, clock, db, tmp = world
    rec = store.create_recording("u1", "https://example.com/a.m3u8", "direct", "A", limits=LIMITS)
    c1 = store.claim_recordings("recorder-1", 30)[0]
    assert c1.fence == 1 and store.claim_recordings("recorder-2", 30) == []        # a live lease is not stolen
    make_buffer(store, c1, "recorder-1", 2)
    clock.t += 31                                                                  # recorder-1 stops renewing (crash or stall)
    c2 = store.claim_recordings("recorder-2", 30)[0]
    assert c2.fence == 2
    # the old owner is fenced out of every write, even though its ids are right
    assert store.renew(c1, "recorder-1", 30) is False
    assert store.fenced(c1, "recorder-1", state="failed") is False
    assert store.register_segment(c1, "recorder-1", seq=2, filename="seg-000002.ts", start_offset=4.0, duration=2.0, size_bytes=10) is False
    assert store.prune(c1, "recorder-1", LiveLimits(**{**LIMITS.__dict__, "buffer_seconds": 1})) == []
    assert store.get("u1", rec["id"])["state"] == "requested" and store.get("u1", rec["id"])["segments"] == 2
    # the new owner can (and a wrong fence with the right owner name cannot)
    assert store.register_segment(c2, "recorder-2", seq=2, filename="seg-000002.ts", start_offset=4.0, duration=2.0, size_bytes=10) is True
    assert store.fenced(Claim(c2.recording_id, 1), "recorder-2", state="failed") is False


def test_prune_bounds_the_buffer_but_never_removes_a_pinned_segment(world):
    store, clock, db, tmp = world
    rec = store.create_recording("u1", "https://example.com/a.m3u8", "direct", "A", limits=LIMITS)
    claim = store.claim_recordings("r", 30)[0]
    make_buffer(store, claim, "r", 15)                  # 30 s of media, buffer is 20 s
    removed = store.prune(claim, "r", LIMITS)
    assert len(removed) == 5 and store.get("u1", rec["id"])["buffered_seconds"] == 20.0
    assert store.disk_bytes(rec["id"]) == 10 * 1000     # the files left match the buffer: nothing orphaned
    # a queued capture pins its interval; later pruning (a shorter buffer) keeps those segments
    cap = store.create_capture("u1", rec["id"], 6, "k1", limits=LIMITS, end_offset=22.0)
    assert cap["state"] == "queued" and (cap["start_offset"], cap["end_offset"]) == (16.0, 22.0)
    removed = store.prune(claim, "r", LiveLimits(**{**LIMITS.__dict__, "buffer_seconds": 4}))
    left = sorted(p.name for p in store.recording_dir(rec["id"]).glob("seg-*.ts"))
    assert all(f"seg-{n:06d}.ts" in left for n in (8, 9, 10)), "segments covering 16-22 s must survive while the capture is open"
    # once the capture is done they are no longer pinned
    with db.session_factory.begin() as s:
        s.get(LiveCaptureRecord, cap["id"]).state = "job_created"
    store.prune(claim, "r", LiveLimits(**{**LIMITS.__dict__, "buffer_seconds": 4}))
    assert len(list(store.recording_dir(rec["id"]).glob("seg-*.ts"))) <= 3
    # the byte cap bounds it too
    store.prune(claim, "r", LiveLimits(**{**LIMITS.__dict__, "buffer_seconds": 999, "max_buffer_bytes": 1000}))
    assert store.get("u1", rec["id"])["buffer_bytes"] <= 1000


def test_captures_are_idempotent_validated_and_deduplicated_by_moment(world):
    store, clock, db, tmp = world
    rec = store.create_recording("u1", "https://example.com/a.m3u8", "direct", "A", limits=LIMITS)
    with pytest.raises(LiveConflict, match="Nothing has been recorded"):
        store.create_capture("u1", rec["id"], 10, "k0", limits=LIMITS)
    claim = store.claim_recordings("r", 30)[0]
    make_buffer(store, claim, "r", 6)
    store.fenced(claim, "r", state="recording", run_wall_start=clock.t - 14.0, run_media_base=0.0)   # 14 s into the run, 12 s finished
    with pytest.raises(LiveInvalid):
        store.create_capture("u1", rec["id"], 1, "kx", limits=LIMITS)
    with pytest.raises(LiveInvalid):
        store.create_capture("u1", rec["id"], 31, "ky", limits=LIMITS)
    with pytest.raises(LiveInvalid):
        store.create_capture("u1", rec["id"], 10, "", limits=LIMITS)
    with pytest.raises(LiveNotFound):
        store.create_capture("u2", rec["id"], 10, "kz", limits=LIMITS)
    first = store.create_capture("u1", rec["id"], 8, "same", limits=LIMITS)
    assert first["state"] == "waiting_segment" and first["end_offset"] == 14.0 and first["start_offset"] == 6.0
    retry = store.create_capture("u1", rec["id"], 8, "same", limits=LIMITS)                       # the same request again
    assert retry["id"] == first["id"] and retry["deduplicated"] is True
    clock.t += 1.0
    double = store.create_capture("u1", rec["id"], 8, "another-key", limits=LIMITS)               # a double click: the same moment
    assert double["id"] == first["id"] and double["deduplicated"] is True
    clock.t += 2.5
    delayed = store.create_capture("u1", rec["id"], 8, "slow-double-click", limits=LIMITS)         # the same click, 2.5 s late on a busy host
    assert delayed["id"] == first["id"] and delayed["deduplicated"] is True
    clock.t += 27.5
    make_buffer(store, claim, "r", 10, base_seq=6)                                                # the stream kept recording
    later = store.create_capture("u1", rec["id"], 8, "later", limits=LIMITS)                      # a different moment is a new capture
    assert later["id"] != first["id"]
    with db.session_factory() as s:
        assert s.query(LiveCaptureRecord).count() == 2


def test_a_capture_that_spans_a_recorded_gap_is_flagged_and_one_that_does_not_is_not(world):
    import json as _json
    store, clock, db, tmp = world
    rec = store.create_recording("u1", "https://example.com/a.m3u8", "direct", "A", limits=LIMITS)
    claim = store.claim_recordings("r", 30)[0]
    make_buffer(store, claim, "r", 12)                                           # 24 s of media
    store.fenced(claim, "r", state="stopped", gaps_json=_json.dumps([{"at": 10.0, "seconds": 22.9}]), stopped_at=store.now())
    across = store.create_capture("u1", rec["id"], 12, "span", limits=LIMITS, end_offset=16.0)      # [4, 16] contains the gap at 10 s
    clear = store.create_capture("u1", rec["id"], 6, "clear", limits=LIMITS, end_offset=24.0)       # [18, 24] is after it
    assert across["has_gap"] is True and clear["has_gap"] is False
    assert store.get("u1", rec["id"])["gaps"] == [{"at": 10.0, "seconds": 22.9}]


def test_waiting_capture_is_promoted_when_its_segment_lands_and_claims_are_exclusive(world):
    store, clock, db, tmp = world
    rec = store.create_recording("u1", "https://example.com/a.m3u8", "direct", "A", limits=LIMITS)
    claim = store.claim_recordings("r", 30)[0]
    make_buffer(store, claim, "r", 4)
    store.fenced(claim, "r", state="recording", run_wall_start=clock.t - 9.0, run_media_base=0.0)
    cap = store.create_capture("u1", rec["id"], 6, "k", limits=LIMITS)
    assert cap["state"] == "waiting_segment" and store.promote_waiting() == 0 and store.has_claimable_capture() is False
    make_buffer(store, claim, "r", 1, base_seq=4)                                                 # media now reaches 10 s
    assert store.promote_waiting() == 1 and store.has_claimable_capture() is True
    got = store.claim_capture("w1", 60)
    assert got["id"] == cap["id"] and got["state"] == "assembling" and got["owner"] == "u1"
    assert store.claim_capture("w2", 60) is None                                                  # one worker per capture
    clock.t += 61                                                                                 # w1 died; its lease expired
    again = store.claim_capture("w2", 60)
    assert again["id"] == cap["id"] and again["attempts"] == 2
    assert store.finish_capture(cap["id"], "w1", state="job_created") is False                    # the old worker cannot finish it
    assert store.finish_capture(cap["id"], "w2", state="job_created", job_id="j") is True
    assert store.get_capture("u1", cap["id"])["state"] == "job_created"


def test_retention_deletes_a_stopped_buffer_but_not_one_with_an_open_capture(world):
    store, clock, db, tmp = world
    a = store.create_recording("u1", "https://example.com/a.m3u8", "direct", "A", limits=LIMITS)
    b = store.create_recording("u1", "https://example.com/b.m3u8", "direct", "B", limits=LIMITS)
    claims = {c.recording_id: c for c in store.claim_recordings("r", 30)}
    for rid in (a["id"], b["id"]):
        make_buffer(store, claims[rid], "r", 3)
    store.create_capture("u1", b["id"], 4, "kb", limits=LIMITS, end_offset=6.0)
    for rid in (a["id"], b["id"]):
        store.fenced(claims[rid], "r", state="stopped", stopped_at=store.now())
    clock.t += 601
    assert store.retention_purge(LIMITS) == 1
    assert store.get("u1", a["id"])["segments"] == 0 and store.disk_bytes(a["id"]) == 0
    assert store.get("u1", b["id"])["segments"] == 3                                              # a capture still needs it
