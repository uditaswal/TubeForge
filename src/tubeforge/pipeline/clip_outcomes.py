"""Read-only report joining a published clip to the exact revision it came from and to observed metrics.

For every delivery that has a remote id and whose asset belongs to a clip job, one row says: which source video and moment
(the stable clip identity), which revision or original render has exactly the published bytes (matched by the SHA-256 of the
published asset), the thumbnail and review identity recorded in the delivery's metadata, the platform account and the
remote id, whether the creator has since selected a different final, and the latest observed metrics.

Nothing here writes, calls a platform or invents a number: a missing observation is ``unavailable``, an unmatched file is
``unknown``, and every metric carries the origin that its snapshot recorded.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from tubeforge.db.models import (AnalyticsSnapshotRecord, ArtifactRecord, ClipRevisionRecord, DestinationDeliveryRecord, PipelineJobRecord,
                                 PublishingAssetRecord, SocialAccountRecord)
from tubeforge.domain.states import JobState


def _artifact(db: Session, job_id: str, stage: JobState, name: str) -> ArtifactRecord | None:
    return db.scalar(select(ArtifactRecord).where(ArtifactRecord.job_id == job_id, ArtifactRecord.stage == stage.value, ArtifactRecord.name == name))


def _origin(provenance: str) -> str:
    try:
        data = json.loads(provenance or "{}")
    except ValueError:
        return "unknown"
    return str(data.get("origin") or data.get("source") or data.get("provider") or "recorded by the analytics integration")


def _metrics(db: Session, remote_id: str | None) -> dict[str, Any]:
    if not remote_id:
        return {"state": "unavailable", "reason": "the delivery has no remote id yet"}
    row = db.scalar(select(AnalyticsSnapshotRecord).where(AnalyticsSnapshotRecord.remote_video_id == remote_id).order_by(AnalyticsSnapshotRecord.observed_at.desc(), AnalyticsSnapshotRecord.id.desc()))
    if row is None:
        return {"state": "unavailable", "reason": "no observation has been recorded for this publication"}
    if row.status not in {"ok", "complete", "available"}:
        return {"state": "unavailable", "reason": f"the last observation reported '{row.status}'", "observed_at": row.observed_at.isoformat(), "origin": _origin(row.provenance_json)}
    return {"state": "observed", "views": row.views, "impressions": row.impressions, "details": json.loads(row.metrics_json or "{}"), "observed_at": row.observed_at.isoformat(),
            "report": [row.report_start.isoformat(), row.report_end.isoformat()], "origin": _origin(row.provenance_json)}


def _match_revision(db: Session, parent_job_id: str, clip_name: str | None, asset_sha: str) -> dict[str, Any]:
    """Which render of this clip has exactly the published bytes."""
    for revision in db.scalars(select(ClipRevisionRecord).where(ClipRevisionRecord.job_id == parent_job_id).order_by(ClipRevisionRecord.created_at)):
        if clip_name and revision.clip_name != clip_name:
            continue
        media = _artifact(db, revision.id, JobState.CLIP_RENDERING, "clip_revision_" + revision.id) or _artifact(db, parent_job_id, JobState.CLIP_RENDERING, "clip_revision_" + revision.id)
        if media is not None and media.checksum_sha256 == asset_sha:
            return {"kind": "revision", "revision_id": revision.id, "clip_id": revision.clip_id, "clip_name": revision.clip_name}
    for name in ([clip_name] if clip_name else []):
        media = _artifact(db, parent_job_id, JobState.CLIP_RENDERING, name)
        if media is not None and media.checksum_sha256 == asset_sha:
            return {"kind": "original", "revision_id": None, "clip_id": None, "clip_name": name}
    return {"kind": "unknown", "revision_id": None, "clip_id": None, "clip_name": clip_name}


def report(session_factory: sessionmaker[Session]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with session_factory() as db:
        for delivery, asset in db.execute(select(DestinationDeliveryRecord, PublishingAssetRecord).join(PublishingAssetRecord, PublishingAssetRecord.id == DestinationDeliveryRecord.asset_id)
                                          .where(DestinationDeliveryRecord.remote_id.is_not(None)).order_by(DestinationDeliveryRecord.created_at)).all():
            job = db.get(PipelineJobRecord, asset.source_job_id) if asset.source_job_id else None
            request = json.loads(job.request_json) if job else {}
            if request.get("production_mode") != "source_clip":
                continue
            clip_of = request.get("clip_of")
            parent_id, clip_name = (clip_of.split(":")[0], clip_of.split(":")[1]) if clip_of else (job.id, None)
            if clip_name is None:  # a clip job published directly: its primary clip is named in its final manifest
                manifest = _artifact(db, job.id, JobState.FINAL_RENDERING, "final_manifest")
                try:
                    clip_name = json.loads(open(manifest.path, encoding="utf-8").read()).get("primary_clip") if manifest else None
                except (OSError, ValueError):
                    clip_name = None
            metadata = json.loads(delivery.metadata_json or "{}")
            review = metadata.get("disclosure_review") or {}
            matched = _match_revision(db, parent_id, clip_name, asset.sha256)
            current = _artifact(db, parent_id, JobState.FINAL_RENDERING, "final")
            account = db.get(SocialAccountRecord, delivery.account_id)
            source = _artifact(db, parent_id, JobState.SOURCE_INSPECTING, "source_metadata")
            try:
                source_info = json.loads(open(source.path, encoding="utf-8").read()) if source else {}
            except (OSError, ValueError):
                source_info = {}
            rows.append({
                "delivery_id": delivery.id, "platform": delivery.platform, "account_id": delivery.account_id,
                "account_name": account.display_name if account is not None else None,
                "remote_id": delivery.remote_id, "remote_url": delivery.remote_url, "delivery_state": delivery.state,
                "published_video_sha256": asset.sha256, "thumbnail_sha256": metadata.get("thumbnail_sha256") or review.get("thumbnail_sha256"),
                "review_identity": review.get("reviewed_identity"),
                "clip_job_id": job.id, "source_job_id": parent_id, "clip_name": matched["clip_name"], "clip_id": matched["clip_id"],
                "published_render": {k: matched[k] for k in ("kind", "revision_id")},
                "source_video": {"id": source_info.get("id"), "url": source_info.get("url"), "title": source_info.get("title")},
                "superseded": bool(current is not None and current.checksum_sha256 != asset.sha256),   # the creator later selected a different final
                "metrics": _metrics(db, delivery.remote_id),
            })
    return rows
