"""An admitted edit travels through the real worker and retains its source final."""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from test_clip_edit_admission import context, edit, admit
from test_pipeline_orchestrator import pipeline, fake_clip_quality
from tubeforge.core.config import WorkerConfig, SourceClipConfig
from tubeforge.core.errors import ProviderValidationError, RetryableProviderError
from tubeforge.db.models import ClipRevisionRecord, ClipEditAdmissionRecord
from tubeforge.db.repositories import JobRepository, ArtifactRepository, ApprovalRepository, JobEventRepository
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_edits import ClipEditConflict
from tubeforge.pipeline.orchestrator import PipelineInterrupted
from tubeforge.pipeline.publishing_assets import PublishingAssetRegistry
from tubeforge.workers.service import WorkerService
from tubeforge.clips.cancellation import TaskCancelled


@pytest.fixture
def revision_worker(context,pipeline,fake_clip_quality):
    db,service,sha,root,_,_,_,now=context
    runner=pipeline[0]
    runner.jobs=JobRepository(db.session_factory)
    runner.artifacts=ArtifactRepository(db.session_factory)
    runner.approvals=ApprovalRepository(db.session_factory)
    runner.events=JobEventRepository(db.session_factory)
    runner.artifact_root=root
    runner.source_clips=SourceClipConfig(enabled=True)
    runner.jobs.update_state('source',JobState.PUBLICATION_APPROVAL_REQUIRED)
    class Clips:
        prepared=rendered=0
        fail=None
        def analyze(self,*args):pytest.fail('a revision must never reselect')
        def render(self,*args):pytest.fail('use the isolated revision renderer')
        def revision_transcript(self,*args):return {'words':[{'text':'word','start':10000,'end':11000}]}
        def prepare_revision(self,jid,work,params,**kwargs):
            self.prepared+=1
            if self.fail=='prepare':
                self.fail=None
                raise RetryableProviderError('temporary source failure')
            source=work/'source.mp4';source.parent.mkdir(parents=True,exist_ok=True);source.write_bytes(b'prepared')
            return {'video_path':str(source),'segments':[kwargs['segment']]}
        def render_revision(self,jid,work,params,analysis,**kwargs):
            self.rendered+=1
            if self.fail=='render':raise ProviderValidationError('rejected revision')
            if self.fail=='cancel':raise TaskCancelled()
            path=work/'immutable-revision.mp4';path.write_bytes(b'new revision')
            return [{'path':str(path)}]
    clips=Clips();runner.clip_runner=clips
    worker=WorkerService('revision-worker',runner.jobs,runner,
        WorkerConfig(lease_seconds=120,heartbeat_seconds=1,retry_base_seconds=1,retry_max_seconds=2),clock=lambda:now[0])
    return runner,worker,clips


def test_admission_creates_a_typed_job_and_worker_finishes_a_preview(context,revision_worker):
    db,service,_,root,*_=context
    runner,worker,clips=revision_worker
    first=admit(context)
    assert runner.jobs.get(first['id']).request.clip_revision_id==first['id']
    assert 'clip_revision_id' not in runner.jobs.get('source').request.model_dump()
    result=worker.run_once()
    assert result.state is JobState.FINAL_READY
    assert clips.prepared==clips.rendered==1
    named=runner.artifacts.get(result.id,JobState.CLIP_RENDERING,'clip_revision_'+result.id)
    assert named and Path(named.path).read_bytes()==b'new revision'
    assert runner.artifacts.get(result.id,JobState.FINAL_RENDERING,'final').path==named.path
    assert (root/'source/final.mp4').read_bytes()==b'original selected final'
    assert worker.run_once() is None
    with db.session_factory() as session:
        assert session.get(ClipRevisionRecord,result.id).state=='ready'
        assert session.scalar(select(ClipEditAdmissionRecord)).active_revision_id is None
    registry=PublishingAssetRegistry(db.session_factory,runner.jobs,runner.artifacts,root)
    with pytest.raises(ValueError,match='select this revision'):
        registry.register_final(result.id)


def test_source_retry_keeps_one_revision_and_resume_reuses_admission(context,revision_worker):
    db,_,_,_,_,_,_,now=context
    runner,worker,clips=revision_worker
    first=admit(context);clips.fail='prepare'
    assert worker.run_once().state is JobState.FAILED_RETRYABLE
    with db.session_factory() as session:
        assert session.scalar(select(ClipEditAdmissionRecord)).active_revision_id==first['id']
    now[0]+=timedelta(seconds=3)
    assert worker.run_once().state is JobState.FINAL_READY
    assert clips.prepared==2 and clips.rendered==1
    with db.session_factory() as session:
        assert session.get(ClipRevisionRecord,first['id']).state=='ready'


def test_interrupted_worker_resumes_prepared_source(context,revision_worker):
    runner,worker,clips=revision_worker
    first=admit(context)
    with pytest.raises(PipelineInterrupted):
        worker.run_once(interrupt_after=JobState.CLIP_RENDERING)
    assert clips.prepared==1 and clips.rendered==0
    assert worker.run_once().state is JobState.FINAL_READY
    assert clips.prepared==clips.rendered==1


@pytest.mark.parametrize('cancel',[False,True])
def test_failure_or_cancellation_releases_admission_without_changing_original(context,revision_worker,cancel):
    db,_,_,root,_,_,_,now=context
    runner,worker,clips=revision_worker
    first=admit(context)
    if cancel:runner.jobs.request_cancellation(first['id'],now=now[0])
    else:clips.fail='render'
    expected=JobState.CANCELLED if cancel else JobState.FAILED_VALIDATION
    assert worker.run_once().state is expected
    assert (root/'source/final.mp4').read_bytes()==b'original selected final'
    with db.session_factory() as session:
        assert session.scalar(select(ClipEditAdmissionRecord)).active_revision_id is None
        assert session.get(ClipRevisionRecord,first['id']).state==('cancelled' if cancel else 'failed')


def test_stale_worker_cannot_execute_or_settle(context,revision_worker):
    db,service,*_=context
    first=admit(context)
    with pytest.raises(ClipEditConflict,match='ownership'):
        service.execution(first['id'],'stale-worker')
    with pytest.raises(ClipEditConflict,match='ownership'):
        service.settle_worker(first['id'],'stale-worker')
    with db.session_factory() as session:
        assert session.get(ClipRevisionRecord,first['id']).state=='queued'


def test_cancelled_render_resumes_its_prepared_inputs_after_cooldown(context,revision_worker):
    db,_,_,_,_,_,_,now=context
    runner,worker,clips=revision_worker
    first=admit(context);clips.fail='cancel'
    assert worker.run_once().state is JobState.CANCELLED
    assert clips.prepared==1
    now[0]+=timedelta(seconds=61)
    runner.jobs.resume_paused(first['id'])
    clips.fail=None
    assert worker.run_once().state is JobState.FINAL_READY
    assert clips.prepared==1 and clips.rendered==2


def test_worker_rejects_a_job_borrowing_another_revision_id():
    from tubeforge.pipeline.clip_revision_runs import run_stage
    job=SimpleNamespace(id='another-job',request=SimpleNamespace(clip_revision_id='a'*32))
    with pytest.raises(ProviderValidationError,match='does not match'):
        run_stage(None,job,'worker',None,None)


def test_exhausted_retry_releases_revision_admission_atomically(context,revision_worker):
    db,*_=context
    runner,worker,clips=revision_worker
    first=admit(context);clips.fail='prepare'
    worker.config=worker.config.model_copy(update={'max_attempts':1})
    assert worker.run_once().state is JobState.FAILED_EXHAUSTED
    with db.session_factory() as session:
        assert session.get(ClipRevisionRecord,first['id']).state=='failed'
        assert session.scalar(select(ClipEditAdmissionRecord)).active_revision_id is None


def test_pausing_a_queued_revision_releases_its_admission(context,revision_worker):
    db,_,_,_,_,_,_,now=context
    runner,worker,clips=revision_worker
    first=admit(context)
    assert runner.jobs.pause(first['id'],now=now[0])=='paused'
    with db.session_factory() as session:
        assert session.get(ClipRevisionRecord,first['id']).state=='cancelled'
        assert session.scalar(select(ClipEditAdmissionRecord)).active_revision_id is None
    now[0]+=timedelta(seconds=61)
    runner.jobs.resume_paused(first['id'])
    assert worker.run_once().state is JobState.FINAL_READY
