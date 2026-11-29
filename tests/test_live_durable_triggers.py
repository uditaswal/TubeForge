"""Stage 1: automatic live triggers are stored, settle once, and survive restarts and a busy database."""
from __future__ import annotations

import pytest
from sqlalchemy.exc import OperationalError

from test_live_triggers import LIMITS, captures, seed, world  # noqa: F401  (shared fixtures)
from tubeforge.db.live_clips import LiveRecordingRecord, LiveTriggerRecord
from tubeforge.live_clips import analysis as analysis_module
from tubeforge.live_clips.analysis import AnalysisWorker, Event
from tubeforge.live_clips.limits import LiveLimits
from tubeforge.live_clips.store import LiveBusy

AUTO = {"auto": {"loudness": {"enabled": True, "delta_db": 10}}}


def triggers(database):
    with database.session_factory() as db:
        return [(t.kind, t.time_key, t.state, t.capture_id is not None) for t in db.query(LiveTriggerRecord).order_by(LiveTriggerRecord.event_time)]


def test_a_stored_trigger_survives_the_worker_dying_and_becomes_exactly_one_capture(world):
    store, database, tmp = world
    rid, _ = seed(store, database, tmp, prefs=AUTO)
    assert store.advance_analysis(rid, 5, [Event("loudness", 20.0, "Loud moment (22 dB above the recent level)")]) == 1   # then the worker is "killed"
    assert triggers(database) == [("loudness", 200, "pending", False)] and captures(database) == []
    for _ in range(3):                                                           # every restart is a brand-new worker with no memory
        AnalysisWorker(store).tick()
    assert [c[:2] for c in captures(database)] == [("loudness", "Loud moment (22 dB above the recent level)")]
    assert triggers(database) == [("loudness", 200, "captured", True)]


def test_a_detector_that_replays_after_a_restart_stores_each_moment_once(world):
    store, database, tmp = world
    rid, _ = seed(store, database, tmp, prefs=AUTO)
    event = Event("phrase", 33.3, 'Spoken phrase: "clip that"')
    assert store.advance_analysis(rid, 4, [event]) == 1
    assert store.advance_analysis(rid, 4, [event]) == 0                          # the same audio analysed again
    assert store.advance_analysis(rid, 2, []) == 0
    with database.session_factory() as db:
        assert db.get(LiveRecordingRecord, rid).analyzed_seq == 4                # the position never moves backwards
    AnalysisWorker(store).tick()
    AnalysisWorker(store).tick()
    assert len(captures(database)) == 1


def test_overlapping_triggers_settle_as_one_capture_plus_merged(world):
    store, database, tmp = world
    rid, _ = seed(store, database, tmp, prefs=AUTO)
    store.advance_analysis(rid, 5, [Event("loudness", 20.0, "Loud moment (20 dB)"), Event("phrase", 21.5, 'Spoken phrase: "clip that"')])
    AnalysisWorker(store).tick()
    rows = captures(database)
    assert len(rows) == 1 and "Loud moment" in rows[0][1] and "Spoken phrase" in rows[0][1]
    assert sorted(t[2] for t in triggers(database)) == ["captured", "merged"]


def test_settling_a_trigger_twice_is_refused_and_a_repeated_decision_makes_no_second_capture(world):
    store, database, tmp = world
    rid, _ = seed(store, database, tmp, prefs={})
    store.advance_analysis(rid, 5, [Event("loudness", 20.0, "Loud moment")])
    pending = store.pending_triggers(rid)[0]
    worker, state, event = AnalysisWorker(store), analysis_module._State(), Event("loudness", 20.0, "Loud moment", pending["id"])
    worker.consider({"id": rid}, state, event, LIMITS)
    worker.consider({"id": rid}, state, event, LIMITS)                          # a crash after the capture but before the settle looks like this
    assert len(captures(database)) == 1
    assert store.resolve_trigger(pending["id"], "failed") is False              # compare-and-set: already settled
    assert triggers(database)[0][2] == "captured"


def test_audio_waiting_for_transcription_is_not_marked_analysed(world):
    store, database, tmp = world

    class Engine:
        def available(self):
            return True, ""

        def transcribe(self, samples, start):
            return []
    rid, _ = seed(store, database, tmp, segments=3, prefs={"auto": {"phrases": {"enabled": True, "list": ["clip that"]}}})
    AnalysisWorker(store, transcriber=Engine()).tick()
    with database.session_factory() as db:
        assert db.get(LiveRecordingRecord, rid).analyzed_seq == -1             # a restart reads these segments again: no phrase is lost


def test_a_busy_database_is_retried_then_reported_not_swallowed(world, monkeypatch):
    store, database, tmp = world
    rid, _ = seed(store, database, tmp, prefs=AUTO)
    locked = OperationalError("UPDATE", {}, Exception("database is locked"))
    calls = {"n": 0}
    real = store.advance_analysis

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise locked
        return real(*args, **kwargs)
    monkeypatch.setattr(store, "advance_analysis", flaky)
    assert AnalysisWorker(store).tick() == 30 and calls["n"] == 3               # two lock errors, then success within the window

    tight = LiveLimits(**{**LIMITS.__dict__, "db_retry_seconds": 0})
    monkeypatch.setattr(analysis_module, "current_limits", lambda: tight)
    monkeypatch.setattr(store, "advance_analysis", lambda *a, **k: (_ for _ in ()).throw(locked))
    AnalysisWorker(store).tick()                                                # does not raise, does not hide it
    status = store.get("u1", rid)["analysis"]
    assert status["analysis"]["state"] == "delayed" and "database is busy" in status["analysis"]["detail"]
    with pytest.raises(LiveBusy):
        store.retrying(lambda: (_ for _ in ()).throw(locked), 0)
    with pytest.raises(OperationalError):                                       # only lock errors are retried
        store.retrying(lambda: (_ for _ in ()).throw(OperationalError("x", {}, Exception("syntax error"))), 5)


def test_migration_0041_round_trip(tmp_path):
    from argparse import Namespace
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect
    root = Path(__file__).resolve().parents[1]
    url = f"sqlite:///{tmp_path / 'm.db'}"
    config = Config(str(root / "alembic.ini")); config.set_main_option("script_location", str(root / "migrations")); config.cmd_opts = Namespace(x=[f"database_url={url}"])
    command.upgrade(config, "20261125_0040")
    assert "live_triggers" not in inspect(create_engine(url)).get_table_names()
    command.upgrade(config, "20261125_0041")
    engine = create_engine(url)
    assert {u["name"] for u in inspect(engine).get_unique_constraints("live_triggers")} == {"uq_live_trigger_moment"}
    command.downgrade(config, "20261125_0040")
    assert "live_triggers" not in inspect(create_engine(url)).get_table_names()
    command.upgrade(config, "head")


def test_a_finished_recording_still_settles_its_pending_triggers_and_flushes_its_last_audio(world):
    store, database, tmp = world
    rid, claim = seed(store, database, tmp, prefs=AUTO)
    store.advance_analysis(rid, 29, [Event("phrase", 55.0, 'Spoken phrase: "clip that"')])
    store.fenced(claim, "r", state="stopped")                                   # the stream ended right after the phrase
    AnalysisWorker(store).tick()
    assert [c[:2] for c in captures(database)] == [("phrase", 'Spoken phrase: "clip that"')] and triggers(database)[0][2] == "captured"
    AnalysisWorker(store).tick()                                               # nothing left to settle: no second capture
    assert len(captures(database)) == 1


def test_the_last_short_stretch_of_a_finished_recording_is_transcribed(world):
    store, database, tmp = world
    heard = []

    class Engine:
        def available(self):
            return True, ""

        def transcribe(self, samples, start):
            heard.append((round(start, 1), round(len(samples) / 16000, 1)))
            return []
    rid, claim = seed(store, database, tmp, segments=3, prefs={"auto": {"phrases": {"enabled": True, "list": ["clip that"]}}})
    store.fenced(claim, "r", state="stopped")
    AnalysisWorker(store, transcriber=Engine()).tick()
    assert len(heard) == 1                                                     # 6 s of audio is below the 20 s window, but the recording is over
