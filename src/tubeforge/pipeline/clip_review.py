"""Validate a checksum-bound clip rights decision for account-backed delivery."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select

from tubeforge.db.models import ApprovalRecord, ArtifactRecord, PipelineJobRecord, JobEventRecord
from tubeforge.domain.states import ApprovalGate, ApprovalStatus, JobState
from tubeforge.pipeline.publishing_assets import READY_STATES


class ClipRights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    basis: str = Field(pattern=r"^(owned|licensed)$")
    evidence: str = Field(min_length=1, max_length=2000)
    attribution: str = Field(max_length=2000)
    platform_disclosure_required: StrictBool


def _hash_file(path: Path, root: Path) -> str:
    if path.is_symlink() or not path.resolve(strict=True).is_relative_to(root.resolve()):
        raise ValueError("clip review file is outside the artifact root")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _document(artifact, root):
    if artifact is None:
        raise ValueError("clip review evidence is missing")
    path = Path(artifact.path)
    if path.stat().st_size > 2_000_000 or _hash_file(path, root) != artifact.checksum_sha256:
        raise ValueError("clip review evidence changed")
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != artifact.checksum_sha256:
        raise ValueError("clip review evidence changed")
    value = json.loads(content)
    if not isinstance(value, dict):
        raise ValueError("clip review evidence must be an object")
    return value


def current_clip_thumbnail(final_path: Path, root: Path):
    """Fingerprint the JPEG shown to the operator by Publishing."""
    thumbnail = final_path.parent / "publishing" / "thumbnail.json"
    if thumbnail.stat().st_size > 2_000_000:
        raise ValueError("clip thumbnail reference is invalid")
    # The JPEG displayed by Publishing is the exact image reviewed.
    _hash_file(thumbnail, root)
    sidecar = json.loads(thumbnail.read_text())
    thumbnail_hash = _hash_file(thumbnail.parent / sidecar["file"], root)
    if sidecar.get("sha256") != thumbnail_hash:
        raise ValueError("clip thumbnail changed")
    return {
        "path": str(thumbnail.parent / sidecar["file"]),
        "checksum_sha256": thumbnail_hash,
        "thumbnail_identity": hashlib.sha256(
            ("publishing-jpeg-v1:" + thumbnail_hash).encode()
        ).hexdigest(),
    }


def clip_review_inputs(session, asset, root, rights):
    """Accept only a current selected final, QA, thumbnail and explicit decision."""
    job = session.get(PipelineJobRecord, asset.source_job_id)
    if job is None or job.claim_owner is not None or job.state not in {state.value for state in READY_STATES}:
        raise ValueError("clip final is unavailable for review")
    artifacts = list(session.scalars(select(ArtifactRecord).where(ArtifactRecord.job_id == job.id)))

    def artifact(stage, name):
        return next((item for item in artifacts if item.stage == stage.value and item.name == name), None)

    final = artifact(JobState.FINAL_RENDERING, "final")
    if final is None or final.checksum_sha256 != asset.sha256 or _hash_file(Path(final.path), root) != asset.sha256:
        raise ValueError("reviewed clip final changed")
    qa_artifact = artifact(JobState.FINAL_READY, "quality_report")
    qa = _document(qa_artifact, root)
    if (qa.get("profile") != "source-clip-v1" or qa.get("passed") is not True
            or qa.get("final_checksum_sha256") != asset.sha256):
        raise ValueError("clip requires current source-clip-v1 quality checks")
    if not rights.evidence.strip():
        raise ValueError("clip rights evidence is required")
    if json.loads(job.request_json).get("clip_revision_id"):
        raise ValueError("select this revision on its source clip before review")
    if json.loads(job.request_json).get("production_mode") != "source_clip":
        raise ValueError("this review is only for source clips")
    thumbnail_hash = current_clip_thumbnail(Path(final.path), root)["checksum_sha256"]
    evidence = {
        "version": "clip-review-v1", "job_id": job.id,
        "final_checksum": asset.sha256, "thumbnail_checksum": thumbnail_hash,
        "quality_checksum": qa_artifact.checksum_sha256,
        "rights": rights.model_dump(),
    }
    final_manifest=artifact(JobState.FINAL_RENDERING,"final_manifest")
    if final_manifest is not None:
        selected=_document(final_manifest,root)
        if selected.get("selection_id"):
            evidence["selection"]={"selection_id":selected["selection_id"],
                                   "revision_id":selected["selected_revision_id"]}
    identity = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    return evidence, identity


def reviewed_clip_disclosure(session, asset, root):
    record_artifact = session.scalar(select(ArtifactRecord).where(
        ArtifactRecord.job_id == asset.source_job_id,
        ArtifactRecord.stage == JobState.FINAL_RENDERING.value,
        ArtifactRecord.name == "clip_disclosure_record",
    ))
    record = _document(record_artifact, root)
    rights = ClipRights.model_validate(record["rights"])
    evidence, identity = clip_review_inputs(session, asset, root, rights)
    if record.get("reviewed_identity") != identity or record.get("evidence") != evidence:
        raise ValueError("clip review does not match current video, thumbnail and evidence")
    approval = session.scalar(select(ApprovalRecord).where(
        ApprovalRecord.job_id == asset.source_job_id,
        ApprovalRecord.gate == ApprovalGate.CLIP_REVIEW.value,
        ApprovalRecord.decision_identity == identity,
        ApprovalRecord.status == ApprovalStatus.APPROVED.value,
    ))
    if approval is None or not approval.actor:
        raise ValueError("explicit clip rights and disclosure approval is required")
    audit = json.loads(approval.audit_json or "{}")
    if audit.get("record_sha256") != record_artifact.checksum_sha256:
        raise ValueError("clip approval evidence changed")
    return {
        "contains_synthetic_media": rights.platform_disclosure_required,
        "reviewed_identity": identity, "evidence_identity": identity,
        "record_sha256": record_artifact.checksum_sha256,
        "thumbnail_sha256": evidence["thumbnail_checksum"],
        **({"selection": evidence["selection"]} if "selection" in evidence else {}),
    }


class ClipReviewService:
    """Prepare and commit evidence using the existing immutable approval store."""

    def __init__(self, sessions, root):
        self.sessions, self.root = sessions, root

    def _preview(self, session, job_id, rights):
        from types import SimpleNamespace
        final = session.scalar(select(ArtifactRecord).where(
            ArtifactRecord.job_id == job_id,
            ArtifactRecord.stage == JobState.FINAL_RENDERING.value,
            ArtifactRecord.name == "final",
        ))
        if final is None:
            raise ValueError("clip final is missing")
        evidence, identity = clip_review_inputs(
            session, SimpleNamespace(source_job_id=job_id, sha256=final.checksum_sha256),
            self.root, rights,
        )
        return {"evidence": evidence, "reviewed_identity": identity}, final

    def preview(self, job_id, rights):
        with self.sessions() as session:
            result, _ = self._preview(session, job_id, rights)
            return result

    def approve(self, job_id, rights, expected_identity, actor):
        import os
        import tempfile
        from uuid import uuid4
        from sqlalchemy import text
        from tubeforge.db.repositories import Artifact, ArtifactRepository, ApprovalRepository

        if not actor:
            raise ValueError("signed-in review actor is required")
        with self.sessions.begin() as session:
            if session.bind.dialect.name == "sqlite":
                session.execute(text("BEGIN IMMEDIATE"))
            session.execute(select(PipelineJobRecord).where(PipelineJobRecord.id == job_id).with_for_update())
            preview, final = self._preview(session, job_id, rights)
            if preview["reviewed_identity"] != expected_identity:
                raise ValueError("clip review changed; preview the current evidence again")
            content = json.dumps({**preview, "rights": rights.model_dump()}, sort_keys=True).encode()
            digest = hashlib.sha256(content).hexdigest()
            folder = Path(final.path).parent / "clip-reviews"
            if folder.is_symlink():
                raise ValueError("clip review directory must not be a symlink")
            folder.mkdir(exist_ok=True)
            target = folder / (digest + ".json")
            if target.exists():
                if _hash_file(target, self.root) != digest:
                    raise ValueError("stored review evidence changed")
            else:
                temporary = None
                try:
                    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
                        temporary = Path(stream.name)
                        stream.write(content)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temporary, target)
                    temporary = None
                finally:
                    if temporary is not None:
                        temporary.unlink(missing_ok=True)
            previous = session.scalar(select(ArtifactRecord).where(
                ArtifactRecord.job_id == job_id,
                ArtifactRecord.stage == JobState.FINAL_RENDERING.value,
                ArtifactRecord.name == "clip_disclosure_record",
            ))
            if previous is None or previous.checksum_sha256 != digest:
                from datetime import UTC, datetime
                session.add(JobEventRecord(
                    job_id=job_id, event_type="clip_rights_approved",
                    details_json=json.dumps({"actor": actor, "reviewed_identity": expected_identity}),
                    created_at=datetime.now(UTC),
                ))
            ArtifactRepository(self.sessions).save(Artifact(
                job_id, JobState.FINAL_RENDERING, "clip_disclosure_record",
                str(target), digest, {"reviewed_identity": expected_identity},
            ), transaction=session)
            ApprovalRepository(self.sessions).record(
                uuid4().hex, job_id, ApprovalGate.CLIP_REVIEW, actor=actor,
                reviewed_identity=expected_identity, audit={"record_sha256": digest},
                transaction=session,
            )
        return {"reviewed_identity": expected_identity, "approved": True}
