"""Clip uploads through the signed-in API: auth, ownership, resume, duplicate finish, one job, settings."""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base
from tubeforge.pipeline import clip_uploads as module


def make_video(path: Path) -> bytes:
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=3", "-f", "lavfi", "-i", "sine=duration=3",
                    "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-y", str(path)], check=True, timeout=60)
    return path.read_bytes()


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("TUBEFORGE_CLIP_UPLOAD_ROOT", str(tmp_path / "store"))
    monkeypatch.setattr(module, "MIN_CHUNK_BYTES", 1000)
    settings = Settings(app=AppConfig(name="TubeForge test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'api.db'}"), auth=AuthConfig(enabled=True))
    settings.pipeline.voice.artifact_root = tmp_path / "artifacts"
    settings.pipeline.source_clips.enabled = True
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    app.state.runtime.auth.create_admin("alice", "correct-horse-battery-staple")
    app.state.runtime.auth.create_admin("bob", "correct-horse-battery-staple-2")
    with TestClient(app) as alice, TestClient(app) as bob:
        for client, name, password in ((alice, "alice", "correct-horse-battery-staple"), (bob, "bob", "correct-horse-battery-staple-2")):
            assert client.post("/login", json={"username": name, "password": password}).status_code == 200
        yield app, alice, bob, tmp_path


def headers(client):
    return {"x-csrf-token": client.cookies.get("tubeforge_csrf")}


def test_upload_flow_resume_duplicate_finish_and_owner_isolation(api):
    app, alice, bob, tmp_path = api
    video = make_video(tmp_path / "clip.mp4")
    assert len(video) > 3000
    with TestClient(app) as anonymous:
        assert anonymous.post("/api/clip-uploads", json={"filename": "a.mp4", "size_bytes": 10}, headers={"x-csrf-token": "x"}).status_code in (401, 403)
    started = alice.post("/api/clip-uploads", json={"filename": "clip.mp4", "size_bytes": len(video), "chunk_bytes": 1000}, headers=headers(alice))
    assert started.status_code == 201, started.text
    session = started.json()
    sid, chunk = session["id"], session["chunk_bytes"]
    part = lambda i: video[i * chunk:(i + 1) * chunk]
    put = lambda client, i, body=None: client.put(f"/api/clip-uploads/{sid}/parts/{i}", content=part(i) if body is None else body, headers=headers(client))
    # Another signed-in user sees nothing of it.
    assert bob.get(f"/api/clip-uploads/{sid}").status_code == 404
    assert put(bob, 0).status_code == 404
    assert bob.post(f"/api/clip-uploads/{sid}/finish", json={}, headers=headers(bob)).status_code == 404
    assert bob.delete(f"/api/clip-uploads/{sid}", headers=headers(bob)).status_code == 404
    # Upload all but the last part, "interrupt", and resume from the reported state.
    for i in range(session["total_chunks"] - 1):
        assert put(alice, i).status_code == 200
    assert put(alice, 0).json()["duplicate"] is True
    assert put(alice, 1, body=b"x" * chunk).status_code == 409
    resumed = alice.get(f"/api/clip-uploads/{sid}").json()
    assert resumed["received_parts"] == list(range(session["total_chunks"] - 1)) and resumed["state"] == "open"
    early = alice.post(f"/api/clip-uploads/{sid}/finish", json={"clip_count": 2}, headers=headers(alice))
    assert early.status_code == 409 and "missing" in early.json()["detail"]
    assert put(alice, session["total_chunks"] - 1).status_code == 200
    options = {"clip_count": 2, "max_duration_seconds": 30, "captions_enabled": True, "guidance": "find the intro"}
    results = [alice.post(f"/api/clip-uploads/{sid}/finish", json=options, headers=headers(alice)) for _ in range(3)]
    assert [r.status_code for r in results] == [200, 200, 200]
    assert len({r.json()["job_id"] for r in results}) == 1 and results[0].json()["sha256"] == hashlib.sha256(video).hexdigest()
    jobs = [j for j in alice.get("/api/jobs").json() if j["id"].startswith("upload-")]
    assert len(jobs) == 1 and jobs[0]["id"] == f"upload-{sid}"
    job = app.state.runtime.jobs.get(jobs[0]["id"])
    assert job.request.production_mode == "source_clip" and job.request.clip_count == 2 and job.request.captions_enabled is True
    assert job.request.notes == ("find the intro",) and job.request.topic == "clip"
    assert (tmp_path / "store" / "sources" / f"{sid}.mp4").read_bytes() == video
    assert alice.delete(f"/api/clip-uploads/{sid}", headers=headers(alice)).status_code == 409  # a job uses it


def test_rejections_and_cancel(api):
    app, alice, bob, tmp_path = api
    assert alice.post("/api/clip-uploads", json={"filename": "doc.pdf", "size_bytes": 10}, headers=headers(alice)).status_code == 422
    assert alice.post("/api/clip-uploads", json={"filename": "v.mp4", "size_bytes": 10 * 10**12}, headers=headers(alice)).status_code == 422
    junk = b"not a video at all" * 400
    started = alice.post("/api/clip-uploads", json={"filename": "v.mp4", "size_bytes": len(junk), "chunk_bytes": 1000}, headers=headers(alice)).json()
    chunk = started["chunk_bytes"]
    for i in range(started["total_chunks"]):
        assert alice.put(f"/api/clip-uploads/{started['id']}/parts/{i}", content=junk[i * chunk:(i + 1) * chunk], headers=headers(alice)).status_code == 200
    rejected = alice.post(f"/api/clip-uploads/{started['id']}/finish", json={}, headers=headers(alice))
    assert rejected.status_code == 422 and "not a playable video" in rejected.json()["detail"]
    assert not [j for j in alice.get("/api/jobs").json() if j["id"].startswith("upload-")]
    second = alice.post("/api/clip-uploads", json={"filename": "v.mp4", "size_bytes": 5000, "chunk_bytes": 1000}, headers=headers(alice)).json()
    assert alice.delete(f"/api/clip-uploads/{second['id']}", headers=headers(alice)).json()["state"] == "cancelled"
    assert alice.put(f"/api/clip-uploads/{second['id']}/parts/0", content=b"x" * 1000, headers=headers(alice)).status_code == 409


def test_clips_page_has_the_upload_panel_and_settings_are_listed(api):
    app, alice, bob, tmp_path = api
    page = alice.get("/clips").text
    for needle in ("Clip a local recording", "uploadFile", "/api/clip-uploads", "Choose the same file again to resume"):
        assert needle in page
    keys = {item["key"] for item in alice.get("/api/runtime-settings").json()["settings"]}
    assert {"clip_uploads.max_gb", "clip_uploads.max_minutes", "clip_uploads.chunk_mb", "clip_uploads.session_hours", "clip_uploads.keep_days", "clip_uploads.min_free_gb"} <= keys
