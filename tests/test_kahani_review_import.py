"""The importer puts a finished kahani folder into Day review, unapproved, with the QA result bound to the exact final bytes."""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_kahani_pipeline import produce  # noqa: F401  (builds a real folder with fakes)
from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.pipeline import kahani_review_import as kri

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required")


@pytest.fixture
def app(tmp_path):
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'review.db'}"), auth=AuthConfig(enabled=True))
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    with TestClient(create_app(settings)) as client:
        runtime = client.app.state.runtime
        runtime.auth.create_admin("operator", "correct-horse-battery-staple")
        client.post("/login", json={"username": "operator", "password": "correct-horse-battery-staple"})
        yield client, runtime
    db.dispose()


def test_import_lists_the_short_for_review_unapproved_with_qa_bound_to_its_bytes(app, tmp_path):
    client, runtime = app
    _, out = produce(tmp_path)
    info = kri.import_for_review(runtime, out.directory, short_id="kahani-test", publish_at=datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc),
                                 artifact_root=tmp_path / "artifacts", qa=lambda folder: (0, "PASS stub"))
    item = client.get("/api/batch-plans/review").json()[0]
    assert item["production_state"] == "final_ready" and item["state"] == "needs_review" and item["decision"] is None   # nothing approved
    assert item["preview_url"] and item["available"] and item["qa_ok"] is True
    assert item["checksum"] == info["final_sha256"] and item["script"]["profile"] == "m6-content-kahani-v1"
    assert (Path(info["artifact_dir"]) / "reference" / "mix" / "audio-provenance.json").is_file()


def test_a_failing_qa_leaves_approve_disabled_and_a_changed_final_is_detected(app, tmp_path):
    client, runtime = app
    _, out = produce(tmp_path)
    info = kri.import_for_review(runtime, out.directory, short_id="kahani-bad", publish_at=datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc),
                                 artifact_root=tmp_path / "artifacts", qa=lambda folder: (1, "FAIL stub"))
    assert client.get("/api/batch-plans/review").json()[0]["qa_ok"] is False
    final = Path(info["artifact_dir"]) / "final.mp4"
    final.write_bytes(final.read_bytes() + b"x")                                  # the exact reviewed bytes changed
    assert client.get("/api/batch-plans/review").json()[0]["available"] is False


def test_an_incomplete_folder_is_refused_before_any_database_write(app, tmp_path):
    client, runtime = app
    (tmp_path / "empty").mkdir()
    with pytest.raises(kri.ImportError_, match="missing"):
        kri.import_for_review(runtime, tmp_path / "empty", short_id="x", publish_at=datetime(2026, 12, 1, tzinfo=timezone.utc), artifact_root=tmp_path / "a")
    assert client.get("/api/batch-plans/review").json() == []


def test_record_prefix_is_what_the_database_stores_for_readers_that_see_the_files_elsewhere(app, tmp_path):
    from sqlalchemy import select

    from tubeforge.db.models import ArtifactRecord

    client, runtime = app
    _, out = produce(tmp_path)
    info = kri.import_for_review(runtime, out.directory, short_id="kahani-rel", publish_at=datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc),
                                 artifact_root=tmp_path / "host", qa=lambda folder: (0, "PASS stub"), record_prefix="data/artifacts")
    with runtime.database.session_factory() as session:
        paths = {a.name: a.path for a in session.scalars(select(ArtifactRecord).where(ArtifactRecord.job_id == info["job_id"]))}
    assert paths["final"] == f"data/artifacts/{info['job_id']}/final.mp4" and (tmp_path / "host" / info["job_id"] / "final.mp4").is_file()
