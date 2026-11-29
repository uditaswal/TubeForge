"""Automatic moment capture: loudness, spoken-phrase and chat triggers against controlled event timelines."""
from __future__ import annotations

import json

import numpy as np
import pytest

import live_media as lm
from test_live_monitor_stream import StreamWorld
from test_live_recorder import wait_for
from tubeforge.core.config import DatabaseConfig
from tubeforge.db.live_clips import LiveCaptureRecord
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.live_clips import analysis as analysis_module
from tubeforge.live_clips.analysis import AnalysisWorker, ChatSpikeDetector, Event, LoudnessDetector, ToneTranscriber, Word, find_phrase
from tubeforge.live_clips.limits import LiveLimits
from tubeforge.live_clips.store import LiveStore

SAMPLE = 16000
LIMITS = LiveLimits(buffer_seconds=600, max_buffer_bytes=10**9, segment_seconds=2, max_capture_seconds=60, max_recordings=2, retention_seconds=3600, min_free_bytes=0,
                    reconnect_attempts=3, moment_before_seconds=6, moment_after_seconds=4, auto_min_gap_seconds=30, auto_max_per_hour=3, loudness_hold_ms=400,
                    analysis_backlog_seconds=10, analysis_budget_seconds=60)


def bed(seconds, db=-50.0, seed=0):
    return np.random.default_rng(seed).normal(0, 10 ** (db / 20), int(seconds * SAMPLE)).astype(np.float32)


def tone(seconds, amp=0.5, freq=660):
    return (amp * np.sin(2 * np.pi * freq * np.arange(int(seconds * SAMPLE)) / SAMPLE)).astype(np.float32)


def run_detector(detector, parts):
    """Feed a list of sample blocks as consecutive 2 s segments."""
    audio, events = np.concatenate(parts), []
    for start in range(0, len(audio), 2 * SAMPLE):
        events += detector.feed(audio[start:start + 2 * SAMPLE], start / SAMPLE)
    return events


def test_the_title_burned_into_a_clip_is_short_and_the_full_reason_is_kept():
    from tubeforge.live_clips.assembly import short_title
    assert short_title("manual", "manual") == "Live moment" and short_title(None, None) == "Live moment"
    assert short_title('Loud moment (34 dB above the recent level); Spoken phrase: "clip that"', "loudness") == "Live moment: loud moment, spoken phrase"
    assert short_title("Chat spike (8 different chatters in 10 s)", "chat") == "Live moment: chat spike"
    assert short_title("Loud moment (30 dB); Loud moment (20 dB)", "loudness") == "Live moment: loud moment"
    assert len(short_title("; ".join(f"Kind{i} (x)" for i in range(40)), "loudness")) <= 60


def test_loudness_trigger_fires_on_a_sustained_burst_and_ignores_a_click_or_a_constantly_loud_stream():
    events = run_detector(LoudnessDetector(10, 400), [bed(12), tone(1.5), bed(8), tone(0.1), bed(6), tone(0.6), bed(6)])
    assert [round(e.time, 1) for e in events] == [12.0, 27.6]                 # the 0.1 s click at 21.5 s never fires
    assert all(e.kind == "loudness" and "dB above the recent level" in e.reason for e in events)
    assert run_detector(LoudnessDetector(10, 400), [tone(20, 0.3)]) == []     # loud from the start is the baseline, not a moment
    assert run_detector(LoudnessDetector(10, 400), [bed(10), tone(1.5), tone(1.5, 0.5, 700)])[0].time == pytest.approx(10.0, abs=0.15)
    assert len(run_detector(LoudnessDetector(10, 400), [bed(10), tone(1.5), bed(0.5), tone(1.5)])) == 1   # one burst, one event (refractory)


class FakeChat:
    def __init__(self, rows):
        self.rows = rows

    def available(self):
        return True, ""

    def messages(self, start, end):
        return [(t, u) for t, u in self.rows if start <= t < end]


def chat_events(rows, distinct=8, window=10, until=80):
    detector = ChatSpikeDetector(FakeChat(rows), distinct, window, 60)
    return detector.feed(float(until), 0.0)


def test_chat_trigger_needs_many_different_chatters_not_one_noisy_one():
    spam = [(20 + i * 0.1, "spammer") for i in range(50)]                       # one person, 50 messages in 5 s
    assert chat_events(spam) == []
    crowd = [(40 + i * 0.3, f"viewer{i}") for i in range(15)]                    # 15 different people in 4.5 s
    found = chat_events(crowd)
    assert len(found) == 1 and found[0].kind == "chat" and "different chatters" in found[0].reason and 36 <= found[0].time <= 45
    steady = [(t, f"regular{t % 3}") for t in range(0, 80)]                      # the same three chat all along
    assert chat_events(steady) == []
    both = chat_events(spam + crowd + steady)
    assert len(both) == 1 and 36 <= both[0].time <= 45                           # noise and background do not hide a real spike


def test_spoken_phrase_trigger_matches_configured_phrases_only():
    audio = np.concatenate([bed(2), tone(0.5, 0.4, 2000), bed(3)])
    words = ToneTranscriber().transcribe(audio, 100.0)
    assert [w.text for w in words] == ["clip", "that"] and words[0].start == pytest.approx(102.0, abs=0.15)
    assert [round(e.time, 1) for e in find_phrase(words, ["clip that"])] == [pytest.approx(102.0, abs=0.15)] and find_phrase(words, ["clip that"])[0].reason == 'Spoken phrase: "clip that"'
    assert find_phrase(words, ["something else"]) == []
    assert find_phrase([Word("Clip,", 1, 2), Word("THAT!", 2, 3)], ["clip that"])                      # case and punctuation do not matter
    assert ToneTranscriber().transcribe(np.concatenate([bed(2), tone(0.1, 0.4, 2000), bed(2)]), 0.0) == []   # a blip is not speech


@pytest.fixture
def world(tmp_path, monkeypatch):
    database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 't.db'}"))
    Base.metadata.create_all(database.engine)
    monkeypatch.setenv("TUBEFORGE_LIVE_FIXTURES", str(tmp_path / "fixtures"))
    (tmp_path / "fixtures").mkdir()
    monkeypatch.setattr(analysis_module, "current_limits", lambda: LIMITS)
    monkeypatch.setattr("tubeforge.live_clips.store.current_limits", lambda: LIMITS)
    store = LiveStore(database.session_factory, tmp_path / "live", clock=lambda: 3_000_000.0)
    return store, database, tmp_path


def seed(store, database, tmp_path, *, provider="fixture", ref="fixture:main", prefs=None, segments=30):
    """A recording with a creator whose automatic triggers are configured; segment rows only (no audio files)."""
    from tubeforge.live_clips.creators import CreatorStore
    creators = CreatorStore(database.session_factory, store)
    creator = creators.create("u1", "Creator", ref if provider == "fixture" else "https://stream.example/live.m3u8", prefs=prefs or {})
    view = store.create_recording("u1", ref if provider == "fixture" else "https://stream.example/live.m3u8", provider, "Live", creator_id=creator["id"], origin="monitor", limits=LIMITS)
    claim = store.claim_recordings("r", 30)[0]
    for seq in range(segments):
        assert store.register_segment(claim, "r", seq=seq, filename=f"seg-{seq:06d}.ts", start_offset=seq * 2.0, duration=2.0, size_bytes=1)
    store.fenced(claim, "r", state="recording", run_wall_start=store.clock() - segments * 2.0, run_media_base=0.0)
    return view["id"], claim


def captures(database):
    with database.session_factory() as db:
        return [(c.trigger_kind, c.reason, round(c.start_offset, 1), round(c.end_offset, 1), c.state) for c in db.query(LiveCaptureRecord).order_by(LiveCaptureRecord.start_offset)]


def test_chat_spike_becomes_a_capture_with_its_reason_and_source_interval_and_single_chatter_does_not(world):
    store, database, tmp = world
    log = [{"t": 20 + i * 0.1, "user": "spammer"} for i in range(50)] + [{"t": 40 + i * 0.3, "user": f"viewer{i}"} for i in range(15)]
    (tmp / "fixtures" / "main.chat.jsonl").write_text("\n".join(json.dumps(r) for r in log))
    rid, claim = seed(store, database, tmp, prefs={"auto": {"chat": {"enabled": True, "distinct": 8, "window_seconds": 10}}})
    worker = AnalysisWorker(store)
    worker.tick()
    rows = captures(database)
    assert len(rows) == 1 and rows[0][0] == "chat" and "Chat spike" in rows[0][1] and "different chatters" in rows[0][1]
    assert rows[0][2] <= 37 <= rows[0][3] <= 52 and 6 <= rows[0][3] - rows[0][2] <= 10        # an interval around the spike, before + after
    status = store.get("u1", rid)["analysis"]
    assert status["chat"]["state"] == "on" and status["counts"]["saved"] == 1 and status["lag_seconds"] == 0
    worker.tick()
    assert len(captures(database)) == 1                                                       # already analysed: nothing is made twice


def test_unavailable_chat_missing_phrases_and_no_transcriber_are_reported_not_hidden(world):
    store, database, tmp = world
    rid, claim = seed(store, database, tmp, provider="direct", prefs={"auto": {"chat": {"enabled": True}, "phrases": {"enabled": True, "list": []}}})
    AnalysisWorker(store).tick()
    status = store.get("u1", rid)["analysis"]
    assert status["chat"]["state"] == "unavailable" and "not available for direct" in status["chat"]["detail"]
    assert status["phrases"]["state"] == "unavailable" and "no phrases are configured" in status["phrases"]["detail"]

    class NoEngine:
        def available(self):
            return False, "no speech-to-text engine (faster-whisper) is installed on the recorder"

        def transcribe(self, samples, start):
            raise AssertionError("must not be called")

    store2 = world[0]
    from tubeforge.live_clips.creators import CreatorStore
    CreatorStore(database.session_factory, store2).update("u1", store2.get("u1", rid)["creator_id"], prefs={"auto": {"phrases": {"enabled": True, "list": ["clip that"]}}})
    AnalysisWorker(store, transcriber=NoEngine()).tick()
    status = store.get("u1", rid)["analysis"]
    assert status["phrases"]["state"] == "unavailable" and "faster-whisper" in status["phrases"]["detail"]
    assert captures(database) == []


def test_analysis_that_cannot_keep_up_says_it_is_delayed_and_stays_within_its_budget(world, monkeypatch):
    store, database, tmp = world
    tight = LiveLimits(**{**LIMITS.__dict__, "analysis_budget_seconds": 4, "analysis_backlog_seconds": 10})
    monkeypatch.setattr(analysis_module, "current_limits", lambda: tight)
    rid, claim = seed(store, database, tmp, prefs={"auto": {"loudness": {"enabled": True, "delta_db": 10}}})
    worker = AnalysisWorker(store)
    assert worker.tick() == 30
    first = store.get("u1", rid)
    assert first["analysis"]["loudness"]["state"] == "delayed" and "behind the recording" in first["analysis"]["loudness"]["detail"] and first["analysis"]["lag_seconds"] > 10
    with database.session_factory() as db:
        from tubeforge.db.live_clips import LiveRecordingRecord
        assert db.get(LiveRecordingRecord, rid).analyzed_seq == 1                              # only 4 s of media (2 segments) in one pass
    for _ in range(14):
        worker.tick()
    caught_up = store.get("u1", rid)["analysis"]
    assert caught_up["loudness"]["state"] == "on" and caught_up["lag_seconds"] == 0


def test_frequency_limits_merge_overlapping_triggers_and_suppress_the_rest(world):
    store, database, tmp = world
    rid, claim = seed(store, database, tmp, prefs={})
    ticks = iter(range(3_000_000, 4_000_000, 5))
    store.clock = lambda: float(next(ticks))   # time moves on between decisions, so the double-click rule does not apply
    worker = AnalysisWorker(store)
    state = analysis_module._State()
    rec = {"id": rid}
    worker.consider(rec, state, Event("loudness", 10.0, "Loud moment (20 dB above the recent level)"), LIMITS)
    worker.consider(rec, state, Event("phrase", 12.0, 'Spoken phrase: "clip that"'), LIMITS)           # the same moment: merged
    worker.consider(rec, state, Event("chat", 25.0, "Chat spike (9 different chatters in 10 s)"), LIMITS)  # 15 s after: inside the 30 s minimum gap
    worker.consider(rec, state, Event("loudness", 50.0, "Loud moment (18 dB above the recent level)"), LIMITS)
    rows = captures(database)
    assert state.counts == {"saved": 2, "suppressed": 1, "merged": 1}
    assert [r[0] for r in rows] == ["loudness", "loudness"] and "Loud moment" in rows[0][1] and 'Spoken phrase: "clip that"' in rows[0][1]
    assert rows[0][2:4] == (4.0, 14.0) and rows[1][2:4] == (44.0, 54.0)
    for n, t in enumerate((90.0, 130.0, 170.0)):                                                         # the hourly cap (3) is reached
        worker.consider(rec, state, Event("loudness", t, f"Loud moment {n}"), LIMITS)
    assert len(captures(database)) == 3 and state.counts["suppressed"] == 3


def test_automatic_moments_across_a_reconnect_with_real_ffmpeg(tmp_path, monkeypatch):
    w = StreamWorld(tmp_path, monkeypatch, auto_min_gap_seconds=10, moment_before_seconds=6, moment_after_seconds=4, phrase_window_seconds=10,
                    analysis_backlog_seconds=30, analysis_budget_seconds=30)
    from tubeforge.live_clips.assembly import CaptureAssembler
    from tubeforge.live_clips.recorder import Recorder
    from tubeforge.live_clips.creators import Monitor
    producer = lm.RecordedSegments(tmp_path, monkeypatch, seconds=22, bursts=[[8, 1.5], [16, .1]], tones=[[11, .5]])
    analysis_worker = AnalysisWorker(w.store, heavy=w.heavy, transcriber=ToneTranscriber())
    recorder = Recorder(w.store, CaptureAssembler(w.store, w.database.session_factory, w.create_job), w.heavy)
    try:
        # the timeline repeats on reconnect: a loud burst at 8 s (1.5 s long), a spoken marker at 11 s, a 0.1 s click at 16 s, then the stream ends at 22 s
        w.fixture(online=True, seconds=22, bursts=[[8, 1.5], [16, 0.1]], tones=[[11, 0.5]])
        creator = w.creators.create("u1", "Controlled creator", "fixture:main", prefs={"auto": {"loudness": {"enabled": True, "delta_db": 10}, "phrases": {"enabled": True, "list": ["clip that"]}}})
        w.creators.update("u1", creator["id"], monitoring_enabled=True)
        Monitor(w.creators, w.store).tick()
        recording_id = w.recordings()[0][0]
        recorder.tick_once()
        for attempt in range(2):
            run = producer.runs[attempt]
            for count in range(1, len(producer.rows) + 1):
                run.publish(count)
                recorder.tick_once()
                analysis_worker.tick()
                recorder.process_one_capture("test-auto-capture")
            run.returncode = 0
            recorder.tick_once()  # real supervision records the reconnect
            if attempt == 0:
                recorder.tick_once()  # resolve the next run with a new segment sequence
        assert w.recording(recording_id)["media_seconds"] >= 44
        assert w.recording(recording_id)["reconnects"] >= 1
        # Ending the second run flushes the post-roll/phrase hold without a third connection.
        w.store.request_stop("u1", recording_id)
        recorder.tick_once()
        analysis_worker.tick()
        while recorder.process_one_capture("test-auto-capture"):
            pass
        rows = w.store.list_captures("u1", recording_id)
        rows = sorted(rows, key=lambda c: c["start_offset"])
        assert len(rows) == 2 and all(r["state"] == "job_created" for r in rows), rows                 # the click and everything already analysed made nothing
        first, second = rows
        assert first["trigger"] == "loudness" and "Loud moment" in first["reason"] and 'Spoken phrase: "clip that"' in first["reason"]       # the burst and the spoken marker are one moment
        assert first["start_offset"] <= 8.3 and first["end_offset"] >= 11.0 and 9.0 <= first["seconds"] <= 10.1
        assert second["start_offset"] >= 22 and "Loud moment" in second["reason"], [(r["trigger"], r["reason"], r["start_offset"], r["end_offset"]) for r in rows]                        # found again after the reconnect, in the new run
        analysis = w.recording(recording_id)["analysis"]
        assert analysis["counts"]["saved"] == 2 and analysis["counts"]["merged"] >= 1 and analysis["loudness"]["state"] == "on"
        # ground truth in the saved clip: the burst and the marker are where the persisted interval says they are
        info = lm.describe(w.source(first["upload_id"]))
        assert abs(info["duration"] - first["seconds"]) <= 0.2
        wanted = [8.0 - first["start_offset"], 11.0 - first["start_offset"]]
        assert len(info["beeps"]) >= 2 and all(min(abs(b - x) for b in info["beeps"]) <= 0.35 for x in wanted), (info["beeps"], wanted)
        moment = json.loads(w.source(first["upload_id"]).with_suffix(".moment.json").read_text())
        assert moment["trigger"] == "loudness" and "Loud moment" in moment["reason"] and moment["source_interval"] == [first["start_offset"], first["end_offset"]]
    finally:
        recorder.shutdown()
