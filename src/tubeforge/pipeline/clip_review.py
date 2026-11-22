"""Validate a checksum-bound clip rights decision for account-backed delivery."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select

from tubeforge.db.models import ApprovalRecord, ArtifactRecord, PipelineJobRecord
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


def reviewed_clip_disclosure(session, asset, root):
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
    record_artifact = artifact(JobState.FINAL_RENDERING, "clip_disclosure_record")
    record = _document(record_artifact, root)
    rights = ClipRights.model_validate(record["rights"])
    if not rights.evidence.strip():
        raise ValueError("clip rights evidence is required")
    thumbnail = Path(final.path).parent / "publishing" / "thumbnail.json"
    if thumbnail.stat().st_size > 2_000_000:
        raise ValueError("clip thumbnail reference is invalid")
    # The JPEG displayed by Publishing is the exact image reviewed.
    _hash_file(thumbnail, root)
    sidecar = json.loads(thumbnail.read_text())
    thumbnail_hash = _hash_file(thumbnail.parent / sidecar["file"], root)
    if sidecar.get("sha256") != thumbnail_hash:
        raise ValueError("clip thumbnail changed")
    evidence = {
        "version": "clip-review-v1", "job_id": job.id,
        "final_checksum": asset.sha256, "thumbnail_checksum": thumbnail_hash,
        "quality_checksum": qa_artifact.checksum_sha256,
        "rights": rights.model_dump(),
    }
    identity = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    if record.get("reviewed_identity") != identity or record.get("evidence") != evidence:
        raise ValueError("clip review does not match current video, thumbnail and evidence")
    approval = session.scalar(select(ApprovalRecord).where(
        ApprovalRecord.job_id == job.id,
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
        "thumbnail_sha256": thumbnail_hash,
    }
