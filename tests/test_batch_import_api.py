from pathlib import Path
from fastapi.testclient import TestClient
from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base, TopicRecord
from tubeforge.db.session import create_database

PLAN = '## One\n```yaml\nid: one\ntitle: One\nconcept: Explain one\nbeats: [{t: 0, point: Hook}]\n```\n'


def test_signed_in_import_preview_commit_idempotency_and_conflict(tmp_path: Path):
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'batch.db'}"), auth=AuthConfig(enabled=True))
    database = create_database(settings.database)
    Base.metadata.create_all(database.engine)
    with TestClient(create_app(settings)) as client:
        runtime = client.app.state.runtime
        runtime.auth.create_admin('operator', 'correct-horse-battery-staple')
        assert client.get('/api/batch-plans').status_code == 401
        assert client.post('/api/batch-plans/import', json={'markdown': PLAN}).status_code == 401
        assert client.post('/login', json={'username': 'operator', 'password': 'correct-horse-battery-staple'}).status_code == 200
        assert client.post('/api/batch-plans/import', json={'markdown': PLAN}).status_code == 403
        client.headers['x-csrf-token'] = client.cookies['tubeforge_csrf']
        page = client.get('/batch')
        assert page.status_code == 200
        for value in ['batchFile', 'Validate and preview', 'Commit import', 'aria-live', 'disabled', 'x-csrf-token']:
            assert value in page.text
        preview = client.post('/api/batch-plans/import', json={'markdown': PLAN}).json()
        assert preview['items'][0]['action'] == 'created'
        assert client.get('/api/batch-plans').json() == []
        def commit(plan):
            response = client.post('/api/batch-plans/import', json={'markdown': plan, 'commit': True})
            assert response.status_code == 200, response.text
            return response.json()['items'][0]['action']
        assert commit(PLAN) == 'created'
        assert commit(PLAN) == 'skipped'
        changed = PLAN.replace('title: One', 'title: Changed')
        assert commit(changed) == 'updated'
        with runtime.database.session_factory.begin() as session:
            row = session.get(TopicRecord, 'batch-one')
            row.status = 'generating'
        assert commit(PLAN) == 'conflict'
        assert client.get('/api/batch-plans').json()[0]['short']['title'] == 'Changed'
        missing_id = client.post('/api/batch-plans/import', json={'markdown': PLAN.replace('id: one\n', ''), 'commit': True})
        assert missing_id.status_code == 200 and any('id set to' in note['message'] for note in missing_id.json()['parse_notes'])  # repaired, not refused
    database.dispose()


def test_produce_endpoint_preserves_brief_and_reports_exhaustion(tmp_path: Path):
    from tubeforge.domain.states import JobState
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'produce.db'}"), auth=AuthConfig(enabled=True), pipeline={'video_generation': {'default_preset': 'shorts', 'presets': {'shorts': {'aspect_ratio': '9:16', 'duration_seconds': 60}}}})
    database = create_database(settings.database)
    Base.metadata.create_all(database.engine)
    with TestClient(create_app(settings)) as client:
        runtime = client.app.state.runtime
        runtime.auth.create_admin('operator', 'correct-horse-battery-staple')
        client.post('/login', json={'username': 'operator', 'password': 'correct-horse-battery-staple'})
        assert client.post('/api/batch-plans/produce', json={'ids': ['one']}).status_code == 403
        client.headers['x-csrf-token'] = client.cookies['tubeforge_csrf']
        plan = PLAN.replace('concept: Explain one', 'concept: Explain one\nhook: Hook text\ncta: Question\nnarration: Exact supplied script.')
        client.post('/api/batch-plans/import', json={'markdown': plan, 'commit': True})
        response = client.post('/api/batch-plans/produce', json={'ids': ['one']})
        assert response.status_code == 200, response.text
        job_id = response.json()['items'][0]['job_id']
        request = runtime.jobs.get(job_id).request
        assert request.review_mode == 'manual'
        assert request.operator_script == 'Exact supplied script.'   # the script travels as the operator script, no longer inside the brief note
        assert '"profile": null' not in request.notes[0]
        assert 'Hook text' in request.notes[0] and 'Question' in request.notes[0]
        assert client.post('/api/batch-plans/produce', json={'ids': ['one']}).json()['items'][0]['action'] == 'skipped'
        runtime.jobs.update_state(job_id, JobState.FAILED_VALIDATION, failure_message='two-attempt limit exhausted; operator review required')
        assert client.get('/api/batch-plans').json()[0]['status'] == 'needs operator decision'
        assert client.post('/api/batch-plans/produce', json={'ids': ['missing']}).status_code == 422
        assert client.post('/api/batch-plans/produce', json={'ids': ['one', 'one']}).status_code == 422
    database.dispose()


def test_imported_but_unqueued_shorts_do_not_inflate_progress(tmp_path):
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'progress.db'}"))
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    with TestClient(create_app(settings)) as client:
        plan = PLAN.replace('concept: Explain one', 'concept: Explain one\npublish_at: 2026-11-01T10:00:00+05:30')
        client.post('/api/batch-plans/import', json={'markdown': plan, 'commit': True})
        assert client.get('/api/batch-plans?day=2026-11-01').json()[0]['progress']['total'] == 0
        assert client.get('/api/batch-plans?day=2026-11-02').json() == []
    db.dispose()


def test_series_profile_import_and_pending_edit_are_authenticated_and_revision_bound(tmp_path):
    settings = Settings(app=AppConfig(name='test', environment='test'),
        database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'series.db'}"), auth=AuthConfig(enabled=True))
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    with TestClient(create_app(settings)) as client:
        runtime = client.app.state.runtime
        runtime.auth.create_admin('operator', 'correct-horse-battery-staple')
        assert client.get('/api/story-profiles').status_code == 401
        client.post('/login', json={'username':'operator', 'password':'correct-horse-battery-staple'})
        body = {'expected_revision':0, 'settings':{'name':'Mahabharat', 'language':'hi',
            'description':'Series description', 'dispatch_mode':'deadline', 'dispatch_lead_minutes':45}}
        assert client.put('/api/story-profiles/mahabharat', json=body).status_code == 403
        client.headers['x-csrf-token'] = client.cookies['tubeforge_csrf']
        saved = client.put('/api/story-profiles/mahabharat', json=body)
        assert saved.status_code == 200, saved.text
        assert client.put('/api/story-profiles/mahabharat', json=body).status_code == 409
        imported = client.post('/api/batch-plans/import', json={'markdown':PLAN, 'commit':True,
            'plan_id':'season-one', 'profile_id':'mahabharat', 'start_date':'2026-12-01'})
        assert imported.status_code == 200, imported.text
        short = imported.json()['items'][0]['short']
        assert short['language'] == 'hi' and short['description'] == 'Series description'
        assert short['episode_number'] == 1 and short['publish_at'] == '2026-12-01T09:00:00+05:30'
        assert short['dispatch_mode'] == 'deadline' and short['profile_revision'] == 1
        edit = {'expected':short, 'replacement':{**short, 'ai_guidance':'Explain the family relationships clearly'}}
        assert client.put('/api/batch-plans/episodes/one', json=edit).status_code == 200
        assert client.put('/api/batch-plans/episodes/one', json=edit).status_code == 409
        from datetime import UTC, datetime
        import json
        from tubeforge.db.models import PublishJobRecord
        now=datetime.now(UTC)
        with runtime.database.session_factory.begin() as session:
            session.add(PublishJobRecord(id='calendar',asset_id='unused',source='test',edition=0,state='draft',
                metadata_json=json.dumps({'dispatch_preferences':{'profile_id':'mahabharat','profile_revision':1}}),
                created_at=now,updated_at=now))
        updated = {**body,'expected_revision':1,'settings':{**body['settings'],'slots':['08:00']}}
        assert client.put('/api/story-profiles/mahabharat',json=updated).status_code==200
        slots=client.get('/api/publishing/slots',params={'day':'2026-12-01','post_id':'calendar'})
        assert slots.status_code==200, slots.text
        assert slots.json()['slots']==['2026-12-01T09:00:00+05:30','2026-12-01T13:00:00+05:30','2026-12-01T19:00:00+05:30']
    db.dispose()

def test_kahani_profile_is_preserved_and_produced(tmp_path):
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'profile.db'}"), auth=AuthConfig(enabled=True), pipeline={'video_generation': {'default_preset': 'shorts', 'presets': {'shorts': {'aspect_ratio': '9:16', 'duration_seconds': 60}}}})
    database = create_database(settings.database)
    Base.metadata.create_all(database.engine)
    with TestClient(create_app(settings)) as client:
        runtime = client.app.state.runtime
        runtime.auth.create_admin('operator', 'correct-horse-battery-staple')
        assert client.post('/login', json={'username': 'operator', 'password': 'correct-horse-battery-staple'}).status_code == 200
        client.headers['x-csrf-token'] = client.cookies['tubeforge_csrf']
        preview = client.post('/api/batch-plans/import', json={'markdown': PLAN, 'profile': 'kahani', 'kahani_voice': 'hf_alpha'})
        assert preview.status_code == 200
        assert preview.json()['items'][0]['short']['profile'] == 'kahani'
        assert preview.json()['items'][0]['short']['voice_id'] == 'hf_alpha'
        saved = client.post('/api/batch-plans/import', json={'markdown': PLAN, 'profile': 'kahani', 'commit': True})
        assert saved.status_code == 200
        assert client.get('/api/batch-plans').json()[0]['short']['profile'] == 'kahani'
        assert client.post('/api/batch-plans/import', json={'markdown': PLAN, 'profile': 'kahani', 'commit': True}).json()['items'][0]['action'] == 'skipped'
        created = client.post('/api/batch-plans/produce', json={'ids': ['one']})
        assert created.status_code == 200
        job = runtime.jobs.get(created.json()['items'][0]['job_id'])
        assert job.request.prompt_version == 'm6-content-kahani-v1' and job.request.voice_id == 'hf_beta'
        second = PLAN.replace('id: one', 'id: two').replace('title: One', 'title: Two')
        assert client.post('/api/batch-plans/import', json={'markdown': second, 'commit': True}).status_code == 200
        mixed = client.post('/api/batch-plans/produce', json={'ids': ['two', 'one']})
        assert mixed.status_code == 200
        assert {item['action'] for item in mixed.json()['items']} == {'created', 'skipped'}
        page = client.get('/batch').text
        assert '<option value="kahani">Kahani</option>' in page
        assert 'id="kahaniVoice"' in page and 'hf_alpha' in page and 'hf_beta' in page
        assert "s.profile==='kahani'?' disabled'" not in page
        assert 'validated=fingerprint()===submitted?submitted:null' in page
        explicit = PLAN.replace('concept: Explain one', 'concept: Explain one\nprofile: standard')
        result = client.post('/api/batch-plans/import', json={'markdown': explicit, 'profile': 'kahani'})
        assert result.json()['items'][0]['short']['profile'] == 'standard'
        voiced = PLAN.replace('concept: Explain one', 'concept: Explain one\nprofile: kahani\nvoice_id: hf_beta')
        assert client.post('/api/batch-plans/import', json={'markdown': voiced, 'kahani_voice': 'hf_alpha'}).json()['items'][0]['short']['voice_id'] == 'hf_beta'
        assert client.post('/api/batch-plans/import', json={'markdown': PLAN, 'profile': 'kahani', 'kahani_voice': 'bad'}).status_code == 422
        invalid = PLAN.replace('concept: Explain one', 'concept: Explain one\nprofile: typo')
        assert client.post('/api/batch-plans/import', json={'markdown': invalid}).status_code == 422
    database.dispose()
