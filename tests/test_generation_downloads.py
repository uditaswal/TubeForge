"""Generations: a finished video and its thumbnail are viewable and downloadable as real files, not only as diagnostics JSON."""
import hashlib
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from tubeforge.api.app import DASHBOARD_HTML, create_app
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base
from tubeforge.db.repositories import Artifact, ArtifactRepository, JobRepository
from tubeforge.db.session import create_database
from tubeforge.reference.import_bundle import import_reference


@pytest.fixture
def client_and_job(tmp_path):
    database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'db.sqlite'}"))
    Base.metadata.create_all(database.engine)
    runtime = SimpleNamespace(database=database, jobs=JobRepository(database.session_factory), artifacts=ArtifactRepository(database.session_factory))
    folder = tmp_path / "bundle"
    folder.mkdir()
    for name, data in {"final.mp4": b"video", "cover.jpg": b"cover", "storyboard.jpg": b"board", "script.json": b"{}", "timeline.json": b"{}"}.items():
        (folder / name).write_bytes(data)
    (folder / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((folder / n).read_bytes()).hexdigest()}  {n}\n" for n in ("final.mp4", "cover.jpg")))
    job_id = import_reference(runtime, folder, "Reference", tmp_path / "artifacts")
    thumb = tmp_path / "artifacts" / job_id / "thumbnail.jpg"
    thumb.write_bytes(b"thumb")
    runtime.artifacts.save(Artifact(job_id, __import__("tubeforge.domain.states", fromlist=["JobState"]).JobState.FINAL_RENDERING, "thumbnail", str(thumb), "x", {}))
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=str(database.engine.url)))
    with TestClient(create_app(settings)) as client:
        yield client, job_id
    database.dispose()


def test_download_flag_sends_an_attachment_with_a_real_name(client_and_job):
    client, job_id = client_and_job
    plain = client.get(f"/api/jobs/{job_id}/artifacts/final")
    assert plain.content == b"video" and "attachment" not in plain.headers.get("content-disposition", "")
    named = client.get(f"/api/jobs/{job_id}/artifacts/final?download=1")
    assert named.content == b"video"
    assert named.headers["content-disposition"].startswith("attachment") and f"{job_id[:12]}-final.mp4" in named.headers["content-disposition"]
    thumb = client.get(f"/api/jobs/{job_id}/artifacts/thumbnail?download=1")
    assert thumb.headers["content-type"] == "image/jpeg" and f"{job_id[:12]}-thumbnail.jpg" in thumb.headers["content-disposition"]


def test_missing_artifact_is_still_404_with_download_flag(client_and_job):
    client, job_id = client_and_job
    assert client.get(f"/api/jobs/{job_id}/artifacts/nope?download=1").status_code == 404


def test_generation_cards_offer_video_and_thumbnail_files():
    for label in ("Download video", "View thumbnail", "Download thumbnail"):
        assert label in DASHBOARD_HTML
    assert "?download=1" in DASHBOARD_HTML
