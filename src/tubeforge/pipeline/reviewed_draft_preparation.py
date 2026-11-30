"""Durable local draft handoff, consumed by the existing publisher worker.

An exact video approval queues an intent. It never grants post submission or
arming permission. Existing draft uniqueness makes restart/concurrent work safe.
"""
from datetime import UTC, datetime
import json

from sqlalchemy import JSON, select, text, type_coerce

from tubeforge.db.models import JobEventRecord, SocialAccountRecord, TopicRecord


class ReviewedDraftPreparation:
    def __init__(self, sessions, crosspost):
        self.sessions, self.crosspost = sessions, crosspost

    def tick(self):
        from tubeforge.core import runtime_settings
        limit = int(runtime_settings.shared().value('publishing.draft_prepare_limit', 1))
        pending = []
        with self.sessions() as session:
            # Select only topics carrying a durable intent. No artifact/media
            # reads happen while looking for pending work.
            options_column = type_coerce(TopicRecord.options_json, JSON)
            rows = session.execute(select(TopicRecord.id, TopicRecord.options_json).where(
                TopicRecord.id.like('batch-%'),
                options_column['draft_preparation']['state'].as_string() == 'pending',
                options_column['batch_history'].as_boolean().is_not(True),
            ).order_by(TopicRecord.created_at, TopicRecord.id).limit(limit))
            for topic_id, serialized in rows:
                options = json.loads(serialized)
                intent = options.get('draft_preparation', {})
                if not options.get('batch_history') and intent.get('state') == 'pending':
                    pending.append((topic_id, intent))
                    if len(pending) >= limit:
                        break
        results = []
        for topic_id, intent in pending:
            try:
                ids, identities = intent.get('account_ids', []), intent.get('destination_identities', {})
                if not ids or any(not identities.get(account_id) for account_id in ids):
                    raise ValueError('saved destination identities are missing; prepare the draft manually')
                with self.sessions() as session:
                    accounts = session.scalars(select(SocialAccountRecord).where(SocialAccountRecord.id.in_(ids))).all()
                    if len(accounts) != len(ids) or any(account.platform != 'youtube' for account in accounts):
                        raise ValueError('automatic draft preparation supports YouTube only while Instagram is parked')
                post = self.crosspost.prepare(topic_id.removeprefix('batch-'), intent['reviewed_identity'], ids,
                    reuse_existing=True, expected_destination_identities=identities)
                result = {'state': 'prepared', 'post_id': post.id}
            except (ValueError, KeyError, OSError) as error:
                # No invisible retry loop: re-approval or manual preparation is
                # an explicit operator action after fixing the stated problem.
                result = {'state': 'attention', 'error': str(error)}
            self._finish(topic_id, intent, result)
            results.append({'id': topic_id.removeprefix('batch-'), **result})
        return results

    def _finish(self, topic_id, intent, result):
        with self.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            topic = session.get(TopicRecord, topic_id)
            if topic is None:
                return
            options = json.loads(topic.options_json)
            current = options.get('draft_preparation', {})
            if current.get('token') != intent.get('token') or current.get('state') != 'pending':
                return  # Rejection/regeneration/new approval superseded this work.
            options['draft_preparation'] = {**current, **result, 'finished_at': datetime.now(UTC).isoformat()}
            topic.options_json = json.dumps(options, sort_keys=True)
            session.add(JobEventRecord(job_id=topic.generation_job_id, event_type='reviewed_draft_preparation',
                details_json=json.dumps({'reviewed_identity': intent['reviewed_identity'], **result}), created_at=datetime.now(UTC)))
            session.commit()
