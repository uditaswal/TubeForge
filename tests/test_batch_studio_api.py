"""Batch studio read/schedule routes: queue overview, topic pack plan, release schedule preview and apply."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.api.batch_queue import describe_state, register_batch_queue_routes
from tubeforge.api.batch_schedule import register_batch_schedule_routes
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base, TopicRecord
from tubeforge.db.session import create_database
from tubeforge.domain.states import JobState

PLAN = ''.join(f'## S{n}\n```yaml\nid: s{n}\ntitle: Short {n}\nconcept: Explain {n}\n```\n' for n in range(1, 6))


@pytest.fixture
def client(tmp_path: Path):
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'studio.db'}"), auth=AuthConfig(enabled=True),
        pipeline={'video_generation': {'default_preset': 'shorts', 'presets': {'shorts': {'aspect_ratio': '9:16', 'duration_seconds': 60}}}})
    database = create_database(settings.database)
    Base.metadata.create_all(database.engine)
    with TestClient(create_app(settings)) as test_client:
        runtime = test_client.app.state.runtime
        register_batch_queue_routes(test_client.app, runtime)
        register_batch_schedule_routes(test_client.app, runtime)
        runtime.auth.create_admin('operator', 'correct-horse-battery-staple')
        test_client.post('/login', json={'username': 'operator', 'password': 'correct-horse-battery-staple'})
        test_client.headers['x-csrf-token'] = test_client.cookies['tubeforge_csrf']
        assert test_client.post('/api/batch-plans/import', json={'markdown': PLAN, 'commit': True, 'plan_id': 'epic'}).status_code == 200
        yield test_client
    database.dispose()


def rule(**over):
    return {'plan_id': 'epic', 'per_day': 3, 'slots': ['09:00', '13:00', '19:00'], 'start_date': '2026-12-10', 'timezone': 'Asia/Kolkata', **over}


def test_state_labels_are_plain_and_name_the_approval():
    assert describe_state('script_approval_required')['approval'] == 'Script approval in Generations'
    assert describe_state('preview_ready')['bucket'] == 'needs_you'
    assert describe_state(None)['bucket'] == 'not_started'
    assert describe_state('failed_validation', 'two-attempt limit exhausted')['label'] == 'Needs your decision'
    assert describe_state('final_ready')['bucket'] == 'finished'


def test_queue_requires_sign_in_and_reports_the_fifo_blocker(client, tmp_path):
    runtime = client.app.state.runtime
    anonymous = TestClient(client.app)
    assert anonymous.get('/api/batch-queue').status_code == 401
    empty = client.get('/api/batch-queue?plan_id=epic').json()
    assert empty['totals']['not_started'] == 5 and empty['queue']['head'] is None and empty['eta']['seconds'] is None
    client.post('/api/batch-plans/produce', json={'ids': ['s1', 's2', 's3']})
    jobs = {row['short']['id']: row['job_id'] for row in client.get('/api/batch-plans?plan_id=epic').json() if row['job_id']}
    runtime.jobs.update_state(jobs['s1'], JobState.SCRIPT_APPROVAL_REQUIRED)
    data = client.get('/api/batch-queue?plan_id=epic').json()
    assert data['totals']['needs_you'] == 1 and data['totals']['queued'] == 2 and data['totals']['not_started'] == 2
    head = data['queue']['head']
    assert head['id'] == 's1' and head['approval'] == 'Script approval in Generations'
    assert data['queue']['waiting_behind'] == 2
    assert 'strictly first in, first out' in data['queue']['message'] and 'Rejecting does not release' in data['queue']['message']
    blocked = {s['id']: s['blocked_by'] for s in data['plans'][0]['shorts']}
    assert blocked['s2'] == 's1' and blocked['s1'] is None and blocked['s5'] is None
    assert data['eta']['seconds'] is None and 'No finished video' in data['eta']['reason']
    runtime.jobs.update_state(jobs['s1'], JobState.FAILED_VALIDATION, failure_message='bad')
    runtime.jobs.update_state(jobs['s2'], JobState.CANCELLED)
    data = client.get('/api/batch-queue?plan_id=epic').json()
    assert data['queue']['head']['id'] == 's3'  # failed and cancelled jobs no longer block
    assert data['totals']['failed'] == 2


def test_schedule_preview_apply_three_a_day_is_metadata_only(client):
    assert TestClient(client.app).post('/api/batch-schedule/preview', json=rule()).status_code in {401, 403}
    preview = client.post('/api/batch-schedule/preview', json=rule())
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert [c['publish_at'] for c in data['changes']] == [
        '2026-12-10T09:00:00+05:30', '2026-12-10T13:00:00+05:30', '2026-12-10T19:00:00+05:30',
        '2026-12-11T09:00:00+05:30', '2026-12-11T13:00:00+05:30']
    assert data['cadence']['mode'] == 'warn' and 'nothing scheduled or published' in data['cadence']['meaning']
    assert all(row['short'].get('publish_at') is None for row in client.get('/api/batch-plans?plan_id=epic').json())  # preview saves nothing
    expected = {c['id']: c['current'] for c in data['changes']}
    applied = client.post('/api/batch-schedule/apply', json={**rule(), 'expected': expected})
    assert applied.status_code == 200, applied.text
    assert applied.json()['applied'] == 5
    saved = {row['short']['id']: row['short']['publish_at'] for row in client.get('/api/batch-plans?plan_id=epic').json()}
    assert saved['s4'].startswith('2026-12-11T09:00:00')
    # Changing it: 2 a day, with a stale preview refused and a fresh one accepted.
    change = rule(per_day=2, slots=['10:00', '20:00'])
    stale = client.post('/api/batch-schedule/apply', json={**change, 'expected': expected})
    assert stale.status_code == 409 and 'preview the schedule again' in stale.json()['detail'].lower()
    fresh = client.post('/api/batch-schedule/preview', json=change).json()
    again = client.post('/api/batch-schedule/apply', json={**change, 'expected': {c['id']: c['current'] for c in fresh['changes']}})
    assert again.status_code == 200
    assert client.get('/api/batch-plans?plan_id=epic').json()[2]['short']['publish_at'].startswith('2026-12-11T10:00:00')


def test_schedule_warns_on_cadence_and_skips_produced_shorts(client):
    crowded = client.post('/api/batch-schedule/preview', json=rule(per_day=4, slots=['09:00', '09:30', '10:00', '10:30'])).json()
    codes = {w['code'] for w in crowded['cadence']['warnings']}
    assert 'daily_limit' in codes and 'minimum_spacing' in codes
    past = client.post('/api/batch-schedule/preview', json=rule(start_date='2020-01-01')).json()
    assert any(w['code'] == 'slot_in_the_past' for w in past['cadence']['warnings'])
    client.post('/api/batch-plans/produce', json={'ids': ['s1']})
    preview = client.post('/api/batch-schedule/preview', json=rule()).json()
    assert [c['id'] for c in preview['changes']] == ['s2', 's3', 's4', 's5']  # produced short s1 is left alone
    assert client.post('/api/batch-schedule/preview', json=rule(short_ids=['s1'])).status_code == 422
    assert client.post('/api/batch-schedule/preview', json=rule(slots=['09:00'])).status_code == 422  # slot count must match per_day
    assert client.post('/api/batch-schedule/preview', json=rule(timezone='Mars/Base')).status_code == 422
    assert client.post('/api/batch-schedule/preview', json=rule(slots=['9am', '13:00', '19:00'])).status_code == 422
    assert client.post('/api/batch-schedule/preview', json=rule(plan_id='empty')).status_code == 422


def test_topic_pack_plan_imports_nothing_and_states_live_counts(client):
    listing = client.get('/api/batch-queue/topic-pack?plan_id=epic').json()
    assert listing['available'][0]['title'] == 'Shantanu and Ganga'
    response = client.post('/api/batch-queue/topic-pack/plan', json={'count': 3, 'plan_id': 'epic', 'style_preset': 'mahabharat-epic'})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['live_calls']['script_calls_max'] == 6 and data['live_calls']['images'] == 21 and data['live_calls']['spends_now'] is False
    assert [i['title'] for i in data['items']][0] == 'Shantanu and Ganga'
    preview = client.post('/api/batch-plans/import', json={'markdown': data['markdown'], 'plan_id': 'epic'})
    assert preview.status_code == 200, preview.text
    assert [i['action'] for i in preview.json()['items']] == ['created'] * 3
    assert all(row['plan_id'] != 'epic' or row['short']['id'].startswith('s') for row in client.get('/api/batch-plans').json())
    titled = client.post('/api/batch-queue/topic-pack/plan', json={'count': 1, 'titles': ["Bhishma's Vow"]}).json()
    assert titled['items'][0]['title'] == "Bhishma's Vow"
    assert client.post('/api/batch-queue/topic-pack/plan', json={'count': 1, 'titles': ['Not an episode']}).status_code == 422
    assert client.post('/api/batch-queue/topic-pack/plan', json={'count': 1, 'style_preset': 'nope'}).status_code == 422
    assert client.post('/api/batch-queue/topic-pack/plan', json={'count': 40}).status_code == 422  # more than the pack holds


def test_preset_availability_is_truthful(client):
    data = client.get('/api/batch-queue/presets').json()
    assert data['standard']['selectable'] is True
    assert data['mahabharat-epic']['selectable'] is True and not data['mahabharat-epic'].get('reason')


def test_unselectable_pipeline_is_reported_with_a_reason(client, monkeypatch):
    import dataclasses
    from tubeforge.pipeline import registry
    off = dataclasses.replace(registry.BY_KEY['illustrated'], selectable=False)
    monkeypatch.setitem(registry.BY_KEY, 'illustrated', off)
    data = client.get('/api/batch-queue/presets').json()
    assert data['mahabharat-epic']['selectable'] is False and 'not selectable' in data['mahabharat-epic']['reason']
    assert data['standard']['selectable'] is True


def test_queue_survives_mixed_naive_and_aware_timestamps(client):
    """Jobs can come back with naive (SQLite) and aware created_at values; ordering must not crash on the mix."""
    import dataclasses
    from datetime import UTC
    runtime = client.app.state.runtime
    client.post('/api/batch-plans/produce', json={'ids': ['s1', 's2', 's3']})
    real_get = runtime.jobs.get
    seen = []

    def mixed_get(job_id):
        job = real_get(job_id)
        base = job.created_at.replace(tzinfo=None) if job.created_at else None
        stamp = base if len(seen) % 2 == 0 else (base.replace(tzinfo=UTC) if base else None)
        seen.append(job_id)
        try:
            return job.model_copy(update={'created_at': stamp})
        except AttributeError:
            return dataclasses.replace(job, created_at=stamp)

    runtime.jobs.get = mixed_get
    try:
        response = client.get('/api/batch-queue?plan_id=epic')
    finally:
        runtime.jobs.get = real_get
    assert response.status_code == 200 and response.json()['totals']['queued'] == 3
