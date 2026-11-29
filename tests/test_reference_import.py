import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import Base
from tubeforge.db.repositories import ArtifactRepository, JobRepository
from tubeforge.db.session import create_database
from tubeforge.reference.import_bundle import import_reference


@pytest.fixture
def setup(tmp_path):
    database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'db.sqlite'}"))
    Base.metadata.create_all(database.engine)
    runtime = SimpleNamespace(database=database, jobs=JobRepository(database.session_factory), artifacts=ArtifactRepository(database.session_factory))
    folder = tmp_path / 'bundle'
    folder.mkdir()
    for name, data in {'final.mp4': b'video', 'cover.jpg': b'cover', 'storyboard.jpg': b'board', 'script.json': b'{}', 'timeline.json': b'{}'}.items():
        (folder / name).write_bytes(data)
    (folder / 'SHA256SUMS').write_text(''.join(f'{hashlib.sha256((folder / name).read_bytes()).hexdigest()}  {name}\n' for name in ('final.mp4', 'cover.jpg')))
    yield runtime, folder, tmp_path / 'artifacts'
    database.dispose()


def test_reference_import_records_read_only_job_and_checksum_provenance(setup):
    runtime, folder, root = setup
    job_id = import_reference(runtime, folder, 'Reference', root)
    assert runtime.jobs.get(job_id).reference_only
    artifacts = {a.name: a for a in runtime.artifacts.list_for_job(job_id)}
    assert {'final', 'cover', 'storyboard', 'reference_script', 'reference_timeline'} <= artifacts.keys()
    assert artifacts['final'].provenance['supplier_checksum_verified'] is True
    assert artifacts['reference_script'].provenance['supplier_checksum_verified'] is False
    assert Path(artifacts['final'].path).read_bytes() == b'video'


def test_checksum_failure_creates_no_job_or_artifacts(setup):
    runtime, folder, root = setup
    (folder / 'final.mp4').write_bytes(b'changed')
    with pytest.raises(ValueError, match='checksum mismatch'):
        import_reference(runtime, folder, 'Reference', root)
    assert runtime.jobs.list_recent() == []
    assert not root.exists() or not list(root.iterdir())


def test_reference_api_is_viewable_and_rejects_mutations(setup):
    from fastapi.testclient import TestClient
    from tubeforge.api.app import create_app
    from tubeforge.core.config import AppConfig, Settings

    runtime, folder, root = setup
    job_id = import_reference(runtime, folder, 'Reference', root)
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=str(runtime.database.engine.url)))
    with TestClient(create_app(settings)) as client:
        job = next(j for j in client.get('/api/jobs').json() if j['id'] == job_id)
        assert job['reference_only'] and not job['deletable'] and not job['can_retry_as_new']
        assert client.get(f'/api/jobs/{job_id}/script').json()['script'] == {}
        assert client.get(f'/api/jobs/{job_id}/artifacts/final').content == b'video'
        for path in (f'/api/jobs/{job_id}/approvals/script', f'/api/jobs/{job_id}/retry',
                     f'/api/jobs/{job_id}/scene-revisions', f'/api/publishing/jobs/{job_id}/thumbnail',
                     f'/api/clip-jobs/{job_id}/clips/clip_001/approve'):
            response = client.post(path, json={})
            assert response.status_code == 409, (path, response.text)
            assert 'read-only' in response.json()['detail']
        response = client.post('/api/publishing/drafts', json={'job_id': job_id, 'destinations': {'account': {}}})
        assert response.status_code == 409


def test_failed_database_write_rolls_back_and_removes_files(setup, monkeypatch):
    runtime, folder, root = setup
    def fail(*args, **kwargs):
        raise RuntimeError('simulated database failure')
    monkeypatch.setattr(runtime.artifacts, 'save', fail)
    with pytest.raises(RuntimeError, match='simulated'):
        import_reference(runtime, folder, 'Reference', root)
    assert runtime.jobs.list_recent() == []
    assert not list(root.iterdir())


def test_signed_in_reference_dashboard_and_mutation_guard(setup):
    from fastapi.testclient import TestClient
    from tubeforge.api.app import create_app
    from tubeforge.core.config import AppConfig, AuthConfig, Settings

    runtime, folder, root = setup
    job_id = import_reference(runtime, folder, 'Reference', root)
    settings = Settings(app=AppConfig(name='test', environment='test'), auth=AuthConfig(enabled=True),
                        database=DatabaseConfig(url=str(runtime.database.engine.url)))
    with TestClient(create_app(settings)) as client:
        client.app.state.runtime.auth.create_admin('reference-reviewer', 'correct-horse-battery-staple')
        assert client.get('/api/jobs').status_code == 401
        assert client.post('/login', json={'username': 'reference-reviewer', 'password': 'correct-horse-battery-staple'}).status_code == 200
        dashboard = client.get('/').text
        assert "badge.textContent=j.reference_only?'Reference'" in dashboard
        assert "if(!j.reference_only&&j.artifacts.includes('final')){const thumb" in dashboard
        assert "if(!j.reference_only&&['final_ready'" in dashboard
        assert next(j for j in client.get('/api/jobs').json() if j['id'] == job_id)['reference_only']
