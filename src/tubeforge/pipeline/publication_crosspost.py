"""Prepare one reviewed Day-review final for separate destination deliveries."""
from __future__ import annotations

import json
from pathlib import Path
import re

from sqlalchemy import select

from tubeforge.db.models import ArtifactRecord, DestinationDeliveryRecord, PublishJobRecord, SocialAccountRecord, TopicRecord, VideoDestinationIntentRecord
from tubeforge.domain.contracts import ContentPackage, VideoMetadata
from tubeforge.pipeline.publication_suggest import choose_title, suggest


def reviewed_defaults(package: dict) -> dict[str, object]:
    """Read each pipeline's approved package without converting or rewriting its script."""
    from tubeforge.pipeline.registry import KAHANI_PROMPT
    if package.get('profile') != KAHANI_PROMPT:
        return suggest(ContentPackage.model_validate(package))
    from tubeforge.rendering.kahani.schema import KahaniPlan
    plan = KahaniPlan.model_validate(package.get('kahani_plan'))
    metadata = VideoMetadata.model_validate(package.get('metadata'))
    # Keep the reviewed retelling notes, disclosure and sources together. The
    # standard two-line suggestion is specific to the standard script package.
    return {'title': choose_title(list(metadata.title_options), plan.title)[:100],
            'title_options': list(metadata.title_options), 'description': metadata.description,
            'tags': list(metadata.tags)}


class DayReviewCrosspost:
    def __init__(self, sessions, reviews, assets, drafts):
        self.sessions, self.reviews, self.assets, self.drafts = sessions, reviews, assets, drafts

    def preview(self, short_id: str, reviewed_identity: str) -> dict[str, object]:
        with self.sessions() as session:
            topic = session.get(TopicRecord, 'batch-' + short_id)
            if topic is None:
                raise KeyError('short not found')
            snapshot = self.reviews._snapshot(session, topic)
            self._require_approved(snapshot, reviewed_identity)
            defaults = reviewed_defaults(snapshot['script'])
            brief = json.loads(topic.options_json).get('batch_plan', {})
            if brief.get('description'):
                defaults['description'] = brief['description']
            if brief.get('tags'):
                defaults['tags'] = brief['tags']
            caption, hashtags = instagram_caption(str(defaults['description']))
            return {'source_review_identity': reviewed_identity, 'asset_sha256': snapshot['checksum'],
                    'youtube': {'title': defaults['title'], 'caption': defaults['description'], 'tags': defaults['tags'], 'visibility': 'private'},
                    'instagram': {'caption': caption, 'hashtags': hashtags}}

    @staticmethod
    def _require_approved(snapshot, reviewed_identity):
        if (not snapshot['available'] or not snapshot['qa_ok'] or snapshot['state'] not in {'approved', 'ready'}
                or snapshot['decision'] != 'approved' or snapshot['reviewed_identity'] != reviewed_identity):
            raise ValueError('the exact Day-review approval changed or is unavailable')

    def prepare(self, short_id: str, reviewed_identity: str, account_ids: list[str], *, reuse_existing=False, expected_destination_identities=None):
        if not account_ids or len(account_ids) != len(set(account_ids)):
            raise ValueError('select distinct connected YouTube and Instagram accounts')
        with self.sessions() as session:
            topic = session.get(TopicRecord, 'batch-' + short_id)
            if topic is None:
                raise KeyError('short not found')
            snapshot = self.reviews._snapshot(session, topic)
            self._require_approved(snapshot, reviewed_identity)
            accounts = list(session.scalars(select(SocialAccountRecord).where(SocialAccountRecord.id.in_(account_ids))))
            if len(accounts) != len(account_ids) or not {a.platform for a in accounts}.issubset({'youtube', 'instagram'}):
                raise ValueError('select connected YouTube and Instagram accounts')
            if any(a.disabled or a.status != 'connected' or not a.external_account_id or not a.credential_ciphertext or not a.last_validated_at for a in accounts):
                raise ValueError('selected account needs reconnection')
            if expected_destination_identities is not None and any(expected_destination_identities.get(a.id) != a.external_account_id for a in accounts):
                raise ValueError('saved destination identity changed; review account selection again')
            defaults = reviewed_defaults(snapshot['script'])
            brief = json.loads(topic.options_json).get('batch_plan', {})
            if brief.get('description'):
                defaults['description'] = brief['description']
            if brief.get('tags'):
                defaults['tags'] = brief['tags']
            intents = {intent.account_id: intent.description for intent in session.scalars(
                select(VideoDestinationIntentRecord).where(VideoDestinationIntentRecord.job_id == snapshot['job_id']))}
            checksums = dict(snapshot['reviewed_checksums'])
            job_id = snapshot['job_id']
            thumbnail_record = session.scalar(select(ArtifactRecord).where(ArtifactRecord.job_id == job_id, ArtifactRecord.name == 'thumbnail'))
            thumbnail_path = Path(thumbnail_record.path) if thumbnail_record else None
            platforms = {a.id: a.platform for a in accounts}
        asset = self.assets.register_final(job_id)
        if asset.sha256 != checksums.get('final'):
            raise ValueError('final video changed since Day review')
        identities = {account.id: account.external_account_id for account in accounts}
        if reuse_existing:
            existing = self._existing(asset.id, reviewed_identity, identities)
            if existing is not None:
                return existing
        thumbnail_sha = checksums.get('thumbnail')
        if thumbnail_sha:
            if thumbnail_path is None:
                raise ValueError('reviewed thumbnail is unavailable')
            self._stage_thumbnail(thumbnail_path, thumbnail_sha)
        caption, hashtags = instagram_caption(str(defaults['description']))
        destination_metadata = {}
        for account_id in account_ids:
            description = intents.get(account_id) or defaults['description']
            caption, hashtags = instagram_caption(str(description))
            if platforms[account_id] == 'youtube':
                destination_metadata[account_id] = {'title': defaults['title'], 'caption': description, 'tags': defaults['tags'], 'visibility': 'private'}
                if thumbnail_sha:
                    destination_metadata[account_id]['thumbnail_sha256'] = thumbnail_sha
            else:
                destination_metadata[account_id] = {'caption': caption, 'hashtags': hashtags}
        from tubeforge.pipeline.publication_deadline import episode_dispatch_preferences
        identity_guard = ({'expected_destination_identities': expected_destination_identities}
                          if expected_destination_identities is not None else {})
        try:
            post = self.drafts.create_draft(asset.id, destination_metadata, source_review_identity=reviewed_identity,
                dispatch_preferences=episode_dispatch_preferences(brief), **identity_guard)
        except ValueError:
            # Another publisher may have prepared this intent concurrently. The
            # existing unique destination identity fences creation; keep edits.
            existing = self._existing(asset.id, reviewed_identity, identities) if reuse_existing else None
            if existing is None:
                raise
            return existing
        return post

    def _existing(self, asset_id, reviewed_identity, identities):
        with self.sessions() as session:
            for post in session.scalars(select(PublishJobRecord).where(PublishJobRecord.asset_id == asset_id)):
                if post.state == 'cancelled' or json.loads(post.metadata_json).get('source_review_identity') != reviewed_identity:
                    continue
                deliveries = session.scalars(select(DestinationDeliveryRecord).where(DestinationDeliveryRecord.publish_job_id == post.id)).all()
                if {item.account_id: item.external_account_id for item in deliveries} == identities:
                    return post
        return None

    def _stage_thumbnail(self, source: Path, digest: str) -> None:
        self.assets.stage_thumbnail(source, digest)


def instagram_caption(description: str) -> tuple[str, list[str]]:
    """Keep the suggested caption within Instagram's text and hashtag limits."""
    text = description[:2200].strip()
    used = []
    def keep(match):
        tag = match.group(0)
        used.append(tag)
        return tag if len(used) <= 30 else ''
    text = re.sub(r'(?<!\w)#[\w]+', keep, text).strip()
    return text, list(dict.fromkeys(used[:30]))
