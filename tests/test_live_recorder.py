"""The recorder with real ffmpeg and a controlled stream: exact captures, dedupe, bounded disk, heavy lease, crash recovery."""
from __future__ import annotations

import json
import os
import signal
import threading
import time
from pathlib import Path

import pytest

import live_media as lm
from tubeforge.clipping.stored_upload import stored_moment, stored_upload_url
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.db.live_clips import LiveCaptureRecord
from tubeforge.db.models import Base
from tubeforge.db.repositories import HeavyWorkLeaseRepository, JobEventRepository, JobRepository
from tubeforge.db.session import create_database
from tubeforge.live_clips import recorder as recorder_module
from tubeforge.live_clips import store as store_module
from tubeforge.live_clips.assembly import CaptureAssembler
from tubeforge.live_clips.jobs import make_job_creator
from tubeforge.live_clips.limits import LiveLimits
from tubeforge.live_clips.recorder import Recorder
from tubeforge.live_clips.store import LiveStore

SEGMENT = 2


def limits(buffer_seconds=12):
    return LiveLimits(buffer_seconds=buffer_seconds, max_buffer_bytes=50_000_000, segment_seconds=SEGMENT, max_capture_seconds=60, max_recordings=1,
                      retention_seconds=3600, min_free_bytes=0, reconnect_attempts=3)


def wait_for(check, timeout, interval=0.4, what="condition"):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = check()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError(f"timed out waiting for {what}")


class World:
    def __init__(self, tmp: Path, monkeypatch, buffer_seconds=12, lease_ttl=15):
        monkeypatch.setenv("TUBEFORGE_CLIP_UPLOAD_ROOT", str(tmp / "uploads"))
        monkeypatch.setenv("TUBEFORGE_LIVE_FIXTURES", str(tmp / "fixtures"))
        (tmp / "fixtures").mkdir(exist_ok=True)
        (tmp / "fixtures" / "main.json").write_text(json.dumps({"online": True}))
        self.lim = LiveLimits(**{**limits(buffer_seconds).__dict__, "lease_seconds": lease_ttl})
        monkeypatch.setattr(recorder_module, "current_limits", lambda: self.lim)
        monkeypatch.setattr(store_module, "current_limits", lambda: self.lim)
        self.tmp = tmp
        self.database = create_database(DatabaseConfig(url=f"sqlite:///{tmp / 'live.db'}"))
        Base.metadata.create_all(self.database.engine)
        settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp / 'live.db'}"))
        settings.pipeline.source_clips.enabled = True
        self.jobs = JobRepository(self.database.session_factory)
        self.store = LiveStore(self.database.session_factory, tmp / "live")
        self.heavy = HeavyWorkLeaseRepository(self.database.session_factory)
        self.create_job = make_job_creator(self.jobs, JobEventRepository(self.database.session_factory), self.database.session_factory, settings)
        self.recorders: list[Recorder] = []

    def start_recorder(self) -> Recorder:
        assembler = CaptureAssembler(self.store, self.database.session_factory, self.create_job)
        recorder = Recorder(self.store, assembler, self.heavy, tick=0.4)
        threading.Thread(target=recorder.run, daemon=True).start()
        self.recorders.append(recorder)
        return recorder

    def crash(self, recorder: Recorder) -> None:
        """Die without cleaning up: ffmpeg is killed and the lease is left to expire."""
        recorder.stop.set()
        for session in list(recorder.sessions.values()):
            if session.process and session.process.poll() is None:
                os.kill(session.process.pid, signal.SIGKILL)
        time.sleep(0.8)

    def close(self) -> None:
        for recorder in self.recorders:
            recorder.stop.set()
        time.sleep(3)

    def recording(self, recording_id):
        return self.store.get("u1", recording_id)

    def source(self, upload_id: str) -> Path:
        return self.tmp / "uploads" / "sources" / f"{upload_id}.mp4"


def check_clip(world, capture) -> dict:
    """The saved clip must hold exactly the selected interval, with picture and sound in sync."""
    clip = world.source(capture["upload_id"])
    info = lm.describe(clip)
    start, wanted = capture["start_offset"], capture["end_offset"] - capture["start_offset"]
    assert abs(info["duration"] - wanted) <= 0.15, f"clip is {info['duration']:.2f} s, selected {wanted:.2f} s"
    expected = lm.expected_flashes(start, wanted)
    assert len(info["flashes"]) == len(expected) >= 1, (info["flashes"], expected)
    for got, want in zip(info["flashes"], expected):
        assert abs(got - want) <= 0.2, f"flash at {got:.2f} s, the stream says {want:.2f} s"
    assert len(info["beeps"]) == len(info["flashes"])
    for flash, beep in zip(info["flashes"], info["beeps"]):
        assert abs(round(flash * 1000) - round(beep * 1000)) <= 100, f"picture and sound are {abs(flash - beep):.2f} s apart"
    return info


def test_controlled_stream_capture_is_exact_deduplicated_and_disk_is_bounded(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, buffer_seconds=12)
    producer = lm.RecordedSegments(tmp_path, monkeypatch, seconds=34)
    recorder = Recorder(w.store, CaptureAssembler(w.store, w.database.session_factory, w.create_job), w.heavy)
    try:
        view = w.store.create_recording("u1", "fixture:main", "fixture", "Controlled stream", limits=w.lim)
        recorder.tick_once()
        run = producer.runs[0]
        run.publish(9)
        recorder.tick_once()
        assert w.recording(view["id"])["media_seconds"] >= 16
        assert w.recording(view["id"])["state"] == "recording"
        # Advance the selected source clock explicitly; offline packet publication is faster than wall time.
        selected_end = w.recording(view["id"])["media_seconds"]
        capture = w.store.create_capture("u1", view["id"], 6, "click-1", limits=w.lim, end_offset=selected_end)
        crossing = w.store.segments_for(view["id"], capture["start_offset"], capture["end_offset"])
        assert len(crossing) >= 3, "the moment must cross segment boundaries"
        retry = w.store.create_capture("u1", view["id"], 6, "click-1", limits=w.lim, end_offset=selected_end)
        double = w.store.create_capture("u1", view["id"], 6, "click-2", limits=w.lim, end_offset=selected_end)
        assert retry["id"] == double["id"] == capture["id"] and retry["deduplicated"] and double["deduplicated"]
        assert recorder.process_one_capture("test-capture")
        done = w.store.get_capture("u1", capture["id"])
        assert done["state"] == "job_created", done
        info = check_clip(w, done)
        assert info["phase0"] is None or min(abs(info["phase0"] - done["start_offset"] % 10), 10 - abs(info["phase0"] - done["start_offset"] % 10)) <= 0.25
        # exactly one capture, one stored source, one job; the moment is recorded for the clip adapter (no AI selection call)
        with w.database.session_factory() as db:
            assert db.query(LiveCaptureRecord).count() == 1
        assert sorted(p.name for p in (tmp_path / "uploads" / "sources").glob("*")) == [f"{done['upload_id']}.moment.json", f"{done['upload_id']}.mp4"]
        job = w.jobs.get(done["job_id"])
        assert job.request.production_mode == "source_clip" and str(job.request.source_url) == stored_upload_url(done["upload_id"])
        moment = stored_moment(job.request.source_url)
        assert moment["trigger"] == "manual" and moment["reason"] == "manual" and moment["source_interval"] == [done["start_offset"], done["end_offset"]]
        assert abs(moment["end"] - done["seconds"]) <= 0.15 and moment["start"] == 0.0
        # the buffer stayed bounded while the stream kept running, and disk matches the database (nothing orphaned)
        for count in range(10, len(producer.rows) + 1):
            run.publish(count)
            recorder.tick_once()
        assert w.recording(view["id"])["media_seconds"] >= 30
        state = w.recording(view["id"])
        assert state["buffered_seconds"] <= w.lim.buffer_seconds + 2 * SEGMENT, state
        on_disk = sorted(p.name for p in w.store.recording_dir(view["id"]).glob("seg-*.ts"))
        assert len(on_disk) <= state["segments"] + 1          # + the segment still being written
        assert w.store.disk_bytes(view["id"]) < 50_000_000
        w.store.request_stop("u1", view["id"])
        recorder.tick_once()
        assert w.recording(view["id"])["state"] == "stopped"
    finally:
        recorder.shutdown()


def test_a_render_holding_the_heavy_lease_delays_the_capture_but_not_the_recording(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, buffer_seconds=6)
    try:
        view = w.store.create_recording("u1", "fixture:main", "fixture", "Controlled stream", limits=w.lim)
        w.start_recorder()
        wait_for(lambda: w.recording(view["id"])["media_seconds"] >= 8, 40, what="8 s of media")
        assert w.heavy.acquire("worker-render", now=w.store.now(), lease_seconds=600)       # a normal render is running
        capture = w.store.create_capture("u1", view["id"], 4, "k", limits=w.lim)
        before = w.recording(view["id"])["media_seconds"]
        wait_for(lambda: w.recording(view["id"])["media_seconds"] >= before + 8, 30, what="recording to continue")
        held = w.store.get_capture("u1", capture["id"])
        assert held["state"] in ("waiting_segment", "queued") and held["job_id"] is None      # not saved while the render holds the lease
        # its segments are pinned: they are still on disk although the buffer is only 6 s and 8+ s have been recorded since
        files = {p.name for p in w.store.recording_dir(view["id"]).glob("seg-*.ts")}
        needed = {s["filename"] for s in w.store.segments_for(view["id"], capture["start_offset"], capture["end_offset"])}
        assert needed and needed <= files
        w.heavy.release("worker-render")
        done = wait_for(lambda: (c := w.store.get_capture("u1", capture["id"]))["state"] in ("job_created", "failed") and c, 60, what="capture saved")
        assert done["state"] == "job_created"
        check_clip(w, done)
        wait_for(lambda: w.recording(view["id"])["buffered_seconds"] <= w.lim.buffer_seconds + 2 * SEGMENT, 20, what="buffer to shrink once unpinned")
    finally:
        w.close()


def test_recorder_crash_is_recovered_with_a_new_fence_the_gap_recorded_and_the_queued_capture_saved_once(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, buffer_seconds=60, lease_ttl=3)
    try:
        view = w.store.create_recording("u1", "fixture:main", "fixture", "Controlled stream", limits=w.lim)
        first = w.start_recorder()
        wait_for(lambda: w.recording(view["id"])["segments"] >= 4, 40, what="4 segments")
        assert w.heavy.acquire("worker-render", now=w.store.now(), lease_seconds=600)
        capture = w.store.create_capture("u1", view["id"], 6, "k", limits=w.lim)
        wait_for(lambda: w.store.get_capture("u1", capture["id"])["state"] == "queued", 20, what="capture queued")
        seq_before = w.store.snapshot(view["id"])["next_seq"]
        fence_before = w.database.session_factory().__enter__().execute(__import__("sqlalchemy").text("select lease_fence from live_recordings")).scalar()
        w.crash(first)                                           # SIGKILL ffmpeg; no lease release, no shutdown
        w.heavy.release("worker-render")
        time.sleep(1.0)
        second = w.start_recorder()
        done = wait_for(lambda: (c := w.store.get_capture("u1", capture["id"]))["state"] in ("job_created", "failed") and c, 90, what="queued capture saved after restart")
        assert done["state"] == "job_created", done
        check_clip(w, done)
        snapshot = wait_for(lambda: (s := w.store.snapshot(view["id"])) and s["next_seq"] > seq_before + 1 and s, 40, what="recording to resume")
        assert snapshot["state"] == "recording" and len(snapshot["gaps"]) == 1 and snapshot["gaps"][0]["seconds"] >= 1.0
        with w.database.session_factory() as db:
            fence_after = db.execute(__import__("sqlalchemy").text("select lease_fence from live_recordings")).scalar()
            assert fence_after > fence_before and db.query(LiveCaptureRecord).count() == 1
        assert len(list((tmp_path / "uploads" / "sources").glob("*.mp4"))) == 1 and w.jobs.get(done["job_id"]).id == f"upload-{done['upload_id']}"
        seqs = sorted(int(p.name.split("-")[1].split(".")[0]) for p in w.store.recording_dir(view["id"]).glob("seg-*.ts"))
        assert len(seqs) == len(set(seqs)) and seqs[0] == 0                                   # numbering continued: nothing overwritten
        # a moment that spans the outage is flagged, and the saved clip still has exactly the selected length
        gap_at = snapshot["gaps"][0]["at"]
        wait_for(lambda: w.recording(view["id"])["media_seconds"] >= gap_at + 6, 40, what="media after the gap")
        spanning = w.store.create_capture("u1", view["id"], 12, "spans-the-gap", limits=w.lim)
        assert spanning["has_gap"] is True and spanning["start_offset"] < gap_at < spanning["end_offset"], (spanning, gap_at)
        saved = wait_for(lambda: (c := w.store.get_capture("u1", spanning["id"]))["state"] in ("job_created", "failed") and c, 90, what="the spanning capture")
        assert saved["state"] == "job_created" and abs(lm.describe(w.source(saved["upload_id"]))["duration"] - saved["seconds"]) <= 0.2
    finally:
        w.close()
