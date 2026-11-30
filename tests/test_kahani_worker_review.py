"""Fake Kahani worker-to-review path; no model, browser, FFmpeg or network."""
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.batch_plans import BatchShort
from tubeforge.core import runtime_settings
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.db.batch_plans import BatchPlanRepository
from tubeforge.db.models import Base
from tubeforge.db.session import create_database
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.domain.states import JobState
from tubeforge.pipeline.kahani_short import build_content_package
from tubeforge.rendering.kahani.schema import KahaniPlan
from tubeforge.workers.service import WorkerService


@pytest.mark.parametrize('revise', [False, True])
def test_fake_worker_reaches_signed_in_day_review_with_exact_approval(tmp_path, monkeypatch, revise):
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
        assert client.get('/api/batch-plans/review').status_code == 401
        assert client.post('/login', json={'username': 'operator', 'password': 'correct-horse-battery-staple'}).status_code == 200
        client.headers['x-csrf-token'] = client.cookies['tubeforge_csrf']
        from datetime import UTC, datetime
        from tubeforge.db.models import SocialAccountRecord
        from tubeforge.pipeline.publishing_assets import PublishingAssetRegistry
        now = datetime.now(UTC)
        with runtime.database.session_factory.begin() as session:
            session.add(SocialAccountRecord(id='kahani-yt', platform='youtube', display_name='Series channel',
                external_account_id='UC-kahani', auth_type='oauth', credential_ciphertext='fixture',
                status='connected', last_validated_at=now, created_at=now, updated_at=now))
        repo = BatchPlanRepository(runtime.database.session_factory)
        repo.import_shorts([BatchShort(id='kahani-test', title='Rani', concept='Story', profile='kahani', voice_id='hf_alpha', prepare_draft_after_review=True,
            destination_account_ids=['kahani-yt'], destination_identities={'kahani-yt':'UC-kahani'}, beats=[{'t': 0, 'point': 'Hook'}])], commit=True)
        created = client.post('/api/batch-plans/produce', json={'ids': ['kahani-test']})
        assert created.status_code == 200, created.text
        job_id = created.json()['items'][0]['job_id']
        assert runtime.jobs.get(job_id).request.voice_id == 'hf_alpha'
        value = json.loads((Path(__file__).parent / 'fixtures/scripts/kahani_good.json').read_text())
        for scene in value['scenes']:
            scene['source_ids'] = []
        plan = KahaniPlan.model_validate(value)
        calls = []
        monkeypatch.setattr(runtime.orchestrator.content, 'generate_kahani', lambda request, **kw: calls.append('writer') or plan, raising=False)
        def producer(saved_plan, sources, folder, cancelled):
            calls.append('render')
            (folder / 'reference/mix').mkdir(parents=True)
            for name in ('final.mp4', 'thumbnail.jpg', 'timeline.json', 'quality_report.json'):
                (folder / name).write_text('fake media')
            (folder / 'content_package.json').write_text(json.dumps(build_content_package(saved_plan, sources), ensure_ascii=False, indent=2))
            (folder / 'reference/mix/audio-provenance.json').write_text(json.dumps({'audio_licenses': [{'asset': 'voice'}, {'asset': 'music', 'mode': 'synthesized'}]}))
        runtime.orchestrator.kahani_producer = producer
        worker = WorkerService('kahani-test-worker', runtime.jobs, runtime.orchestrator)
        assert worker.run_once().state is JobState.SCRIPT_APPROVAL_REQUIRED
        script = client.get(f'/api/jobs/{job_id}/script')
        assert script.status_code == 200
        assert script.json()['editable'] is False
        assert script.json()['ai_revision_allowed'] is True
        if revise:
            original_id = job_id
            queued = client.post(f'/api/jobs/{job_id}/ai-script-revision', json={
                'instruction':'सरल भाषा में समझाएँ', 'expected_checksum':script.json()['reviewed_identity']})
            assert queued.status_code == 201, queued.text
            job_id = queued.json()['job_id']
            assert runtime.jobs.get(original_id).state is JobState.CANCELLED
            assert worker.run_once().state is JobState.SCRIPT_APPROVAL_REQUIRED
            script = client.get(f'/api/jobs/{job_id}/script')
            assert script.status_code == 200
        assert client.post(f'/api/jobs/{job_id}/approvals/script', json={'status': 'approved', 'actor': 'operator',
                            'reviewed_identity': script.json()['reviewed_identity']}).status_code == 200
        import subprocess
        qa_commands = []
        class FakeChecker:
            returncode = 0
            def __init__(self, command, **kwargs): qa_commands.append(command)
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def communicate(self, timeout=None): return ('fake QA passed', '')
        monkeypatch.setattr(subprocess, 'Popen', FakeChecker)
        assert worker.run_once().state is JobState.FINAL_READY
        final = runtime.artifacts.get(job_id, JobState.FINAL_RENDERING, 'final')
        assert qa_commands and qa_commands[0][-2] == str(Path(final.path).parent)
        assert repo.for_job(job_id)['batch_qa']['artifact_checksum'] == hashlib.sha256(Path(final.path).read_bytes()).hexdigest()
        item = client.get('/api/batch-plans/review').json()[0]
        assert item['available'] and item['qa_ok'] and item['state'] == 'needs_review'
        assert item['script']['profile'] == 'm6-content-kahani-v1'
        assert {entry['asset'] for entry in item['disclosure']['audio_licenses']} == {'voice', 'music'}
        assert item['disclosure']['eligible'] and item['disclosure']['originality']['status'] == 'not_checked'
        identity = item['reviewed_identity']
        # A forged or changed policy cannot relax the evidence gate.
        policy = runtime.artifacts.get(job_id, JobState.CONTENT_GENERATING, 'kahani_source_policy')
        saved_policy = Path(policy.path).read_bytes()
        Path(policy.path).write_text('{}')
        assert not client.get('/api/batch-plans/review').json()[0]['disclosure']['eligible']
        assert client.post('/api/batch-plans/kahani-test/review', json={'action': 'approve', 'reviewed_identity': identity,
                            'disclosure_required': True}).status_code == 409
        Path(policy.path).write_bytes(saved_policy)
        # The exact final and operator-provided evidence can now be approved explicitly.
        assert client.post('/api/batch-plans/kahani-test/review', json={'action': 'approve', 'reviewed_identity': identity,
                            'disclosure_required': True}).status_code == 200
        # The approved Kahani package must reach the ordinary publishing draft
        # APIs without pretending to be a standard ContentPackage.
        monkeypatch.setattr(PublishingAssetRegistry, '_probe', lambda self, path: (45.0, 1080, 1920))
        defaults = client.get('/api/batch-plans/kahani-test/post-defaults', params={'reviewed_identity': identity})
        assert defaults.status_code == 200, defaults.text
        assert defaults.json()['youtube']['caption'] == item['script']['metadata']['description']
        from tubeforge.db.batch_review import BatchReviewRepository
        from tubeforge.pipeline.manual_publish import ManualPublishService
        from tubeforge.pipeline.publication_crosspost import DayReviewCrosspost
        from tubeforge.pipeline.reviewed_draft_preparation import ReviewedDraftPreparation
        from tubeforge.db.models import PublishJobRecord
        from sqlalchemy import select
        reviews = BatchReviewRepository(runtime.database.session_factory, runtime.orchestrator.artifact_root, runtime.orchestrator.music_catalog)
        drafts = ManualPublishService(runtime.database.session_factory, review_repository=reviews)
        assets = PublishingAssetRegistry(runtime.database.session_factory, runtime.jobs, runtime.artifacts, runtime.orchestrator.artifact_root)
        preparation = ReviewedDraftPreparation(runtime.database.session_factory,
            DayReviewCrosspost(runtime.database.session_factory, reviews, assets, drafts))
        assert repo.for_job(job_id)['draft_preparation']['state'] == 'pending'
        # Simulate a restart after creating/reusing the post but before ack.
        finish = preparation._finish
        monkeypatch.setattr(preparation, '_finish', lambda *args: (_ for _ in ()).throw(RuntimeError('crash before ack')))
        with pytest.raises(RuntimeError, match='crash before ack'):
            preparation.tick()
        with runtime.database.session_factory() as session:
            created_posts = session.scalars(select(PublishJobRecord)).all()
            assert len(created_posts) == 1
            post_id = created_posts[0].id
        assert json.loads(drafts.deliveries(post_id)[0].metadata_json)['caption'] == defaults.json()['youtube']['caption']
        # Keep a text edit made between creation and restart acknowledgement.
        drafts.edit_metadata(post_id, reviewed_identity=drafts.review_identity(post_id), actor='operator',
            destination_updates={'kahani-yt':{'caption':'Operator-selected description'}})
        monkeypatch.setattr(preparation, '_finish', finish)
        assert preparation.tick() == [{'id':'kahani-test', 'state':'prepared', 'post_id':post_id}]
        assert json.loads(drafts.deliveries(post_id)[0].metadata_json)['caption'] == 'Operator-selected description'
        assert preparation.tick() == []
        with runtime.database.session_factory() as session:
            posts = session.scalars(select(PublishJobRecord)).all()
            assert len(posts) == 1 and posts[0].state == 'draft' and posts[0].submitted_at is None
        assert client.get('/api/batch-plans/review').json()[0]['draft_preparation']['state'] == 'prepared'
        final = runtime.artifacts.get(job_id, JobState.FINAL_RENDERING, 'final')
        Path(final.path).write_bytes(b'changed')
        changed = client.get('/api/batch-plans/review').json()[0]
        assert not changed['available'] and not changed['qa_ok']
        assert calls == (['writer', 'writer', 'render'] if revise else ['writer', 'render'])
    db.dispose()
