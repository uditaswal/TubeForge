"""Monitoring and reconnects with real ffmpeg and a controlled stream whose online/offline state a test flips."""
from __future__ import annotations

import json
import threading
import time

import pytest

from test_live_recorder import World, wait_for
from tubeforge.db.live_clips import LiveRecordingRecord
from tubeforge.live_clips import analysis as analysis_module
from tubeforge.live_clips import creators as creators_module
from tubeforge.live_clips.analysis import AnalysisWorker
from tubeforge.live_clips.assembly import CaptureAssembler
from tubeforge.live_clips.creators import CreatorStore, Monitor
from tubeforge.live_clips.limits import LiveLimits
from tubeforge.live_clips.recorder import Recorder


class StreamWorld(World):
    def __init__(self, tmp, monkeypatch, **limit_changes):
        super().__init__(tmp, monkeypatch, buffer_seconds=120)
        self.lim = LiveLimits(**{**self.lim.__dict__, "poll_seconds": 2, "offline_stop_seconds": 6, "reconnect_attempts": 2, **limit_changes})
        for module in (creators_module, analysis_module):
            monkeypatch.setattr(module, "current_limits", lambda: self.lim)
        self.creators = CreatorStore(self.database.session_factory, self.store)

    def fixture(self, **spec):
        (self.tmp / "fixtures" / "main.json").write_text(json.dumps(spec))

    def start_recorder(self, with_analysis=False, transcriber=None) -> Recorder:
        assembler = CaptureAssembler(self.store, self.database.session_factory, self.create_job)
        analysis = AnalysisWorker(self.store, heavy=self.heavy, transcriber=transcriber) if with_analysis else None
        recorder = Recorder(self.store, assembler, self.heavy, tick=0.4, monitor=Monitor(self.creators, self.store), analysis=analysis)
        threading.Thread(target=recorder.run, daemon=True).start()
        self.recorders.append(recorder)
        return recorder

    def recordings(self):
        with self.database.session_factory() as db:
            return [(r.id, r.origin, r.state, r.error, r.reconnects) for r in db.query(LiveRecordingRecord).order_by(LiveRecordingRecord.created_at)]


def test_monitored_creator_goes_live_drops_reconnects_ends_and_goes_live_again(tmp_path, monkeypatch):
    w = StreamWorld(tmp_path, monkeypatch)
    try:
        w.fixture(online=False)
        creator = w.creators.create("u1", "Controlled creator", "fixture:main")
        w.start_recorder()
        w.creators.update("u1", creator["id"], monitoring_enabled=True)
        wait_for(lambda: w.creators.get("u1", creator["id"])["state"] == "offline", 20, what="offline state")
        assert w.recordings() == []                                                      # nothing is recorded while the creator is offline
        # goes live: a stream that ends by itself after 9 s, which looks like a dropped connection
        w.fixture(online=True, seconds=9)
        first = wait_for(lambda: w.recordings() and w.recordings()[0], 20, what="a recording started by the monitor")
        assert first[1] == "monitor"
        wait_for(lambda: w.creators.get("u1", creator["id"])["state"] == "recording", 15, what="creator recording")
        # the stream drops after 9 s but the creator is still live: the same recording reconnects
        wait_for(lambda: w.recording(first[0])["reconnects"] >= 1 and w.recording(first[0])["state"] == "recording" and w.recording(first[0])["media_seconds"] > 11, 40, what="reconnect")
        assert len(w.recordings()) == 1                                                  # a reconnect is not a new recording
        # the creator goes offline for good: the recording ends after the offline-stop time, and says why
        w.fixture(online=False)
        ended = wait_for(lambda: (r := w.recordings()[0]) and r[2] == "stopped" and r, 60, what="recording to end")
        assert "The stream ended" in ended[3]
        wait_for(lambda: w.creators.get("u1", creator["id"])["state"] == "offline", 15, what="offline again")
        assert len(w.recordings()) == 1
        # live again: a new recording starts (exactly one)
        w.fixture(online=True)
        wait_for(lambda: len(w.recordings()) == 2 and w.recordings()[1][2] == "recording", 30, what="second recording")
        wait_for(lambda: w.creators.get("u1", creator["id"])["state"] == "recording", 15, what="creator recording again")
        assert len(w.recordings()) == 2
        w.creators.update("u1", creator["id"], monitoring_enabled=False)                  # opting out stops it
        wait_for(lambda: w.recordings()[1][2] == "stopped", 20, what="stopped on opt-out")
        assert w.creators.get("u1", creator["id"])["state"] == "off"
    finally:
        w.close()


def test_a_stream_link_that_expires_is_refreshed_without_counting_as_a_failure(tmp_path, monkeypatch):
    w = StreamWorld(tmp_path, monkeypatch)
    try:
        w.fixture(online=True, expires_in=12)
        view = w.store.create_recording("u1", "fixture:main", "fixture", "Expiring link", limits=w.lim)
        w.start_recorder()
        wait_for(lambda: len(list(w.store.recording_dir(view["id"]).glob("list-*.csv"))) >= 2, 45, what="a second run on a fresh link")
        state = wait_for(lambda: (s := w.recording(view["id"]))["state"] == "recording" and s["media_seconds"] > 12 and s, 25, what="media to keep growing on the fresh link")
        assert state["reconnects"] == 0 and state["error"] is None and len(w.recordings()) == 1   # a refresh is not a failure
    finally:
        w.close()


def test_a_source_that_cannot_be_opened_reconnects_with_waits_then_fails_with_the_reason(tmp_path, monkeypatch):
    w = StreamWorld(tmp_path, monkeypatch)
    try:
        w.fixture(online=True, fail="network is unreachable")
        view = w.store.create_recording("u1", "fixture:main", "fixture", "Broken source", limits=w.lim)
        w.start_recorder()
        first = wait_for(lambda: (s := w.recording(view["id"]))["state"] == "reconnecting" and s, 20, what="reconnecting")
        assert "network is unreachable" in first["error"] and first["reconnects"] >= 1
        failed = wait_for(lambda: (s := w.recording(view["id"]))["state"] == "failed" and s, 40, what="failure")
        assert "Gave up after 2 attempts" in failed["error"] and "network is unreachable" in failed["error"]
        # once failed it is no longer claimed: nothing keeps trying behind the operator's back
        time.sleep(3)
        assert w.recording(view["id"])["state"] == "failed"
    finally:
        w.close()
