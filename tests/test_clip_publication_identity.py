"""Clip preparation and subsequent approval must fingerprint the same inputs."""
from types import SimpleNamespace

import pytest

from tubeforge.core.config import PublicationPreparationConfig
from tubeforge.domain.states import JobState
from tubeforge.pipeline.orchestrator import PipelineOrchestrator


@pytest.fixture
def clip_publication(monkeypatch):
    pipeline = object.__new__(PipelineOrchestrator)
    pipeline.publication_config = PublicationPreparationConfig()
    job = SimpleNamespace(id="clip-job", request=SimpleNamespace(
        production_mode="source_clip", topic="Talk", source_url="https://example.com/talk",
    ))
    artifacts = {
        "final": SimpleNamespace(path="final.mp4", checksum_sha256="video-hash"),
        "thumbnail": SimpleNamespace(path="thumbnail.png", checksum_sha256="thumb-hash"),
    }
    documents = {
        "final_manifest": {"render_identity": "render-id"},
        "source_metadata": {"id": "source-id", "title": "Talk"},
        "clip_manifest": {"clips": [{"candidate": {"start_time": "00:10", "end_time": "00:40"}}]},
    }

    def replace(job_id, stage, name, value):
        documents[name] = value

    monkeypatch.setattr(pipeline, "_required_artifact", lambda jid, stage, name: artifacts[name])
    monkeypatch.setattr(pipeline, "_valid_artifact", lambda jid, stage, name: artifacts.get(name))
    monkeypatch.setattr(pipeline, "_required_json", lambda jid, stage, name: documents[name])
    monkeypatch.setattr(pipeline, "_load_json_artifact", lambda jid, stage, name: documents.get(name))
    monkeypatch.setattr(pipeline, "_replace_json", replace)
    # Satisfy the existing thumbnail checkpoint so this test isolates identities.
    from tubeforge.pipeline.publication import identity as publication_identity
    inputs = {
        "final_checksum": "video-hash", "title": "Talk",
        "template_version": "source-clip-thumbnail-v1",
        "dimensions": [pipeline.publication_config.thumbnail_width, pipeline.publication_config.thumbnail_height],
    }
    documents["thumbnail_provenance"] = {"thumbnail_identity": publication_identity(inputs)}
    return pipeline, job, artifacts, documents


def test_clip_prepare_and_approval_recheck_have_identical_identity(clip_publication):
    pipeline, job, _, documents = clip_publication
    pipeline._source_clip_publication_checkpoints(job, None)
    prepared = documents["publication_package"]
    checked = pipeline._publication_package(job)
    assert checked == prepared
    assert checked["provenance"]["source_clip"]["source_external_id"] == "source-id"


@pytest.mark.parametrize("changed", ["video", "thumbnail", "candidate"])
def test_clip_approval_identity_changes_with_reviewed_inputs(clip_publication, changed):
    pipeline, job, artifacts, documents = clip_publication
    pipeline._source_clip_publication_checkpoints(job, None)
    identity = documents["publication_package"]["publication_identity"]
    if changed == "candidate":
        documents["clip_manifest"]["clips"][0]["candidate"]["start_time"] = "00:11"
    else:
        artifacts["final" if changed == "video" else "thumbnail"].checksum_sha256 = "changed"
    assert pipeline._publication_package(job)["publication_identity"] != identity


def test_generated_video_package_keeps_variants_without_clip_provenance(clip_publication):
    pipeline, job, _, documents = clip_publication
    pipeline._source_clip_publication_checkpoints(job, None)
    job.request.production_mode = "generated"
    del documents["source_metadata"]
    del documents["clip_manifest"]
    package = pipeline._publication_package(job)
    assert package["variants"]
    assert "source_clip" not in package["provenance"]
