"""Revision-to-outcome report: exact joins, supersession, missing and unavailable observations, separate accounts."""
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import (AnalyticsSnapshotRecord, ArtifactRecord, Base, ClipRevisionRecord, DestinationDeliveryRecord, PipelineJobRecord,
                                 PublishingAssetRecord, SocialAccountRecord)
from tubeforge.db.session import create_database
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_outcomes import report

NOW = datetime(2026, 11, 26, tzinfo=UTC)
REQ = {"production_mode": "source_clip", "topic": "t"}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture
def world(tmp_path):
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'o.db'}"))
    Base.metadata.create_all(db.engine)
    files = tmp_path / "f"
    files.mkdir()

    def job(job_id, **request):
        with db.session_factory.begin() as s:
            s.add(PipelineJobRecord(id=job_id, request_json=json.dumps({**REQ, **request}), state="final_ready", attempt_count=0, created_at=NOW, updated_at=NOW))

    def artifact(job_id, stage, name, checksum, text=None):
        path = files / f"{job_id}-{name}.json"
        path.write_text(text or "{}")
        with db.session_factory.begin() as s:
            s.add(ArtifactRecord(job_id=job_id, stage=stage.value, name=name, path=str(path), checksum_sha256=checksum, provenance_json="{}", created_at=NOW))

    def revision(rid, parent, clip_name, checksum):
        with db.session_factory.begin() as s:
            s.add(ClipRevisionRecord(id=rid, job_id=parent, clip_id="cid-" + clip_name, clip_name=clip_name, base_checksum="b" * 64, request_key=sha(rid), edit_json="{}",
                                     source_identity_checksum="s" * 64, actor="u", state="ready", created_at=NOW, updated_at=NOW))
        artifact(rid, JobState.CLIP_RENDERING, "clip_revision_" + rid, checksum)

    def publish(delivery_id, asset_sha, job_id, account="acct1", remote="vid1", metadata=None, platform="youtube"):
        with db.session_factory.begin() as s:
            if s.get(SocialAccountRecord, account) is None:
                s.add(SocialAccountRecord(id=account, platform=platform, display_name="Account " + account, auth_type="oauth", status="connected", disabled=False, created_at=NOW, updated_at=NOW))
            asset = s.query(PublishingAssetRecord).filter_by(sha256=asset_sha).first()
            if asset is None:
                asset = PublishingAssetRecord(id=delivery_id + "-a", sha256=asset_sha, staged_path="x", source_job_id=job_id, size_bytes=1, duration_seconds=1.0, width=1080, height=1920, state="ready", created_at=NOW)
                s.add(asset)
                s.flush()
            s.add(DestinationDeliveryRecord(id=delivery_id, publish_job_id="p" + delivery_id, asset_id=asset.id, account_id=account, platform=platform, external_account_id="e", edition=0, state="published",
                                            required=True, metadata_json=json.dumps(metadata or {}), remote_id=remote, remote_url="https://example.test/" + str(remote), attempt_count=1, created_at=NOW, updated_at=NOW))

    def snapshot(remote, views, status="ok", at=0, provenance=None):
        with db.session_factory.begin() as s:
            s.add(AnalyticsSnapshotRecord(publication_identity="pi", remote_video_id=remote, channel_id="ch", snapshot_identity=sha(f"{remote}{at}{views}"), report_start=NOW, report_end=NOW + timedelta(days=1),
                                          observed_at=NOW + timedelta(days=at), status=status, views=views, impressions=None, metrics_json="{}", provenance_json=json.dumps(provenance or {}), created_at=NOW))
    return SimpleNamespace_(db=db, job=job, artifact=artifact, revision=revision, publish=publish, snapshot=snapshot)


class SimpleNamespace_:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def test_the_published_bytes_are_joined_to_their_exact_revision_and_metrics(world):
    w = world
    w.job("src")
    w.artifact("src", JobState.SOURCE_INSPECTING, "source_metadata", sha("m"), json.dumps({"id": "VID", "url": "https://v/1", "title": "A long talk"}))
    w.artifact("src", JobState.CLIP_RENDERING, "clip_001", sha("original-1"))
    w.revision("r" * 32, "src", "clip_001", sha("rev-1"))
    w.artifact("src", JobState.FINAL_RENDERING, "final", sha("rev-1"))
    w.job("child", clip_of=f"{'s' * 0}src:clip_001:{'a' * 64}")
    w.publish("d1", sha("rev-1"), "child", metadata={"thumbnail_sha256": sha("thumb"), "disclosure_review": {"reviewed_identity": sha("review")}})
    w.snapshot("vid1", 120, provenance={"origin": "fixture import"})
    [row] = report(w.db.session_factory)
    assert row["published_render"] == {"kind": "revision", "revision_id": "r" * 32} and row["clip_id"] == "cid-clip_001" and row["superseded"] is False
    assert row["source_video"]["title"] == "A long talk" and row["thumbnail_sha256"] == sha("thumb") and row["review_identity"] == sha("review")
    assert row["metrics"]["state"] == "observed" and row["metrics"]["views"] == 120 and row["metrics"]["origin"] == "fixture import"
    assert row["account_name"] == "Account acct1" and row["published_video_sha256"] == sha("rev-1")


def test_multiple_revisions_stale_selection_original_and_separate_accounts(world):
    w = world
    w.job("src")
    w.artifact("src", JobState.CLIP_RENDERING, "clip_001", sha("orig"))
    w.revision("a" * 32, "src", "clip_001", sha("rev-a"))
    w.revision("b" * 32, "src", "clip_001", sha("rev-b"))
    w.artifact("src", JobState.FINAL_RENDERING, "final", sha("rev-b"))               # the creator now has revision b selected
    w.job("c1", clip_of=f"src:clip_001:{'a' * 64}")
    w.publish("d-orig", sha("orig"), "c1", account="acct1", remote="v-orig")
    w.publish("d-a", sha("rev-a"), "c1", account="acct1", remote="v-a")
    w.publish("d-b", sha("rev-b"), "c1", account="acct2", remote="v-b")
    rows = {r["delivery_id"]: r for r in report(w.db.session_factory)}
    assert rows["d-orig"]["published_render"]["kind"] == "original" and rows["d-a"]["published_render"]["revision_id"] == "a" * 32 and rows["d-b"]["published_render"]["revision_id"] == "b" * 32
    assert (rows["d-orig"]["superseded"], rows["d-a"]["superseded"], rows["d-b"]["superseded"]) == (True, True, False)     # only b is still the selected final
    assert rows["d-b"]["account_id"] == "acct2" and rows["d-a"]["account_id"] == "acct1"


def test_missing_deleted_and_failed_observations_are_unavailable_never_zero(world):
    w = world
    w.job("src")
    w.artifact("src", JobState.CLIP_RENDERING, "clip_001", sha("orig"))
    w.job("c", clip_of=f"src:clip_001:{'a' * 64}")
    w.publish("none", sha("orig"), "c", remote="v-none")
    w.snapshot("v-gone", None, status="deleted")
    w.publish("gone", sha("orig") + "", "c", account="acct2", remote="v-gone")
    rows = {r["delivery_id"]: r for r in report(w.db.session_factory)}
    assert rows["none"]["metrics"]["state"] == "unavailable" and "no observation" in rows["none"]["metrics"]["reason"] and "views" not in rows["none"]["metrics"]
    assert rows["gone"]["metrics"]["state"] == "unavailable" and "deleted" in rows["gone"]["metrics"]["reason"]


def test_an_unmatched_file_and_non_clip_publications_are_labelled_or_left_out(world):
    w = world
    w.job("src")
    w.artifact("src", JobState.CLIP_RENDERING, "clip_001", sha("orig"))
    w.job("c", clip_of=f"src:clip_001:{'a' * 64}")
    w.publish("odd", sha("something else"), "c", remote="v-odd")
    w.job("short", production_mode="reference_short")
    w.publish("short", sha("short"), "short", remote="v-short")
    rows = report(w.db.session_factory)
    assert [r["delivery_id"] for r in rows] == ["odd"] and rows[0]["published_render"]["kind"] == "unknown"
