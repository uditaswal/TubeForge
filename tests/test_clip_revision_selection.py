"""Selection changes the registered final atomically, preserving original bytes."""
import hashlib
import json
from pathlib import Path
import shutil

import pytest
from sqlalchemy import select

from test_clip_edit_admission import context,admit
from tubeforge.db.models import ClipRevisionRecord,ClipEditAdmissionRecord,PipelineJobRecord,ArtifactRecord
from tubeforge.db.repositories import Artifact,ArtifactRepository
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_edits import ClipEditConflict
from tubeforge.pipeline.clip_selection import select_revision


def make_ready(context,first,content=b'ready edited video'):
    db,service,sha,root,*_=context
    folder=root/first['id'];folder.mkdir(exist_ok=True)
    video=folder/'revision.mp4';video.write_bytes(content)
    checksum=hashlib.sha256(video.read_bytes()).hexdigest()
    qa=folder/'qa.json';qa.write_text(json.dumps({'profile':'source-clip-v1','passed':True,'final_checksum_sha256':checksum}))
    repo=ArtifactRepository(db.session_factory)
    repo.save(Artifact(first['id'],JobState.CLIP_RENDERING,'clip_revision_'+first['id'],str(video),checksum,{}))
    repo.save(Artifact(first['id'],JobState.FINAL_READY,'quality_report',str(qa),hashlib.sha256(qa.read_bytes()).hexdigest(),{}))
    with db.session_factory.begin() as session:
        session.get(PipelineJobRecord,first['id']).state=JobState.FINAL_READY.value
        session.get(ClipRevisionRecord,first['id']).state='ready'
        session.scalar(select(ClipEditAdmissionRecord)).active_revision_id=None
    return first,checksum,video


@pytest.fixture
def ready(context):
    return make_ready(context,admit(context))


def choose(context,ready,**updates):
    _,service,sha,*_=context
    first,checksum,_=ready
    body=dict(expected_base_checksum=sha,base_revision_id=None,expected_selection_id=None,
              expected_revision_checksum=checksum,actor='signed-in-operator')
    body.update(updates)
    return select_revision(service,'source','clip_001',first['id'],**body)


def test_selected_media_survives_revision_job_cleanup_and_original_is_untouched(context,ready):
    db,service,sha,root,*_=context
    result=choose(context,ready)
    repo=ArtifactRepository(db.session_factory)
    selected=repo.get('source',JobState.FINAL_RENDERING,'final')
    assert selected.checksum_sha256==ready[1] and Path(selected.path).read_bytes()==b'ready edited video'
    assert (root/'source/final.mp4').read_bytes()==b'original selected final'
    assert not (Path(selected.path).parent/'publishing/thumbnail.json').exists()
    shutil.rmtree(root/ready[0]['id'])
    assert Path(selected.path).read_bytes()==b'ready edited video'
    state=service.revision_status('source','clip_001')
    row=next(item for item in state['revisions'] if item['id']==ready[0]['id'])
    assert row['video_url']==f"/api/jobs/source/artifacts/clip_revision_{ready[0]['id']}"
    repeated=choose(context,ready)
    assert repeated['repeated'] and repeated['selection_id']==result['selection_id']
    with db.session_factory() as session:
        assert session.get(PipelineJobRecord,'source').state==JobState.FINAL_READY.value


@pytest.mark.parametrize('field,value',[('expected_base_checksum','0'*64),('expected_selection_id','f'*32),('base_revision_id','f'*32),('expected_revision_checksum','0'*64)])
def test_stale_selection_never_changes_final(context,ready,field,value):
    db,_,_,root,*_=context
    before=ArtifactRepository(db.session_factory).get('source',JobState.FINAL_RENDERING,'final')
    with pytest.raises(ClipEditConflict):choose(context,ready,**{field:value})
    assert ArtifactRepository(db.session_factory).get('source',JobState.FINAL_RENDERING,'final')==before
    assert (root/'source/final.mp4').read_bytes()==b'original selected final'


def test_failed_quality_or_changed_video_is_refused(context,ready):
    db,_,_,_,save,*_=context
    first,_,video=ready
    video.write_bytes(b'changed')
    with pytest.raises(ClipEditConflict,match='video changed'):choose(context,ready)
    video.write_bytes(b'ready edited video')
    with db.session_factory.begin() as session:
        item=session.scalar(select(ArtifactRecord).where(ArtifactRecord.job_id==first['id'],ArtifactRecord.name=='quality_report'))
        path=Path(item.path);report=json.loads(path.read_text());report['passed']=False
        path.write_text(json.dumps(report));item.checksum_sha256=hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ClipEditConflict,match='quality'):choose(context,ready)


def test_claimed_parent_and_pending_edit_block_selection(context,ready):
    db,*_=context
    with db.session_factory.begin() as session:
        session.get(PipelineJobRecord,'source').claim_owner='worker'
    with pytest.raises(ClipEditConflict,match='unclaimed'):choose(context,ready)
    with db.session_factory.begin() as session:
        session.get(PipelineJobRecord,'source').claim_owner=None
        session.scalar(select(ClipEditAdmissionRecord)).active_revision_id='other-revision'
    with pytest.raises(ClipEditConflict,match='pending'):choose(context,ready)


def test_selection_rolls_back_if_artifact_registration_fails(context,ready,monkeypatch):
    db,_,_,root,*_=context
    before=ArtifactRepository(db.session_factory).get('source',JobState.FINAL_RENDERING,'final')
    original=ArtifactRepository.save
    def fail(self,artifact,**kwargs):
        if artifact.name=='quality_report':raise RuntimeError('registration failure')
        return original(self,artifact,**kwargs)
    monkeypatch.setattr(ArtifactRepository,'save',fail)
    with pytest.raises(RuntimeError):choose(context,ready)
    assert ArtifactRepository(db.session_factory).get('source',JobState.FINAL_RENDERING,'final')==before
    assert (root/'source/final.mp4').read_bytes()==b'original selected final'


def test_same_bytes_still_require_a_new_selection_bound_review(context,ready):
    from datetime import timedelta
    from types import SimpleNamespace
    from tubeforge.pipeline.clip_review import ClipReviewService,ClipRights,reviewed_clip_disclosure
    from test_clip_edit_admission import edit
    db,service,_,root,_,_,_,now=context
    first=choose(context,ready)
    repo=ArtifactRepository(db.session_factory)
    def thumbnail():
        final=repo.get('source',JobState.FINAL_RENDERING,'final')
        folder=Path(final.path).parent/'publishing';folder.mkdir()
        image=folder/'thumb.jpg';image.write_bytes(b'same reviewed jpeg')
        (folder/'thumbnail.json').write_text(json.dumps({'file':image.name,'sha256':hashlib.sha256(image.read_bytes()).hexdigest()}))
    thumbnail()
    rights=ClipRights(basis='owned',evidence='Generated fixture owned by test harness',attribution='',platform_disclosure_required=False)
    reviews=ClipReviewService(db.session_factory,root)
    before=reviews.preview('source',rights)
    reviews.approve('source',rights,before['reviewed_identity'],'operator')
    with db.session_factory() as session:
        disclosure=reviewed_clip_disclosure(session,SimpleNamespace(source_job_id='source',sha256=ready[1]),root)
    assert disclosure['selection']=={'selection_id':first['selection_id'],'revision_id':first['revision_id']}
    now[0]+=timedelta(seconds=61)
    second_request=service.admit('source','clip_001',expected_base_checksum=ready[1],base_revision_id=ready[0]['id'],
        edit=edit().model_copy(update={'hook_title':'Another fixture edit'}),actor='operator')
    second=make_ready(context,second_request)
    selected=choose(context,second,expected_base_checksum=ready[1],base_revision_id=ready[0]['id'],expected_selection_id=first['selection_id'])
    assert selected['selection_id']!=first['selection_id'] and second[1]==ready[1]
    with pytest.raises(OSError):reviews.preview('source',rights)
    thumbnail()
    after=reviews.preview('source',rights)
    assert after['evidence']['thumbnail_checksum']==before['evidence']['thumbnail_checksum']
    assert after['evidence']['final_checksum']==before['evidence']['final_checksum']
    assert after['reviewed_identity']!=before['reviewed_identity']
    with db.session_factory() as session,pytest.raises(ValueError,match='does not match'):
        reviewed_clip_disclosure(session,SimpleNamespace(source_job_id='source',sha256=second[1]),root)


def test_submitted_delivery_blocks_selection(context,ready):
    from tubeforge.db.models import PublishingAssetRecord,PublishJobRecord
    db,_,_,_,_,_,_,now=context
    with db.session_factory.begin() as session:
        session.add(PublishingAssetRecord(id='asset',sha256='a'*64,staged_path='test-fixture',source_job_id='source',
            size_bytes=1,duration_seconds=20,width=1080,height=1920,state='ready',created_at=now[0]))
        session.add(PublishJobRecord(id='post',asset_id='asset',source='manual',edition=0,state='queued',
            metadata_json='{}',created_at=now[0],updated_at=now[0]))
    with pytest.raises(ClipEditConflict,match='submitted delivery'):choose(context,ready)


def test_two_concurrent_ready_revisions_cannot_overwrite_a_selection(context,ready):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta
    from threading import Barrier
    from test_clip_edit_admission import edit
    db,service,_,root,_,_,_,now=context
    now[0]+=timedelta(seconds=61)
    second=make_ready(context,admit(context,edit(11,31)),b'another ready video')
    barrier=Barrier(2)
    def choose_one(candidate):
        barrier.wait(timeout=10)
        try:return choose(context,candidate)
        except ClipEditConflict as error:return error
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(choose_one,[ready,second]))
    assert sum(isinstance(value,dict) for value in results)==1
    assert sum(isinstance(value,ClipEditConflict) for value in results)==1


def test_each_selection_regenerates_thumbnail_even_for_identical_video_and_title(context,ready,monkeypatch):
    from datetime import timedelta
    from test_clip_edit_admission import edit
    from tubeforge.core.config import PublicationPreparationConfig
    from tubeforge.db.repositories import JobRepository
    from tubeforge.pipeline.orchestrator import PipelineOrchestrator
    db,service,_,root,_,_,_,now=context
    first=choose(context,ready)
    pipeline=object.__new__(PipelineOrchestrator)
    pipeline.artifact_root=root
    pipeline.artifacts=ArtifactRepository(db.session_factory)
    pipeline.publication_config=PublicationPreparationConfig()
    monkeypatch.setattr(pipeline,'_ensure_ownership',lambda **kwargs:None)
    monkeypatch.setattr(pipeline,'_publication_package',lambda *args,**kwargs:{})
    rendered=[]
    def render(path,**kwargs):
        rendered.append(kwargs['thumbnail_identity']);path.write_bytes(kwargs['thumbnail_identity'].encode())
    monkeypatch.setattr('tubeforge.pipeline.orchestrator.render_thumbnail',render)
    monkeypatch.setattr('tubeforge.pipeline.orchestrator.validate_thumbnail',lambda *args:{})
    job=JobRepository(db.session_factory).get('source')
    pipeline._source_clip_publication_checkpoints(job,None)
    original=pipeline.artifacts.get('source',JobState.PUBLICATION_PREPARING,'thumbnail')
    pipeline._source_clip_publication_checkpoints(job,None)
    assert len(rendered)==1
    now[0]+=timedelta(seconds=61)
    request=service.admit('source','clip_001',expected_base_checksum=ready[1],base_revision_id=ready[0]['id'],
        edit=edit().model_copy(update={'caption_template':'minimal'}),actor='operator')
    second=make_ready(context,request)
    choose(context,second,expected_base_checksum=ready[1],base_revision_id=ready[0]['id'],expected_selection_id=first['selection_id'])
    pipeline._source_clip_publication_checkpoints(job,None)
    current=pipeline.artifacts.get('source',JobState.PUBLICATION_PREPARING,'thumbnail')
    assert len(rendered)==2 and rendered[0]!=rendered[1]
    assert current.path!=original.path and Path(original.path).is_file()
    metadata=pipeline._required_json('source',JobState.PUBLICATION_PREPARING,'metadata')
    assert metadata['provenance']['candidate']['source_ranges']==[[10.0,30.0]]
    assert metadata['provenance']['selection_id']


def test_passing_provisional_quality_cannot_be_selected_as_a_final(context,ready):
    db,_,_,_,*_=context
    repo=ArtifactRepository(db.session_factory)
    previous=repo.get(ready[0]['id'],JobState.FINAL_READY,'quality_report')
    path=Path(previous.path)
    data=json.loads(path.read_text());data.update(profile='source-clip-preview-v1',publishable=False)
    path.write_text(json.dumps(data))
    repo.save(Artifact(ready[0]['id'],JobState.FINAL_READY,'quality_report',str(path),
                       hashlib.sha256(path.read_bytes()).hexdigest(),{}))
    with pytest.raises(ValueError,match='quality|QA|checks'):choose(context,ready)
