"""Upload integration-review fixes: part publication, fenced finalization, dependent-job retention, lease Setting."""
from __future__ import annotations

import hashlib
import os
import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select, update

from tubeforge.api.clip_uploads import clip_request_for_upload
from tubeforge.core import runtime_settings
from tubeforge.db.clip_uploads import ClipUploadPartRecord, ClipUploadSessionRecord
from tubeforge.db.models import PipelineJobRecord
from tubeforge.pipeline import clip_uploads as module
from tubeforge.pipeline.clip_uploads import Limits, UploadConflict

from test_clip_uploads import Harness, payload, upload_all  # noqa: F401  (shared fixture/helpers)

LIMITS = Limits(max_bytes=50_000_000, max_seconds=3600, chunk_bytes=4000, session_hours=24, keep_days=7, min_free_bytes=0)


@pytest.fixture(autouse=True)
def small_limits(monkeypatch):
    monkeypatch.setattr(module, "current_limits", lambda: LIMITS)
    monkeypatch.setattr(module, "MIN_CHUNK_BYTES", 1000)


def fresh(tmp_path, size=9500):
    harness = Harness(tmp_path)
    session = harness.service.create("owner", "game.mp4", size, 4000)
    return harness, session, payload(size)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---- P1: concurrent chunks ---------------------------------------------------------------------------------------------------

def test_concurrent_same_size_parts_keep_exactly_the_acknowledged_bytes(tmp_path, monkeypatch):
    harness, session, _ = fresh(tmp_path)
    first, second = os.urandom(4000), os.urandom(4000)
    barrier, seen, real = threading.Barrier(2), threading.local(), os.fsync

    def rendezvous(fd):  # both requests are past the "is it stored yet?" lookup and about to claim the part
        if not getattr(seen, "done", False):
            seen.done = True
            barrier.wait(timeout=10)
        return real(fd)
    monkeypatch.setattr(module.os, "fsync", rendezvous)
    outcomes = {}

    def send(name, data):
        try:
            outcomes[name] = harness.service.put_part("owner", session["id"], 0, data)
        except UploadConflict as error:
            outcomes[name] = error
    threads = [threading.Thread(target=send, args=("a", first)), threading.Thread(target=send, args=("b", second))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    winners = [name for name, value in outcomes.items() if isinstance(value, dict)]
    assert len(winners) == 1 and sum(isinstance(v, UploadConflict) for v in outcomes.values()) == 1
    with harness.service.sessions() as db:
        recorded = db.get(ClipUploadPartRecord, (session["id"], 0)).sha256
    on_disk = (harness.root / "incoming" / session["id"] / "000000.part").read_bytes()
    assert sha(on_disk) == recorded == sha(first if winners[0] == "a" else second)


def test_crash_between_the_row_and_the_file_is_repaired_by_the_retry(tmp_path, monkeypatch):
    harness, session, data = fresh(tmp_path)
    real, armed = module.os.replace, {"n": 0}

    def crash_once(src, dst):
        if str(dst).endswith("000000.part") and armed["n"] == 0:
            armed["n"] = 1
            raise OSError("crash before promotion")
        return real(src, dst)
    monkeypatch.setattr(module.os, "replace", crash_once)
    with pytest.raises(OSError):
        harness.service.put_part("owner", session["id"], 0, data[:4000])
    assert 0 not in harness.service.status("owner", session["id"])["received_parts"]  # recorded but not on disk: not received
    assert harness.service.put_part("owner", session["id"], 0, data[:4000])["duplicate"] is True  # same bytes repair it
    assert 0 in harness.service.status("owner", session["id"])["received_parts"]
    upload_all(harness.service, "owner", session, data, skip={0})
    result = harness.service.finish("owner", session["id"], {})
    assert result["sha256"] == sha(data)


def test_a_tampered_part_is_caught_and_the_upload_recovers_with_the_exact_bytes(tmp_path):
    harness, session, data = fresh(tmp_path)
    upload_all(harness.service, "owner", session, data)
    part = harness.root / "incoming" / session["id"] / "000001.part"
    part.write_bytes(bytes(4000))  # same size, different content
    with pytest.raises(UploadConflict, match="damaged"):
        harness.service.finish("owner", session["id"], {})
    status = harness.service.status("owner", session["id"])
    assert status["state"] == "open" and 1 not in status["received_parts"]
    harness.service.put_part("owner", session["id"], 1, data[4000:8000])
    assert harness.service.finish("owner", session["id"], {})["sha256"] == sha(data)
    assert (harness.root / "sources" / f"{session['id']}.mp4").read_bytes() == data


# ---- P1: fenced finalizers ------------------------------------------------------------------------------------------------------

def expire(harness, upload_id, seconds=3600):
    with harness.service.sessions.begin() as db:
        row = db.get(ClipUploadSessionRecord, upload_id)
        row.finalizing_since = (row.finalizing_since.replace(tzinfo=UTC) - timedelta(seconds=seconds))


def test_a_suspended_owner_cannot_touch_the_replacement_owners_upload(tmp_path):
    harness, session, data = fresh(tmp_path)
    upload_all(harness.service, "owner", session, data)
    service = harness.service
    token_a, *_ = service._claim("owner", session["id"], datetime.now(UTC), 600)
    with pytest.raises(UploadConflict, match="being finalized"):
        service._claim("owner", session["id"], datetime.now(UTC), 600)           # a live lease is respected
    expire(harness, session["id"])
    token_b, *_ = service._claim("owner", session["id"], datetime.now(UTC), 600)  # expired: explicit takeover
    assert token_b != token_a and service._hold(session["id"], token_b) and not service._hold(session["id"], token_a)
    incoming = harness.root / "incoming" / session["id"]
    (incoming / "assembled.b.tmp").write_bytes(b"owner B staging")
    service._release(session["id"], token_a)                     # A resumes and tries to release...
    service._reject(session["id"], "A thinks it is invalid", token_a)  # ...and to reject and clean up
    with service.sessions() as db:
        row = db.get(ClipUploadSessionRecord, session["id"])
        assert row.state == "finalizing" and row.error is None
    assert (incoming / "assembled.b.tmp").exists() and len(list(incoming.glob("*.part"))) == 3
    with pytest.raises(UploadConflict, match="took over"):
        service._require_hold(session["id"], token_a)


def test_two_expired_claimants_cannot_both_win(tmp_path):
    harness, session, data = fresh(tmp_path)
    upload_all(harness.service, "owner", session, data)
    token, *_ = harness.service._claim("owner", session["id"], datetime.now(UTC), 600)
    expire(harness, session["id"])
    results, barrier = [], threading.Barrier(2)

    def contend():
        barrier.wait(timeout=10)
        try:
            results.append(harness.service._claim("owner", session["id"], datetime.now(UTC), 600)[0])
        except UploadConflict as error:
            results.append(error)
    threads = [threading.Thread(target=contend) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(not isinstance(item, Exception) for item in results) == 1


def test_a_stale_owner_cannot_complete_and_the_new_owner_still_finishes_once(tmp_path):
    harness, session, data = fresh(tmp_path)
    upload_all(harness.service, "owner", session, data)
    service = harness.service
    stale, *_ = service._claim("owner", session["id"], datetime.now(UTC), 600)
    expire(harness, session["id"])
    result = service.finish("owner", session["id"], {})          # replacement owner completes everything
    assert result["state"] == "complete" and result["sha256"] == sha(data) and len(harness.calls) == 1
    assert not service._hold(session["id"], stale)
    assert service.finish("owner", session["id"], {})["job_id"] == result["job_id"] and len(harness.calls) == 1


def test_the_finalization_lease_is_a_setting_read_at_the_point_of_use(tmp_path, monkeypatch):
    monkeypatch.undo()  # use the real current_limits, with an isolated settings file
    store = runtime_settings.RuntimeSettings(tmp_path / "rs.json")
    monkeypatch.setattr(runtime_settings, "_shared", store)
    assert module.current_limits().finalize_lease_seconds == 600
    from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
    store.update("clip_uploads.finalize_lease_seconds", 90, "test", Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url="sqlite:///x.db")))
    assert module.current_limits().finalize_lease_seconds == 90
    assert "clip_uploads.finalize_lease_seconds" in runtime_settings.BY_KEY


# ---- P1: dependent jobs keep the source ------------------------------------------------------------------------------------------

def test_a_retained_revision_keeps_the_source_after_the_original_job_is_removed(tmp_path):
    harness, session, data = fresh(tmp_path)
    upload_all(harness.service, "owner", session, data)
    result = harness.service.finish("owner", session["id"], {})
    source = harness.root / "sources" / f"{session['id']}.mp4"
    child = clip_request_for_upload(session["id"], "game.mp4", {}).model_copy(update={"clip_of": f"{'b' * 32}:clip_001:{'a' * 64}"})
    harness.jobs.create("revision-child", child)
    with harness.service.sessions.begin() as db:
        db.execute(delete(PipelineJobRecord).where(PipelineJobRecord.id == result["job_id"]))
        db.execute(update(ClipUploadSessionRecord).where(ClipUploadSessionRecord.id == session["id"]).values(updated_at=datetime.now(UTC) - timedelta(days=30)))
    assert harness.service.reclaim()["sources"] == 0 and source.is_file()
    with harness.service.sessions.begin() as db:
        db.execute(delete(PipelineJobRecord).where(PipelineJobRecord.id == "revision-child"))
    assert harness.service.reclaim()["sources"] == 1 and not source.exists()
