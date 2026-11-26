"""Read-only outcomes bound to publication/channel and recorded clip selection identities."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from tubeforge.db.models import (
    AnalyticsSnapshotRecord, ArtifactRecord, ClipRevisionRecord, DestinationDeliveryRecord,
    PipelineJobRecord, PublicationRecord, PublishingAssetRecord, SocialAccountRecord,
)
from tubeforge.domain.states import JobState


def _artifact(db, job_id, stage, name):
    return db.scalar(select(ArtifactRecord).where(
        ArtifactRecord.job_id == job_id, ArtifactRecord.stage == stage.value, ArtifactRecord.name == name))


def _document(artifact):
    if artifact is None:
        return {}
    try:
        path = Path(artifact.path)
        if path.is_symlink() or path.stat().st_size > 2_000_000:
            return {}
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != artifact.checksum_sha256:
            return {}
        data = json.loads(content)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _origin(provenance):
    try:
        data = json.loads(provenance or '{}')
    except ValueError:
        return 'unknown'
    if not isinstance(data, dict):
        return 'unknown'
    return str(data.get('origin') or data.get('source') or data.get('provider') or 'recorded by the analytics integration')


def _metrics(db, delivery, asset, metadata):
    unavailable = {'state': 'unavailable', 'reason': 'no observation has been recorded for this publication'}
    # Existing normalized snapshots are YouTube observations. A different platform's
    # remote id, even with identical spelling, cannot identify a YouTube publication.
    if delivery.platform != 'youtube':
        return {**unavailable, 'reason': 'no matching analytics integration for this platform'}
    query = select(PublicationRecord).where(
        PublicationRecord.job_id == asset.source_job_id,
        PublicationRecord.remote_video_id == delivery.remote_id,
        PublicationRecord.channel_id == delivery.external_account_id,
    )
    if metadata.get('publication_identity'):
        query = query.where(PublicationRecord.publication_identity == metadata['publication_identity'])
    publications = list(db.scalars(query.limit(2)))
    if len(publications) != 1:
        return {**unavailable, 'reason': 'the publication/channel identity is missing or ambiguous'}
    publication = publications[0]
    row = db.scalar(select(AnalyticsSnapshotRecord).where(
        AnalyticsSnapshotRecord.publication_identity == publication.publication_identity,
        AnalyticsSnapshotRecord.remote_video_id == delivery.remote_id,
        AnalyticsSnapshotRecord.channel_id == delivery.external_account_id,
    ).order_by(AnalyticsSnapshotRecord.observed_at.desc(), AnalyticsSnapshotRecord.id.desc()))
    if row is None:
        return unavailable
    evidence = {'observed_at': row.observed_at.isoformat(), 'origin': _origin(row.provenance_json),
                'publication_identity': publication.publication_identity, 'channel_id': row.channel_id}
    if row.status not in {'ok', 'complete', 'available'}:
        return {'state': 'unavailable', 'reason': f"the last observation reported '{row.status}'", **evidence}
    try:
        details = json.loads(row.metrics_json or '{}')
    except ValueError:
        return {**unavailable, 'reason': 'the recorded metrics are invalid', **evidence}
    return {'state': 'observed', 'views': row.views, 'impressions': row.impressions, 'details': details,
            'report': [row.report_start.isoformat(), row.report_end.isoformat()], **evidence}


def _match_revision(db, owner_ids, clip_name, asset_sha, review):
    unknown = {'kind': 'unknown', 'revision_id': None, 'clip_id': None, 'clip_name': clip_name}
    candidates = []
    for revision in db.scalars(select(ClipRevisionRecord).where(ClipRevisionRecord.job_id.in_(owner_ids))):
        if clip_name and revision.clip_name != clip_name:
            continue
        media = (_artifact(db, revision.id, JobState.CLIP_RENDERING, 'clip_revision_' + revision.id)
                 or _artifact(db, revision.job_id, JobState.CLIP_RENDERING, 'clip_revision_' + revision.id))
        if media is not None and media.checksum_sha256 == asset_sha:
            candidates.append({'kind': 'revision', 'revision_id': revision.id, 'clip_id': revision.clip_id,
                               'clip_name': revision.clip_name})
    selection = review.get('selection')
    if selection is not None:
        # The publishing gate saves this from checksum-bound rights-review evidence.
        # An explicit but invalid selection cannot fall back to a convenient hash match.
        if not isinstance(selection, dict) or not selection.get('selection_id') or not review.get('reviewed_identity'):
            return unknown
        return next((c for c in candidates if c['revision_id'] == selection.get('revision_id')), unknown)
    originals = db.scalars(select(ArtifactRecord).where(
        ArtifactRecord.job_id.in_(owner_ids), ArtifactRecord.stage == JobState.CLIP_RENDERING.value,
        ArtifactRecord.checksum_sha256 == asset_sha))
    names = {item.name for item in originals if re.fullmatch(r'clip_\d+', item.name)
             and (clip_name is None or item.name == clip_name)}
    candidates.extend({'kind': 'original', 'revision_id': None, 'clip_id': None, 'clip_name': name} for name in sorted(names))
    return candidates[0] if len(candidates) == 1 else unknown


def _superseded(current, manifest, asset_sha, matched, review):
    if current is None:
        return None
    if current.checksum_sha256 != asset_sha:
        return True
    selection = review.get('selection')
    if isinstance(selection, dict) and selection.get('selection_id') and manifest.get('selection_id'):
        return selection['selection_id'] != manifest['selection_id']
    # Identical bytes do not establish that an unrecorded selection is still current.
    if matched['kind'] == 'unknown' or manifest.get('selection_id'):
        return None
    return False


def report(session_factory: sessionmaker[Session]) -> list[dict[str, Any]]:
    rows = []
    with session_factory() as db:
        deliveries = db.execute(select(DestinationDeliveryRecord, PublishingAssetRecord).join(
            PublishingAssetRecord, PublishingAssetRecord.id == DestinationDeliveryRecord.asset_id
        ).where(DestinationDeliveryRecord.remote_id.is_not(None)).order_by(DestinationDeliveryRecord.created_at)).all()
        for delivery, asset in deliveries:
            job = db.get(PipelineJobRecord, asset.source_job_id) if asset.source_job_id else None
            request = json.loads(job.request_json) if job else {}
            if request.get('production_mode') != 'source_clip':
                continue
            clip_of = (request.get('clip_of') or '').split(':')
            parent_id, clip_name = (clip_of[0], clip_of[1]) if len(clip_of) >= 2 else (job.id, None)
            metadata = json.loads(delivery.metadata_json or '{}')
            review = metadata.get('disclosure_review') or {}
            if not isinstance(review, dict):
                review = {}
            matched = _match_revision(db, {parent_id, job.id}, clip_name, asset.sha256, review)
            current = (_artifact(db, job.id, JobState.FINAL_RENDERING, 'final')
                       or _artifact(db, parent_id, JobState.FINAL_RENDERING, 'final'))
            manifest = _document(_artifact(db, current.job_id, JobState.FINAL_RENDERING, 'final_manifest')) if current else {}
            account = db.get(SocialAccountRecord, delivery.account_id)
            source = _document(_artifact(db, parent_id, JobState.SOURCE_INSPECTING, 'source_metadata'))
            rows.append({
                'delivery_id': delivery.id, 'platform': delivery.platform, 'account_id': delivery.account_id,
                'account_name': account.display_name if account is not None else None,
                'remote_id': delivery.remote_id, 'remote_url': delivery.remote_url, 'delivery_state': delivery.state,
                'published_video_sha256': asset.sha256,
                'thumbnail_sha256': metadata.get('thumbnail_sha256') or review.get('thumbnail_sha256'),
                'review_identity': review.get('reviewed_identity'),
                'selection_id': (review.get('selection') or {}).get('selection_id') if isinstance(review.get('selection'), dict) else None,
                'clip_job_id': job.id, 'source_job_id': parent_id, 'clip_name': matched['clip_name'], 'clip_id': matched['clip_id'],
                'published_render': {k: matched[k] for k in ('kind', 'revision_id')},
                'source_video': {k: source.get(k) for k in ('id', 'url', 'title')},
                'superseded': _superseded(current, manifest, asset.sha256, matched, review),
                'metrics': _metrics(db, delivery, asset, metadata),
            })
    return rows
