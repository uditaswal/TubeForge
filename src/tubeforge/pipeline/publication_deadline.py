"""Deferred submission of exact reviewed drafts through the ordinary publisher."""
import json
from datetime import UTC, datetime
from sqlalchemy import select, text
from tubeforge.db.models import PublishJobRecord


class PublicationDeadlineService:
    def __init__(self, sessions, drafts):
        self.sessions, self.drafts = sessions, drafts

    def configure(self, post_id, *, reviewed_identity, actor, execute_at, submission):
        if execute_at.tzinfo is None or execute_at <= datetime.now(UTC):
            raise ValueError('choose a future timezone-aware dispatch deadline')
        scheduled = submission.get('scheduled_for')
        if scheduled is not None:
            slot = datetime.fromisoformat(scheduled)
            if slot.tzinfo is None or slot <= execute_at:
                raise ValueError('dispatch deadline must precede the scheduled publication time')
        # This is an exact-post grant; profile defaults cannot authorize unseen posts.
        if self.drafts.review_identity(post_id) != reviewed_identity:
            raise ValueError('draft changed; review before configuring automatic dispatch')
        with self.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            post = session.get(PublishJobRecord, post_id)
            if post is None:
                raise KeyError(post_id)
            if post.state != 'draft':
                raise ValueError('only an unsubmitted draft can have a dispatch deadline')
            data = json.loads(post.metadata_json)
            data['dispatch_deadline'] = dict(state='armed', actor=actor, reviewed_identity=reviewed_identity,
                execute_at=execute_at.astimezone(UTC).isoformat(), submission=submission, configured_at=datetime.now(UTC).isoformat())
            post.metadata_json = json.dumps(data, sort_keys=True)
            session.commit()
            return data['dispatch_deadline']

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
