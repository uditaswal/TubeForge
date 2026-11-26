"""Durable, owner-bound clip uploads: sessions, parts, finalization, cleanup (service level, fake probe)."""
from __future__ import annotations

import asyncio
import hashlib
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update

from tubeforge.api.clip_uploads import clip_request_for_upload
from tubeforge.clipping.stored_upload import engine_reference, parse_stored_upload_url, stored_upload_url
from tubeforge.core.config import DatabaseConfig
from tubeforge.db.clip_uploads import ClipUploadPartRecord, ClipUploadSessionRecord
from tubeforge.db.models import Base
from tubeforge.db.repositories import JobRepository
from tubeforge.db.session import create_database
from tubeforge.pipeline import clip_uploads as module
from tubeforge.pipeline.clip_uploads import ClipUploadService, Limits, UploadConflict, UploadInvalid, UploadNotFound

LIMITS = Limits(max_bytes=50_000_000, max_seconds=3600, chunk_bytes=4000, session_hours=24, keep_days=7, min_free_bytes=0)
GOOD = {"video": True, "audio": True, "duration": 120.0}


@pytest.fixture(autouse=True)
def small_limits(monkeypatch):
    monkeypatch.setattr(module, "current_limits", lambda: LIMITS)
    monkeypatch.setattr(module, "MIN_CHUNK_BYTES", 1000)


class Harness:
    def __init__(self, tmp_path: Path, probe=lambda path: GOOD):
        self.database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'uploads.db'}"))
        Base.metadata.create_all(self.database.engine)
        self.root, self.jobs, self.calls = tmp_path / "store", JobRepository(self.database.session_factory), []
        self.probe = probe
        self.service = self.new_service()

    def create_job(self, job_id, options, upload_id, duration):
        self.calls.append(job_id)
        with self.service.sessions() as db:
            name = db.get(ClipUploadSessionRecord, upload_id).filename
        return self.jobs.create(job_id, clip_request_for_upload(upload_id, name, options)).id

    def new_service(self) -> ClipUploadService:
        return ClipUploadService(self.database.session_factory, self.root, create_job=self.create_job, probe=lambda path: self.probe(path))


def payload(size: int = 9500) -> bytes:
    return os.urandom(size)


def upload_all(service, owner, session, data: bytes, skip=()):
    chunk = session["chunk_bytes"]
    for index in range(session["total_chunks"]):
        if index not in skip:
            service.put_part(owner, session["id"], index, data[index * chunk:(index + 1) * chunk])


def test_marker_urls_round_trip_and_reject_lookalikes():
    upload_id = "a" * 32
    assert parse_stored_upload_url(stored_upload_url(upload_id)) == upload_id
    assert engine_reference(upload_id, "mp4") == f"upload://{upload_id}.mp4"
    for bad in ("https://example.com/" + upload_id, "http://uploads.tubeforge.invalid/" + upload_id, "https://uploads.tubeforge.invalid/../x", None, ""):
        assert parse_stored_upload_url(bad) is None


def test_create_validates_type_size_and_owner_isolation(tmp_path):
    h = Harness(tmp_path)
    with pytest.raises(UploadInvalid):
        h.service.create("u1", "notes.txt", 100)
    with pytest.raises(UploadInvalid):
        h.service.create("u1", "big.mp4", LIMITS.max_bytes + 1)
    session = h.service.create("u1", "My clip!.MP4", 9500)
    assert session["total_chunks"] == 3 and session["state"] == "open" and session["filename"] == "My clip_.MP4"
    for call in (lambda: h.service.status("u2", session["id"]), lambda: h.service.put_part("u2", session["id"], 0, b"x" * 4000),
                 lambda: h.service.finish("u2", session["id"], {}), lambda: h.service.cancel("u2", session["id"])):
        with pytest.raises(UploadNotFound):
            call()
    assert h.service.status("u1", session["id"])["received_parts"] == []


def test_parts_are_idempotent_and_validated(tmp_path):
    h = Harness(tmp_path)
    data = payload()
    session = h.service.create("u1", "a.mp4", len(data))
    sid, chunk = session["id"], session["chunk_bytes"]
    first = data[:chunk]
    assert h.service.put_part("u1", sid, 0, first, hashlib.sha256(first).hexdigest()) == {"part": 0, "duplicate": False}
    assert h.service.put_part("u1", sid, 0, first)["duplicate"] is True
    with pytest.raises(UploadConflict):
        h.service.put_part("u1", sid, 0, payload(chunk))
    with pytest.raises(UploadInvalid):
        h.service.put_part("u1", sid, 1, b"short")
    with pytest.raises(UploadInvalid):
        h.service.put_part("u1", sid, 1, data[chunk:2 * chunk], "0" * 64)
    with pytest.raises(UploadInvalid):
        h.service.put_part("u1", sid, 9, first)
    status = h.service.status("u1", sid)
    assert status["received_parts"] == [0] and status["received_bytes"] == chunk and 0 < status["progress"] < 1
    assert not list((h.root / "incoming" / sid).glob("*.tmp"))


def test_missing_parts_are_refused_then_resume_completes_exactly_one_job(tmp_path):
    h = Harness(tmp_path)
    data = payload()
    session = h.service.create("u1", "a.mp4", len(data))
    upload_all(h.service, "u1", session, data, skip={1})
    with pytest.raises(UploadConflict, match="missing"):
        h.service.finish("u1", session["id"], {"clip_count": 2})
    assert h.service.status("u1", session["id"])["state"] == "open"
    # A restart in the middle: a fresh service object resumes from the database and disk.
    again = h.new_service()
    assert again.status("u1", session["id"])["received_parts"] == [0, 2]
    again.put_part("u1", session["id"], 1, data[session["chunk_bytes"]:2 * session["chunk_bytes"]])
    first = again.finish("u1", session["id"], {"clip_count": 2})
    second = again.finish("u1", session["id"], {"clip_count": 2})
    assert first == second and first["state"] == "complete" and first["job_id"] == f"upload-{session['id']}"
    assert h.calls == [first["job_id"]]
    stored = h.root / "sources" / f"{session['id']}.mp4"
    assert stored.read_bytes() == data and first["sha256"] == hashlib.sha256(data).hexdigest()
    assert not (h.root / "incoming" / session["id"]).exists()
    assert h.jobs.get(first["job_id"]).request.source_url is not None
    assert parse_stored_upload_url(h.jobs.get(first["job_id"]).request.source_url) == session["id"]


def test_failed_job_creation_keeps_the_source_and_finishing_again_succeeds(tmp_path):
    h = Harness(tmp_path)
    data = payload()
    session = h.service.create("u1", "a.mp4", len(data))
    upload_all(h.service, "u1", session, data)
    real, state = h.service.create_job, {"fail": True}

    def flaky(job_id, options, upload_id, duration):
        if state["fail"]:
            raise RuntimeError("database busy")
        return real(job_id, options, upload_id, duration)

    h.service.create_job = flaky
    with pytest.raises(RuntimeError):
        h.service.finish("u1", session["id"], {})
    assert h.service.status("u1", session["id"])["state"] == "open"
    state["fail"] = False
    done = h.service.finish("u1", session["id"], {})
    assert done["job_id"] == f"upload-{session['id']}" and h.calls == [done["job_id"]]


def test_invalid_media_is_rejected_and_cleaned_up(tmp_path):
    h = Harness(tmp_path, probe=lambda path: {"video": False, "audio": True, "duration": 30.0})
    data = payload()
    session = h.service.create("u1", "a.mp4", len(data))
    upload_all(h.service, "u1", session, data)
    with pytest.raises(UploadInvalid, match="not a playable video"):
        h.service.finish("u1", session["id"], {})
    status = h.service.status("u1", session["id"])
    assert status["state"] == "rejected" and h.calls == []
    assert not (h.root / "sources" / f"{session['id']}.mp4").exists() and not (h.root / "incoming" / session["id"]).exists()
    with pytest.raises(UploadConflict):
        h.service.put_part("u1", session["id"], 0, data[:4000])
    h2 = Harness(tmp_path / "long", probe=lambda path: {"video": True, "audio": True, "duration": LIMITS.max_seconds + 5})
    s2 = h2.service.create("u1", "a.mp4", len(data))
    upload_all(h2.service, "u1", s2, data)
    with pytest.raises(UploadInvalid, match="limit"):
        h2.service.finish("u1", s2["id"], {})


def test_cancel_removes_parts_but_never_a_finished_upload(tmp_path):
    h = Harness(tmp_path)
    data = payload()
    session = h.service.create("u1", "a.mp4", len(data))
    upload_all(h.service, "u1", session, data, skip={2})
    assert h.service.cancel("u1", session["id"])["state"] == "cancelled"
    assert h.service.cancel("u1", session["id"])["state"] == "cancelled"  # repeated cancel is fine
    assert not (h.root / "incoming" / session["id"]).exists()
    with pytest.raises(UploadConflict):
        h.service.put_part("u1", session["id"], 2, data[8000:])
    done_session = h.service.create("u1", "b.mp4", len(data))
    upload_all(h.service, "u1", done_session, data)
    h.service.finish("u1", done_session["id"], {})
    with pytest.raises(UploadConflict):
        h.service.cancel("u1", done_session["id"])
    assert (h.root / "sources" / f"{done_session['id']}.mp4").is_file()


def test_reclaim_frees_abandoned_work_and_preserves_sources_a_job_uses(tmp_path):
    h = Harness(tmp_path)
    data = payload()
    abandoned = h.service.create("u1", "old.mp4", len(data))
    upload_all(h.service, "u1", abandoned, data, skip={2})
    kept = h.service.create("u1", "kept.mp4", len(data))
    upload_all(h.service, "u1", kept, data)
    h.service.finish("u1", kept["id"], {})
    orphan = h.service.create("u1", "orphan.mp4", len(data))
    upload_all(h.service, "u1", orphan, data)
    h.service.finish("u1", orphan["id"], {})
    stray = h.root / "incoming" / ("f" * 32)
    stray.mkdir()
    os.utime(stray, (0, 0))
    old = datetime.now(UTC) - timedelta(days=30)
    with h.database.session_factory.begin() as db:
        db.execute(update(ClipUploadSessionRecord).where(ClipUploadSessionRecord.id == abandoned["id"]).values(expires_at=old))
        db.execute(update(ClipUploadSessionRecord).where(ClipUploadSessionRecord.id.in_((kept["id"], orphan["id"]))).values(updated_at=old))
    from tubeforge.db.models import PipelineJobRecord
    with h.database.session_factory.begin() as db:
        db.delete(db.get(PipelineJobRecord, f"upload-{orphan['id']}"))  # its job was deleted
    counts = h.service.reclaim()
    assert counts["expired"] == 1 and counts["stray"] == 1 and counts["sources"] == 1
    assert not (h.root / "incoming" / abandoned["id"]).exists() and not stray.exists()
    assert (h.root / "sources" / f"{kept['id']}.mp4").is_file()          # a job still uses it
    assert not (h.root / "sources" / f"{orphan['id']}.mp4").exists()     # nothing uses it any more
    with h.database.session_factory() as db:
        assert db.get(ClipUploadSessionRecord, kept["id"]).state == "complete"


def test_stored_source_resolves_after_restart_for_the_clip_engine(tmp_path, monkeypatch):
    from tubeforge.clips.media.upload_ingest import materialize_stored_upload
    h = Harness(tmp_path)
    data = payload()
    session = h.service.create("u1", "a.mp4", len(data))
    upload_all(h.service, "u1", session, data)
    h.service.finish("u1", session["id"], {})
    monkeypatch.setenv("TUBEFORGE_CLIP_UPLOAD_ROOT", str(h.root))
    reference = engine_reference(session["id"], "mp4")
    found = asyncio.run(materialize_stored_upload(reference))
    assert found == h.root / "sources" / f"{session['id']}.mp4" and found.read_bytes() == data
    for bad in ("upload://../../etc/passwd", f"upload://{'0' * 32}.mp4", "upload://x.mp4", "https://example.com/a.mp4", f"upload://{session['id']}.exe"):
        assert asyncio.run(materialize_stored_upload(bad)) is None
