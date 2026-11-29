"""Real SQLite admission races, durable identity adoption and editable bounds."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import hashlib
import json
from pathlib import Path
from threading import Barrier

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from tubeforge.core import runtime_settings as rs
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.db.models import Base, ArtifactRecord, ClipEditAdmissionRecord, ClipEditHeadRecord, ClipRevisionRecord, JobEventRecord, PipelineJobRecord
from tubeforge.db.repositories import Artifact, ArtifactRepository, JobRepository
from tubeforge.db.session import create_database
from tubeforge.domain.clip_edits import ClipEdit
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_edits import ClipEditConflict, ClipEditService


@pytest.fixture
def context(tmp_path, monkeypatch):
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'edits.db'}"))
    Base.metadata.create_all(db.engine)
    store = rs.RuntimeSettings(tmp_path / 'settings.json')
    monkeypatch.setattr(rs, '_shared', store)
    root = tmp_path / 'artifacts'
    folder = root / 'source'
    folder.mkdir(parents=True)
    jobs, artifacts = JobRepository(db.session_factory), ArtifactRepository(db.session_factory)
    jobs.create('source', ContentRequest(topic='Source', angle='Clips', audience='general',
        target_duration_seconds=30, language='en', prompt_version='source-clip-v1',
        production_mode='source_clip', source_url='https://youtube.com/watch?v=ZIPCptw_Otg',
        sources=(SourceReference(source_id='video', url='https://youtube.com/watch?v=ZIPCptw_Otg', title='Source'),)))
    jobs.update_state('source', JobState.FINAL_READY)

    def save(stage, name, value):
        path = folder / (name + ('.mp4' if isinstance(value, bytes) else '.json'))
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        artifacts.save(Artifact('source', stage, name, str(path), checksum, {}))
        return checksum

    save(JobState.SOURCE_INSPECTING, 'source_metadata', {'id': 'ZIPCptw_Otg', 'url': 'https://www.youtube.com/live/ZIPCptw_Otg', 'duration_seconds': 120})
    save(JobState.SOURCE_ACQUIRING, 'clip_plan', {'source_window': [5, 110]})
    sha = save(JobState.CLIP_RENDERING, 'clip_001', b'original rendered clip')
    save(JobState.CLIP_RENDERING, 'clip_manifest', {'clips': [{'name': 'clip_001', 'checksum_sha256': sha,
        'path': str(folder/'clip_001.mp4'), 'candidate': {'start_time': '00:10', 'end_time': '00:30'}}]})
    save(JobState.FINAL_RENDERING, 'final', b'original selected final')
    now = [datetime(2026, 11, 24, tzinfo=UTC)]
    service = ClipEditService(db.session_factory, root, clock=lambda: now[0])
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=str(db.engine.url)))
    yield db, service, sha, root, save, store, settings, now
    db.dispose()


def edit(start=10, end=30, **kwargs):
    return ClipEdit(ranges=[{'start_us': start * 1_000_000, 'end_us': end * 1_000_000}], **kwargs)


def admit(context, value=None, **kwargs):
    _, service, sha, *_ = context
    return service.admit('source', 'clip_001', expected_base_checksum=sha,
                         base_revision_id=None, edit=value or edit(), actor='operator', **kwargs)


def test_adoption_is_persisted_once_without_mutating_media_or_original_manifest(context):
    db, service, sha, root, *_ = context
    before = {p: p.read_bytes() for p in (root/'source').glob('*') if p.is_file()}
    first = service.adopt('source', 'clip_001', expected_checksum=sha, actor='operator')
    again = ClipEditService(db.session_factory, root).adopt('source', 'clip_001', expected_checksum=sha, actor='operator')
    assert first == again and first['anchor_ranges_us'] == [[10_000_000, 30_000_000]]
    assert all(path.read_bytes() == content for path, content in before.items())
    with db.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ClipEditHeadRecord)) == 1
        assert session.scalar(select(func.count()).select_from(JobEventRecord).where(JobEventRecord.event_type == 'clip_identity_adopted')) == 1


def test_stale_adoption_rolls_back_and_recovery_reuses_immutable_orphan(context):
    db, service, sha, root, *_ = context
    with pytest.raises(ClipEditConflict, match='base changed'):
        service.adopt('source', 'clip_001', expected_checksum='0'*64, actor='operator')
    files = list((root/'source/clip-identities').glob('*.json'))
    assert len(files) == 1  # unreferenced immutable file is safe after DB rollback
    with db.session_factory() as session:
        assert not session.scalar(select(ClipEditHeadRecord))
        assert not session.scalar(select(ArtifactRecord).where(ArtifactRecord.name == 'clip_identity_clip_001'))
    service.adopt('source', 'clip_001', expected_checksum=sha, actor='operator')
    assert list((root/'source/clip-identities').glob('*.json')) == files


def test_repeating_request_after_reopening_database_coalesces_and_preserves_original(context):
    db, service, sha, root, *_ = context
    first = admit(context)
    reopened = create_database(DatabaseConfig(url=str(db.engine.url)))
    try:
        again = ClipEditService(reopened.session_factory, root).admit('source', 'clip_001',
            expected_base_checksum=sha, base_revision_id=None, edit=edit(), actor='operator')
        assert again == {**first, 'repeated': True}
        assert service.validate_for_execution(first['id'])['edit'] == edit().model_dump(mode='json')
    finally:
        reopened.dispose()
    assert (root/'source/final.mp4').read_bytes() == b'original selected final'
    with db.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ClipRevisionRecord)) == 1


@pytest.mark.parametrize('across_jobs', [False, True])
@pytest.mark.parametrize('same_edit', [True, False])
def test_concurrent_submissions_admit_only_one_pending_revision(context, same_edit, across_jobs):
    db, service, sha, root, *_ = context
    if across_jobs:
        copy_clip_job(db)
    barrier = Barrier(2)
    def submit(index):
        barrier.wait(timeout=10)
        try:
            return ClipEditService(db.session_factory, root).admit('copy' if across_jobs and index else 'source', 'clip_001',
                expected_base_checksum=sha, base_revision_id=None,
                edit=edit(hook_title='' if same_edit else str(index)), actor='operator')
        except ClipEditConflict as error:
            return error
    with ThreadPoolExecutor(max_workers=2) as pool:
        values = list(pool.map(submit, range(2)))
    admitted = [value for value in values if isinstance(value, dict)]
    assert len(admitted) == (2 if same_edit and not across_jobs else 1)
    assert len({value['id'] for value in admitted}) == 1
    with db.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ClipRevisionRecord)) == 1
        head = session.scalar(select(ClipEditAdmissionRecord))
        assert head.active_revision_id == admitted[0]['id']


def test_pending_edit_stale_base_and_cooldown_are_independent(context):
    db, service, sha, root, _, store, settings, now = context
    first = admit(context)
    with pytest.raises(ClipEditConflict) as caught:
        admit(context, edit(11, 31))
    assert caught.value.revision_id == first['id']
    assert service.cancel_pending(first['id'], actor='operator')['state'] == 'cancelled'
    assert service.cancel_pending(first['id'], actor='operator')['repeated']
    store.update('clips.edit_cooldown_seconds', 90, 'operator', settings)
    now[0] += timedelta(seconds=60)
    with pytest.raises(ClipEditConflict) as caught:
        admit(context, edit(11, 31))
    assert caught.value.retry_after_seconds == 30
    now[0] += timedelta(seconds=30)
    second = admit(context, edit(11, 31))
    assert second['id'] != first['id']
    with pytest.raises(ClipEditConflict, match='base changed'):
        service.admit('source', 'clip_001', expected_base_checksum='0'*64,
                     base_revision_id=None, edit=edit(12, 32), actor='operator')


def test_min_max_overrides_reach_admission_and_execution(context):
    _, service, _, _, _, store, settings, _ = context
    store.update('clips.edit_min_seconds', 25, 'operator', settings)
    with pytest.raises(ValueError, match='25–180'):
        admit(context)
    store.update('clips.qa_min_seconds',30,'operator',settings)
    with pytest.raises(ValueError,match='30–180'):
        admit(context)
    store.reset('clips.qa_min_seconds','operator',settings)
    store.reset('clips.edit_min_seconds', 'operator', settings)
    accepted = admit(context)
    store.update('clips.edit_max_seconds', 10, 'operator', settings)
    with pytest.raises(ValueError, match='3–10'):
        service.validate_for_execution(accepted['id'])
    store.update('clips.edit_min_seconds', 20, 'operator', settings)
    with pytest.raises(ValueError, match='Settings'):
        service.validate_for_execution(accepted['id'])


@pytest.mark.parametrize('value', [edit(0, 20), edit(100, 120), edit(10, 12)])
def test_source_window_and_default_duration_bounds_are_enforced(context, value):
    with pytest.raises(ValueError):
        admit(context, value)


def test_source_evidence_changes_and_claimed_parent_block_execution(context):
    db, service, _, root, save, *_ = context
    accepted = admit(context)
    with db.session_factory.begin() as session:
        session.get(PipelineJobRecord, 'source').claim_owner = 'other-worker'
    with pytest.raises(ClipEditConflict, match='unclaimed'):
        service.validate_for_execution(accepted['id'])
    with db.session_factory.begin() as session:
        session.get(PipelineJobRecord, 'source').claim_owner = None
    save(JobState.SOURCE_INSPECTING, 'source_metadata', {'id': 'ZIPCptw_Otg', 'url': 'https://youtube.com/watch?v=ZIPCptw_Otg', 'duration_seconds': 121})
    with pytest.raises(ClipEditConflict, match='evidence changed'):
        service.validate_for_execution(accepted['id'])


def test_changed_raw_bytes_and_deleted_identity_are_rejected(context):
    db, service, _, root, *_ = context
    accepted = admit(context)
    path = root/'source/clip_001.mp4'
    original = path.read_bytes()
    path.write_bytes(b'changed')
    with pytest.raises(ValueError, match='changed'):
        service.validate_for_execution(accepted['id'])
    path.write_bytes(original)
    with db.session_factory.begin() as session:
        item = session.scalar(select(ArtifactRecord).where(ArtifactRecord.name == 'clip_identity_clip_001'))
        session.delete(item)
    with pytest.raises(ClipEditConflict, match='identity is missing'):
        service.validate_for_execution(accepted['id'])


@pytest.mark.parametrize('actor', ['', None, ' '*3])
def test_actor_is_required_before_writing(context, actor):
    db, service, sha, *_ = context
    with pytest.raises(ValueError, match='actor'):
        service.adopt('source', 'clip_001', expected_checksum=sha, actor=actor)
    with db.session_factory() as session:
        assert not session.scalar(select(ClipEditHeadRecord))


@pytest.mark.parametrize('value', [float('nan'), float('inf'), True, 1.5, -1])
def test_edit_timestamps_are_strict_integer_source_microseconds(value):
    with pytest.raises(ValidationError):
        ClipEdit(ranges=[{'start_us': value, 'end_us': 20_000_000}])


def test_late_worker_start_does_not_bypass_persisted_cooldown(context):
    db, service, _, _, _, _, _, now = context
    first = admit(context)
    service.cancel_pending(first['id'], actor='operator')
    now[0] += timedelta(hours=1)
    with db.session_factory.begin() as session:
        # A later worker stage will persist this when it claims the admitted edit.
        session.scalar(select(ClipEditAdmissionRecord)).last_started_at = now[0]
    with pytest.raises(ClipEditConflict) as caught:
        admit(context, edit(11, 31))
    assert caught.value.retry_after_seconds == 60


def test_ordered_multirange_total_and_exact_default_upper_bound(context):
    _, service, sha, _, save, *_ = context
    save(JobState.SOURCE_INSPECTING, 'source_metadata', {'id': 'ZIPCptw_Otg', 'url': 'https://youtube.com/watch?v=ZIPCptw_Otg', 'duration_seconds': 900})
    save(JobState.SOURCE_ACQUIRING, 'clip_plan', {'source_window': [0, 900]})
    value = ClipEdit(ranges=[{'start_us': 200_000_000, 'end_us': 230_000_000},
                            {'start_us': 0, 'end_us': 150_000_000}])
    accepted = admit(context, value)
    assert service.validate_for_execution(accepted['id'])['edit']['ranges'] == value.model_dump(mode='json')['ranges']
    service.cancel_pending(accepted['id'], actor='operator')
    too_long = value.model_copy(update={'ranges': (*value.ranges[:-1], value.ranges[-1].model_copy(update={'end_us': 150_000_001}))})
    with pytest.raises(ValueError, match='3–180'):
        admit(context, too_long)
    with pytest.raises(ClipEditConflict, match='base changed'):
        service.admit('source', 'clip_001', expected_base_checksum=sha,
                     base_revision_id='f'*32, edit=value, actor='operator')


def copy_clip_job(db):
    with db.session_factory.begin() as session:
        original = session.get(PipelineJobRecord, 'source')
        session.add(PipelineJobRecord(id='copy', request_json=original.request_json,
            state=original.state, created_at=original.created_at, updated_at=original.updated_at, attempt_count=0))
        records = list(session.scalars(select(ArtifactRecord).where(ArtifactRecord.job_id=='source')))
        for record in records:
            if record.name.startswith('clip_identity_'):
                continue
            session.add(ArtifactRecord(job_id='copy',stage=record.stage,name=record.name,path=record.path,
                checksum_sha256=record.checksum_sha256,provenance_json=record.provenance_json,created_at=record.created_at))


def test_pending_admission_covers_selected_children_and_separate_source_jobs(context):
    db, service, sha, root, *_ = context
    first = admit(context)
    # Its publishing base stays independent; admission follows the source moment.
    copy_clip_job(db)
    with pytest.raises(ClipEditConflict) as caught:
        service.admit('copy','clip_001',expected_base_checksum=sha,base_revision_id=None,edit=edit(),actor='operator')
    assert caught.value.revision_id == first['id']
    with db.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ClipRevisionRecord)) == 1


def test_changed_source_plan_requires_new_adoption_even_when_edit_still_fits(context):
    _, service, _, _, save, *_ = context
    accepted = admit(context)
    save(JobState.SOURCE_ACQUIRING, 'clip_plan', {'source_window': [0, 120]})
    with pytest.raises(ClipEditConflict, match='evidence changed'):
        service.validate_for_execution(accepted['id'])
