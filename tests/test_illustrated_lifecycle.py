"""Fake-provider lifecycle of an Illustrated Cuts Batch short: script approval, staged render, QA, Day review. No model, FFmpeg or network."""
import hashlib
import json
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.batch_plans import BatchShort
from tubeforge.core import runtime_settings
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.core.errors import ProviderValidationError
from tubeforge.db.batch_plans import BatchPlanRepository
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.domain.states import ApprovalGate, ApprovalStatus, JobState
from tubeforge.pipeline.illustrated_short import build_content_package
from tubeforge.rendering.illustrated.schema import IllustratedPlan
from tubeforge.workers.service import WorkerService

EXAMPLE = Path(__file__).with_name('fixtures') / 'illustrated_example.json'


class FakeChecker:
    returncode = 0
    def __init__(self, command, **kwargs): pass
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def communicate(self, timeout=None): return ('fake QA passed', '')


@pytest.fixture
def stack(tmp_path, monkeypatch):
    settings = Settings(app=AppConfig(name='test', environment='test'),
                        database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'review.db'}"),
                        auth=AuthConfig(enabled=True), pipeline={'voice': {'artifact_root': tmp_path / 'artifacts'},
                            'video_generation': {'default_preset': 'shorts', 'presets': {'shorts': {'aspect_ratio': '9:16', 'duration_seconds': 60}}}})
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    store = runtime_settings.RuntimeSettings(tmp_path / 'settings.json')
    monkeypatch.setattr(runtime_settings, 'shared', lambda: store)
    store.update('script.require_verified_sources', False, 'test', settings)
    with TestClient(create_app(settings)) as client:
        runtime = client.app.state.runtime
        runtime.auth.create_admin('operator', 'correct-horse-battery-staple')
        assert client.post('/login', json={'username': 'operator', 'password': 'correct-horse-battery-staple'}).status_code == 200
        client.headers['x-csrf-token'] = client.cookies['tubeforge_csrf']
        yield client, runtime
    db.dispose()


def _plan():
    value = json.loads(EXAMPLE.read_text(encoding='utf-8'))
    value['sources'] = []
    for scene in value['scenes']:
        scene['source_ids'] = []
    return IllustratedPlan.model_validate(value)


def _produce(client, runtime, **fields):
    repo = BatchPlanRepository(runtime.database.session_factory)
    repo.import_shorts([BatchShort(id='obs-1', title='Shantanu and Ganga', concept='Why the king stayed silent', length_s=60, **fields)], commit=True)
    created = client.post('/api/batch-plans/produce', json={'ids': ['obs-1']})
    assert created.status_code == 200, created.text
    return repo, created.json()['items'][0]['job_id']


def test_illustrated_short_runs_the_normal_lifecycle_to_day_review(stack, monkeypatch):
    client, runtime = stack
    repo, job_id = _produce(client, runtime, style_preset='mahabharat-epic')
    request = runtime.jobs.get(job_id).request
    assert request.prompt_version == 'm6-content-illustrated-v1' and request.audio_preset == 'mahabharat-epic' and request.visual_style == 'illustrated-cuts'
    plan, calls, produced = _plan(), [], {}
    monkeypatch.setattr(runtime.orchestrator.content, 'generate_illustrated',
                        lambda req, **kw: calls.append(('writer', kw)) or plan, raising=False)
    monkeypatch.setattr(runtime.orchestrator.content, 'generate_kahani',
                        lambda *a, **k: pytest.fail('the Kahani writer must not be called'), raising=False)
    class Producer:
        preflighted = []
        def preflight(self, audio_preset=None): self.preflighted.append(audio_preset)
        def __call__(self, saved_plan, sources, folder, cancelled, *, music_selection=None, job_id=None, audio_preset=None):
            calls.append('render'); produced.update(job_id=job_id, audio_preset=audio_preset, sources=sources)
            (folder / 'reference/mix').mkdir(parents=True)
            for name in ('final.mp4', 'thumbnail.jpg', 'timeline.json', 'quality_report.json'):
                (folder / name).write_text('fake media')
            (folder / 'content_package.json').write_text(json.dumps(build_content_package(saved_plan, sources, audio_preset or 'standard'), ensure_ascii=False, indent=2))
            (folder / 'reference/mix/audio-provenance.json').write_text(json.dumps({'audio_licenses': [{'asset': 'voice'}, {'asset': 'music', 'mode': 'synthesized'}]}))
    runtime.orchestrator.illustrated_producer = Producer()
    runtime.orchestrator.kahani_producer = lambda *a, **k: pytest.fail('the Kahani producer must not be called')
    worker = WorkerService('illustrated-test-worker', runtime.jobs, runtime.orchestrator)
    assert worker.run_once().state is JobState.SCRIPT_APPROVAL_REQUIRED
    assert Producer.preflighted == ['mahabharat-epic'] and [c[0] for c in calls] == ['writer']
    package = runtime.artifacts.get(job_id, JobState.CONTENT_GENERATING, 'content_package')
    saved = json.loads(Path(package.path).read_text(encoding='utf-8'))
    assert saved['profile'] == 'm6-content-illustrated-v1' and saved['audio_preset'] == 'mahabharat-epic' and len(saved['script_sections']) == 8
    # not approved yet: the job waits, it does not render
    assert worker.run_once() is None or runtime.jobs.get(job_id).state is JobState.SCRIPT_APPROVAL_REQUIRED
    runtime.approvals.record(uuid4().hex, job_id, ApprovalGate.SCRIPT, ApprovalStatus.APPROVED, actor='operator', reviewed_identity=package.checksum_sha256)
    monkeypatch.setattr(subprocess, 'Popen', FakeChecker)
    assert worker.run_once().state is JobState.FINAL_READY
    assert [c if isinstance(c, str) else c[0] for c in calls] == ['writer', 'render']
    assert produced['job_id'] == job_id and produced['audio_preset'] == 'mahabharat-epic'
    final = runtime.artifacts.get(job_id, JobState.FINAL_RENDERING, 'final')
    assert Path(final.path).parent.parent.name == 'kahani-renders'
    assert runtime.artifacts.get(job_id, JobState.FINAL_RENDERING, 'disclosure_record') is not None
    assert repo.for_job(job_id)['batch_qa']['artifact_checksum'] == hashlib.sha256(Path(final.path).read_bytes()).hexdigest()
    item = client.get('/api/batch-plans/review').json()[0]
    assert item['available'] and item['qa_ok'] and item['state'] == 'needs_review'
    assert item['script']['profile'] == 'm6-content-illustrated-v1'
    assert {entry['asset'] for entry in item['disclosure']['audio_licenses']} == {'voice', 'music'}
    # a changed final is detected, as for Kahani
    Path(final.path).write_bytes(b'changed')
    assert not client.get('/api/batch-plans/review').json()[0]['available']


def test_worker_without_the_illustrated_producer_or_with_a_failed_preflight_never_calls_the_writer(stack, monkeypatch):
    client, runtime = stack
    _, job_id = _produce(client, runtime, style_preset='mahabharat-epic')
    calls = []
    monkeypatch.setattr(runtime.orchestrator.content, 'generate_illustrated', lambda *a, **k: calls.append('writer') or _plan(), raising=False)
    class Broken:
        def preflight(self, audio_preset=None): raise ProviderValidationError('the sound-effect pack is missing')
    runtime.orchestrator.illustrated_producer = Broken()
    worker = WorkerService('illustrated-test-worker', runtime.jobs, runtime.orchestrator)
    worker.run_once()
    assert calls == [] and runtime.jobs.get(job_id).state is not JobState.SCRIPT_APPROVAL_REQUIRED
    assert 'sound-effect' in (runtime.jobs.get(job_id).failure_message or '')


def test_a_plain_batch_short_still_takes_the_standard_path(stack):
    client, runtime = stack
    _, job_id = _produce(client, runtime)
    request = runtime.jobs.get(job_id).request
    assert request.prompt_version != 'm6-content-illustrated-v1' and request.audio_preset is None
    assert 'audio_preset' not in request.model_dump(mode='json')


def test_missing_pictures_back_the_job_off_without_failing_or_consuming_retries(stack, monkeypatch):
    from tubeforge.core.errors import StillsPending
    client, runtime = stack
    _, job_id = _produce(client, runtime, style_preset='mahabharat-epic')
    monkeypatch.setattr(runtime.orchestrator.content, 'generate_illustrated', lambda *a, **k: _plan(), raising=False)
    class Producer:
        attempts = 0
        def preflight(self, audio_preset=None): pass
        def __call__(self, saved_plan, sources, folder, cancelled, **kw):
            Producer.attempts += 1
            raise StillsPending(8, 3)
    runtime.orchestrator.illustrated_producer = Producer()
    worker = WorkerService('illustrated-test-worker', runtime.jobs, runtime.orchestrator)
    assert worker.run_once().state is JobState.SCRIPT_APPROVAL_REQUIRED
    package = runtime.artifacts.get(job_id, JobState.CONTENT_GENERATING, 'content_package')
    runtime.approvals.record(uuid4().hex, job_id, ApprovalGate.SCRIPT, ApprovalStatus.APPROVED, actor='operator', reviewed_identity=package.checksum_sha256)
    before = runtime.jobs.get(job_id).attempt_count
    result = worker.run_once()
    assert Producer.attempts == 1 and result.state is JobState.KAHANI_RENDERING and result.failure_message is None
    job = runtime.jobs.get(job_id)
    assert job.claim_owner is None and job.next_retry_at is not None and job.attempt_count == before
    pending = [e.details for e in runtime.events.list_for_job(job_id) if e.event_type == 'stills_pending']
    assert pending and (pending[0]['needed'], pending[0]['ready']) == (8, 3)
    assert worker.run_once() is None            # backed off: not claimed again until the wait is over
    assert Producer.attempts == 1


def test_plain_illustrated_job_at_final_ready_waits_for_review_and_never_enters_the_story_stages(stack):
    """"Retry as new" makes an ordinary job. At Final ready it used to be claimed and failed on a Story-only timing map."""
    import sqlite3
    client, runtime = stack
    _, batch_job = _produce(client, runtime, style_preset='mahabharat-epic')
    runtime.jobs.update_state(batch_job, JobState.CANCELLED)          # let the worker see only the ordinary job
    job = runtime.jobs.create(uuid4().hex, runtime.jobs.get(batch_job).request)
    runtime.jobs.update_state(job.id, JobState.FINAL_READY)
    worker = WorkerService('plain-illustrated-worker', runtime.jobs, runtime.orchestrator)
    for _ in range(3):
        worker.run_once()
    current = runtime.jobs.get(job.id)
    assert current.state is JobState.FINAL_READY and current.failure_message is None and current.claim_owner is None
    kinds = [e.event_type for e in runtime.events.list_for_job(job.id)]
    assert 'job_claimed' not in kinds and 'job_error' not in kinds
    connection = sqlite3.connect(runtime.database.engine.url.database, timeout=1)
    try:
        connection.execute('BEGIN IMMEDIATE'); connection.execute('ROLLBACK')   # no write lock is left behind
    finally:
        connection.close()
