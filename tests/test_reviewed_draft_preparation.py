"""Opt-in exact approvals prepare local drafts, never upload or arm them."""
from datetime import UTC, datetime
import json
from types import SimpleNamespace

import pytest

from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.core import runtime_settings
from tubeforge.db.models import Base, SocialAccountRecord, TopicRecord
from tubeforge.db.session import create_database
from tubeforge.pipeline.reviewed_draft_preparation import ReviewedDraftPreparation


@pytest.fixture
def preparation(tmp_path, monkeypatch):
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'prepare.db'}"))
    Base.metadata.create_all(db.engine)
    store = runtime_settings.RuntimeSettings(tmp_path / 'settings.json')
    monkeypatch.setattr(runtime_settings, 'shared', lambda: store)
    now = datetime.now(UTC)
    with db.session_factory.begin() as session:
        session.add(SocialAccountRecord(id='yt', platform='youtube', display_name='Channel', external_account_id='UC-one',
            auth_type='oauth', status='connected', credential_ciphertext='fixture', last_validated_at=now, created_at=now, updated_at=now))
        for number in range(3):
            session.add(TopicRecord(id=f'batch-{number}', title='Episode', generation_job_id=f'job-{number}', options_json=json.dumps({
                'batch_plan': {'id': str(number)}, 'draft_preparation': {'state':'pending', 'token':str(number),
                'reviewed_identity':'exact-review', 'account_ids':['yt'], 'destination_identities':{'yt':'UC-one'}}}), created_at=now, updated_at=now))
    calls = []
    def prepare(short_id, identity, ids, **kwargs):
        calls.append((short_id, identity, ids, kwargs))
        return SimpleNamespace(id='post-' + short_id)
    service = ReviewedDraftPreparation(db.session_factory, SimpleNamespace(prepare=prepare))
    yield db, store, service, calls
    db.dispose()


def test_preparation_is_bounded_and_runtime_override_reaches_next_cycle(preparation):
    db, store, service, calls = preparation
    assert len(service.tick()) == 1
    assert calls[0][3] == {'reuse_existing':True, 'expected_destination_identities':{'yt':'UC-one'}}
    store.update('publishing.draft_prepare_limit', 2, 'operator', Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url='sqlite:///:memory:')))
    assert len(service.tick()) == 2
    assert service.tick() == []
    with db.session_factory() as session:
        for row in session.query(TopicRecord).all():
            saved = json.loads(row.options_json)['draft_preparation']
            assert saved['state'] == 'prepared' and saved['post_id'].startswith('post-')
    assert len(calls) == 3


def test_failure_stops_until_operator_action_and_superseded_intent_is_not_acknowledged(preparation):
    db, _, service, calls = preparation
    def stale(*args, **kwargs):
        raise ValueError('exact approval changed')
    service.crosspost.prepare = stale
    assert service.tick()[0]['state'] == 'attention'
    # The next cycle handles the other episode, never retries the failed one.
    assert service.tick()[0]['id'] == '1'
    assert service.tick()[0]['id'] == '2'
    assert service.tick() == []
    with db.session_factory.begin() as session:
        row = session.get(TopicRecord, 'batch-0')
        options = json.loads(row.options_json)
        old = options['draft_preparation']
        options['draft_preparation'] = {**old, 'state':'pending', 'token':'new-approval'}
        row.options_json = json.dumps(options)
    service._finish('batch-0', old, {'state':'prepared', 'post_id':'old-post'})
    with db.session_factory() as session:
        assert json.loads(session.get(TopicRecord, 'batch-0').options_json)['draft_preparation']['state'] == 'pending'


def test_parked_or_missing_saved_destination_is_attention_without_preparation(preparation):
    db, _, service, calls = preparation
    with db.session_factory.begin() as session:
        session.get(SocialAccountRecord, 'yt').platform = 'instagram'
    assert service.tick()[0]['state'] == 'attention'
    assert not calls
