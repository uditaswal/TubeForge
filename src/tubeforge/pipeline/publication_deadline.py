"""Deferred submission of exact reviewed drafts through the ordinary publisher."""
import json
from datetime import UTC, datetime
from sqlalchemy import select, text
from tubeforge.db.models import PublishJobRecord, PublishingAssetRecord, DestinationDeliveryRecord


class PublicationDeadlineService:
    def __init__(self, sessions, drafts):
        self.sessions, self.drafts = sessions, drafts

    def configure(self, post_id, *, reviewed_identity, actor, execute_at, submission):
        return self.configure_many([dict(post_id=post_id, reviewed_identity=reviewed_identity,
            execute_at=execute_at, submission=submission)], actor=actor)[0]['deadline']

    def configure_many(self, entries, *, actor, profile_id=None):
        from tubeforge.core import runtime_settings
        limit = runtime_settings.shared().value('publishing.deadline_batch_limit', 30)
        if not entries or len(entries) > limit:
            raise ValueError(f'select 1–{limit} reviewed drafts')
        if len({entry['post_id'] for entry in entries}) != len(entries):
            raise ValueError('select each draft once')
        now = datetime.now(UTC)
        pending = []
        with self.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            for entry in entries:
                post = session.get(PublishJobRecord, entry['post_id'])
                if post is None:
                    raise KeyError(entry['post_id'])
                data = json.loads(post.metadata_json)
                if post.state != 'draft':
                    raise ValueError('only unsubmitted drafts can have a dispatch deadline')
                deliveries = list(session.scalars(select(DestinationDeliveryRecord).where(DestinationDeliveryRecord.publish_job_id == post.id)))
                asset = session.get(PublishingAssetRecord, post.asset_id)
                if asset is None or not deliveries or self.drafts._review_identity(asset, deliveries) != entry['reviewed_identity']:
                    raise ValueError('draft changed; review before configuring automatic dispatch')
                if profile_id is not None:
                    preferences = data.get('dispatch_preferences') or {}
                    if preferences.get('profile_id') != profile_id or preferences.get('mode') != 'deadline':
                        raise ValueError('selected draft does not use this series automatic-dispatch profile')
                    if any(row.platform != 'youtube' for row in deliveries):
                        raise ValueError('Instagram remains parked; use reviewed YouTube-only drafts')
                    execute_at = datetime.fromisoformat(preferences['execute_at'])
                    submission = dict(scheduled_for=preferences['scheduled_for'],
                        allow_future_public_youtube=bool(entry.get('allow_future_public_youtube')), confirmed_public_accounts=[])
                else:
                    execute_at, submission = entry['execute_at'], entry['submission']
                if execute_at.tzinfo is None or execute_at <= now:
                    raise ValueError('choose a future timezone-aware dispatch deadline')
                scheduled = submission.get('scheduled_for')
                if scheduled is not None:
                    slot = datetime.fromisoformat(scheduled)
                    if slot.tzinfo is None or slot <= execute_at:
                        raise ValueError('dispatch deadline must precede the scheduled publication time')
                grant = dict(state='armed', actor=actor, reviewed_identity=entry['reviewed_identity'],
                    execute_at=execute_at.astimezone(UTC).isoformat(), submission=submission, configured_at=now.isoformat())
                data['dispatch_deadline'] = grant
                pending.append((post, data, grant))
            # Validate every exact identity before writing any grant.
            for post, data, _ in pending:
                post.metadata_json = json.dumps(data, sort_keys=True)
            session.commit()
        return [dict(id=post.id, deadline=grant) for post, _, grant in pending]

    def cancel(self, post_id, *, actor):
        with self.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            post = session.get(PublishJobRecord, post_id)
            if post is None:
                raise KeyError(post_id)
            data = json.loads(post.metadata_json)
            deadline = data.get('dispatch_deadline')
            if not deadline or deadline['state'] != 'armed' or post.state != 'draft':
                raise ValueError('deadline is no longer pending; inspect delivery state')
            deadline.update(state='cancelled', cancelled_by=actor)
            post.metadata_json = json.dumps(data, sort_keys=True)
            session.commit()
            return deadline

    def tick(self, *, supported_platforms, safety_config, youtube_api_audited, now=None):
        now = now or datetime.now(UTC)
        with self.sessions() as session:
            posts = session.scalars(select(PublishJobRecord).where(PublishJobRecord.state == 'draft')).all()
            due = []
            for post in posts:
                grant = json.loads(post.metadata_json).get('dispatch_deadline')
                if grant and grant['state'] == 'armed' and datetime.fromisoformat(grant['execute_at']) <= now:
                    due.append((post.id, grant))
        results = []
        for post_id, grant in due:
            options = dict(grant['submission'])
            if options.get('scheduled_for'):
                options['scheduled_for'] = datetime.fromisoformat(options['scheduled_for'])
            try:
                self.drafts.submit(post_id, reviewed_identity=grant['reviewed_identity'], actor=grant['actor'],
                    supported_platforms=supported_platforms, safety_config=safety_config,
                    youtube_api_audited=youtube_api_audited, expected_dispatch_grant=grant, now=now, **options)
                results.append({'id': post_id, 'state': 'submitted'})
            except (ValueError, KeyError) as error:
                # No retry loop on expired times, auth, changed review or cadence decisions.
                with self.sessions() as session:
                    session.execute(text('BEGIN IMMEDIATE'))
                    post = session.get(PublishJobRecord, post_id)
                    if post and post.state == 'draft':
                        data = json.loads(post.metadata_json)
                        if data.get('dispatch_deadline') == grant:
                            data['dispatch_deadline'].update(state='needs_attention', error=str(error))
                            post.metadata_json = json.dumps(data, sort_keys=True)
                    session.commit()
                results.append({'id': post_id, 'state': 'needs_attention', 'error': str(error)})
        return results


def episode_dispatch_preferences(short):
    """Frozen episode settings prefill the existing exact-draft scheduling UI."""
    from datetime import timedelta
    stamp = short.get('publish_at')
    result = {'mode': short.get('dispatch_mode', 'manual'), 'scheduled_for': stamp,
        'profile_id': short.get('profile_id'), 'profile_revision': short.get('profile_revision')}
    if stamp and result['mode'] == 'deadline':
        slot = datetime.fromisoformat(stamp)
        if slot.tzinfo is None:
            raise ValueError('automatic dispatch requires a timezone-aware release slot')
        result['execute_at'] = (slot - timedelta(minutes=short.get('dispatch_lead_minutes', 30))).isoformat()
    return result
