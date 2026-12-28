"""Generations backfill, pagination and file draft integration (no media calls)."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

from fastapi.testclient import TestClient

from tubeforge.api.app import create_app
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base, PublishJobRecord, PublishingAssetRecord
from tubeforge.db.repositories import ArtifactRepository, JobRepository
from tubeforge.db.session import create_database
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.pipeline.publishing_control import PublishingControl
from tubeforge.reference import manual_import as mi
from scripts.import_videos import backfill_entries


def test_file_draft_imports_staged_bytes_before_draft(tmp_path, monkeypatch):
    video = tmp_path / 'source.mp4'
    video.write_bytes(b'exact video')
    asset = SimpleNamespace(id='asset', staged_path=str(video), sha256=hashlib.sha256(video.read_bytes()).hexdigest())
    session = Mock()
    session.get.return_value = SimpleNamespace(platform='instagram')
    sessions = MagicMock()
    sessions.return_value.__enter__ = Mock(return_value=session)
    sessions.return_value.__exit__ = Mock(return_value=False)
    assets = SimpleNamespace(register_file=Mock(return_value=asset), jobs=Mock(), artifacts=Mock(), artifact_root=tmp_path)
    drafts = SimpleNamespace(_validate_metadata=Mock(), create_draft=Mock(return_value=SimpleNamespace(id='post')))
    imported = Mock(return_value=[mi.Result('Title', 'imported', 'job')])
    monkeypatch.setattr(mi, 'import_entries', imported)
    control = PublishingControl(sessions, drafts=drafts, assets=assets, queue=Mock(), data_root=tmp_path)
    result = control.prepare(account_id='ig', caption='caption', title='Title', video=video)
    assert result['id'] == 'post'
    assert imported.call_args.args[1][0].path == Path(asset.staged_path)
    assert imported.call_args.args[1][0].description == 'caption'
    drafts.create_draft.assert_called_once()
    imported.return_value = [mi.Result('Title', 'failed', detail='cannot read')]
    drafts.create_draft.reset_mock()
    import pytest
    with pytest.raises(ValueError, match='cannot read'):
        control.prepare(account_id='ig', caption='caption', video=video)
    drafts.create_draft.assert_not_called()


def test_backfill_discovers_publications_and_completed_runs(tmp_path):
    from datetime import UTC, datetime
    db = create_database(DatabaseConfig(url=f'sqlite:///{tmp_path / "db.sqlite"}'))
    Base.metadata.create_all(db.engine)
    now = datetime.now(UTC)
    with db.session_factory.begin() as session:
        session.add(PublishingAssetRecord(id='a', sha256='a' * 64, staged_path=str(tmp_path / 'staged.mp4'), size_bytes=5,
                                          duration_seconds=1, width=10, height=10, state='ready', created_at=now))
        session.add(PublishJobRecord(id='p', asset_id='a', source='manual', edition=0, state='draft', metadata_json='{}', created_at=now, updated_at=now))
    run = tmp_path / 'runs' / 'one'
    run.mkdir(parents=True)
    (run / 'final.mp4').write_bytes(b'video')
    (run / 'telemetry.json').write_text(json.dumps({'status': 'completed', 'title': 'Run'}))
    entries = backfill_entries(db, [run.parent])
    assert [entry.path for entry in entries] == [tmp_path / 'staged.mp4', run / 'final.mp4']
    assert entries[1].title == 'Run'
    db.dispose()


def test_search_pagination_and_review_player(tmp_path):
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f'sqlite:///{tmp_path / "db.sqlite"}'))
    app = create_app(settings)
    with TestClient(app) as client:
        runtime = app.state.runtime
        Base.metadata.create_all(runtime.database.engine)
        for number in range(55):
            runtime.jobs.create(f'job{number:03}', ContentRequest(topic=f'Video {number:03}', angle='test', audience='general', target_duration_seconds=60, language='en', prompt_version='test', sources=(SourceReference(source_id='s', url='https://example.com', title='Source'),)))
        first = client.get('/api/jobs', params={'limit': 50}).json()
        second = client.get('/api/jobs', params={'limit': 50, 'offset': 50}).json()
        assert len(first) == 50 and len(second) == 5
        assert not {row['id'] for row in first} & {row['id'] for row in second}
        assert [row['topic'] for row in client.get('/api/jobs', params={'search': 'Video 003'}).json()] == ['Video 003']
        assert client.get('/api/jobs', params={'limit': 0}).status_code == 422
        page = client.get('/').text
        assert 'Review video' in page and 'loadMoreJobs' in page and 'jobSearch' in page


def test_import_deduplicates_without_media_processes(tmp_path, monkeypatch):
    db = create_database(DatabaseConfig(url=f'sqlite:///{tmp_path / "db.sqlite"}'))
    Base.metadata.create_all(db.engine)
    runtime = SimpleNamespace(database=db, jobs=JobRepository(db.session_factory), artifacts=ArtifactRepository(db.session_factory))
    video = tmp_path / 'source.mp4'
    video.write_bytes(b'exact video')
    def bundle(entry, folder, **_):
        for name, content in {'final.mp4': entry.path.read_bytes(), 'cover.jpg': b'cover', 'storyboard.jpg': b'board', 'script.json': b'{}', 'timeline.json': b'{}'}.items():
            (folder / name).write_bytes(content)
        (folder / 'SHA256SUMS').write_text(''.join(f'{mi.sha256_file(folder / n)}  {n}\n' for n in ('final.mp4', 'cover.jpg')))
        return {'duration_seconds': 30, 'width': 100, 'height': 200}
    monkeypatch.setattr(mi, 'build_bundle', bundle)
    entry = mi.Entry(video, 'Video')
    assert mi.import_entries(runtime, [entry], tmp_path / 'artifacts', dry_run=True)[0].status == 'would import'
    assert runtime.jobs.list_recent() == []
    first = mi.import_entries(runtime, [entry], tmp_path / 'artifacts')[0]
    second = mi.import_entries(runtime, [entry], tmp_path / 'artifacts')[0]
    assert first.status == 'imported' and second.status == 'already tracked' and first.job_id == second.job_id
    final = next(a for a in runtime.artifacts.list_for_job(first.job_id) if a.name == 'final')
    assert Path(final.path).read_bytes() == video.read_bytes()
    db.dispose()


def test_topics_report_actual_job_state_even_outside_first_page(tmp_path):
    from tubeforge.db.models import PipelineJobRecord, TopicRecord
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f'sqlite:///{tmp_path / "db.sqlite"}'))
    app = create_app(settings)
    with TestClient(app) as client:
        runtime = app.state.runtime
        Base.metadata.create_all(runtime.database.engine)
        request = ContentRequest(topic='Finished', angle='test', audience='general', target_duration_seconds=60, language='en',
                                 prompt_version='test', sources=(SourceReference(source_id='s', url='https://example.com', title='Source'),))
        runtime.jobs.create('old-job', request)
        runtime.topics.create('stale', title='Old topic')
        runtime.topics.create('missing', title='Missing job')
        with runtime.database.session_factory.begin() as session:
            session.get(PipelineJobRecord, 'old-job').state = 'final_ready'
            for name, job in [('stale', 'old-job'), ('missing', 'gone')]:
                topic = session.get(TopicRecord, name)
                topic.status, topic.generation_job_id = 'generating', job
        rows = {row['id']: row for row in client.get('/api/topics', params={'queue_overview': 'true'}).json()}
        assert rows['stale']['job_state'] == 'final_ready'
        assert rows['missing']['job_state'] is None
        page = client.get('/').text
        assert "terminal.has(topic.job_state)" in page
        assert "waitingStates.has(topic.job_state)" in page


def test_checksum_mismatch_is_not_imported(tmp_path):
    db = create_database(DatabaseConfig(url=f'sqlite:///{tmp_path / "db.sqlite"}'))
    Base.metadata.create_all(db.engine)
    runtime = SimpleNamespace(database=db, jobs=JobRepository(db.session_factory), artifacts=ArtifactRepository(db.session_factory))
    video = tmp_path / 'staged.mp4'
    video.write_bytes(b'changed')
    result = mi.import_entries(runtime, [mi.Entry(video, 'Changed', extra={'expected_sha256': 'a' * 64})], tmp_path / 'artifacts', dry_run=True)[0]
    assert result.status == 'failed' and 'checksum' in result.detail
    assert runtime.jobs.list_recent() == []
    db.dispose()
