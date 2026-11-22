"""A source clip needs current explicit review, independent of batch topics."""
import hashlib
import json
from types import SimpleNamespace

import pytest
from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.db.repositories import Artifact, ArtifactRepository, ApprovalRepository, JobRepository
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.domain.states import ApprovalGate, JobState
from tubeforge.pipeline.youtube_review import reviewed_youtube_disclosure


@pytest.fixture
def reviewed_clip(tmp_path):
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'review.db'}"))
    Base.metadata.create_all(db.engine)
    jobs = JobRepository(db.session_factory)
    jobs.create("clip", ContentRequest(
        topic="Clip", angle="Review", target_duration_seconds=30, language="en",
        audience="general", prompt_version="source-clip-v1", production_mode="source_clip",
        source_url="https://example.com/video",
        sources=(SourceReference(source_id="source", url="https://example.com/video", title="Source"),),
    ))
    jobs.update_state("clip", JobState.FINAL_READY)
    root = tmp_path / "artifacts"
    folder = root / "clip"
    folder.mkdir(parents=True)
    repo = ArtifactRepository(db.session_factory)

    def save(stage, name, content):
        path = folder / (name + (".mp4" if name == "final" else ".json"))
        path.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        repo.save(Artifact("clip", stage, name, str(path), digest, {}))
        return digest

    video = save(JobState.FINAL_RENDERING, "final", b"reviewed video")
    qa = save(JobState.FINAL_READY, "quality_report", json.dumps({
        "profile": "source-clip-v1", "passed": True, "final_checksum_sha256": video,
    }).encode())
    thumb = folder / "publishing"
    thumb.mkdir()
    (thumb / "thumbnail.jpg").write_bytes(b"reviewed jpeg")
    thumb_hash = hashlib.sha256(b"reviewed jpeg").hexdigest()
    (thumb / "thumbnail.json").write_text(json.dumps({"file": "thumbnail.jpg", "sha256": thumb_hash}))
    rights = {"basis": "owned", "evidence": "Original recording owned by operator",
              "attribution": "", "platform_disclosure_required": False}
    evidence = {"version": "clip-review-v1", "job_id": "clip", "final_checksum": video,
                "thumbnail_checksum": thumb_hash, "quality_checksum": qa, "rights": rights}
    identity = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    record = save(JobState.FINAL_RENDERING, "clip_disclosure_record",
                  json.dumps({"rights": rights, "evidence": evidence, "reviewed_identity": identity}).encode())
    ApprovalRepository(db.session_factory).record(
        "review", "clip", ApprovalGate.CLIP_REVIEW, actor="operator",
        reviewed_identity=identity, audit={"record_sha256": record},
    )
    asset = SimpleNamespace(source_job_id="clip", sha256=video)
    reviews = SimpleNamespace(exports=SimpleNamespace(artifact_root=root))
    return db, asset, reviews, folder, identity


def test_clip_review_does_not_require_batch_topic(reviewed_clip):
    db, asset, reviews, _, identity = reviewed_clip
    with db.session_factory() as session:
        assert reviewed_youtube_disclosure(session, asset, reviews)["reviewed_identity"] == identity


@pytest.mark.parametrize("changed", ["final.mp4", "quality_report.json", "clip_disclosure_record.json", "publishing/thumbnail.jpg"])
def test_clip_gate_rejects_changed_review_evidence(reviewed_clip, changed):
    db, asset, reviews, folder, _ = reviewed_clip
    (folder / changed).write_bytes(b"changed")
    with db.session_factory() as session, pytest.raises(ValueError):
        reviewed_youtube_disclosure(session, asset, reviews)


def test_clip_gate_requires_an_explicit_approval(reviewed_clip):
    from sqlalchemy import delete
    from tubeforge.db.models import ApprovalRecord
    db, asset, reviews, _, _ = reviewed_clip
    with db.session_factory.begin() as session:
        session.execute(delete(ApprovalRecord))
    with db.session_factory() as session, pytest.raises(ValueError, match="explicit clip"):
        reviewed_youtube_disclosure(session, asset, reviews)


def test_clip_gate_rejects_legacy_placeholder_qa(reviewed_clip):
    db, asset, reviews, folder, _ = reviewed_clip
    path = folder / "quality_report.json"
    path.write_text(json.dumps({"passed": True, "final_checksum_sha256": asset.sha256}))
    ArtifactRepository(db.session_factory).save(Artifact(
        "clip", JobState.FINAL_READY, "quality_report", str(path),
        hashlib.sha256(path.read_bytes()).hexdigest(), {},
    ))
    with db.session_factory() as session, pytest.raises(ValueError, match="source-clip-v1"):
        reviewed_youtube_disclosure(session, asset, reviews)
