"""Explicitly select a ready revision, keeping the original final immutable."""
from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from tubeforge.db.models import ArtifactRecord, ClipRevisionRecord, PipelineJobRecord, PublishJobRecord, PublishingAssetRecord, JobEventRecord
from tubeforge.db.repositories import Artifact, ArtifactRepository
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_edits import ClipEditConflict
from tubeforge.pipeline.clip_review import _document, _hash_file


def select_revision(service,job_id,name,revision_id,*,expected_base_checksum,base_revision_id,
                    expected_selection_id,expected_revision_checksum,actor):
    service._actor(actor)
    with service._transaction() as session:
        job=session.scalar(select(PipelineJobRecord).where(PipelineJobRecord.id==job_id).with_for_update())
        if job is None:
            raise ValueError('clip job is missing')
        def artifact(jid,stage,key):
            return session.scalar(select(ArtifactRecord).where(ArtifactRecord.job_id==jid,
                ArtifactRecord.stage==stage.value,ArtifactRecord.name==key))
        current_final=artifact(job_id,JobState.FINAL_RENDERING,'final')
        current_manifest=artifact(job_id,JobState.FINAL_RENDERING,'final_manifest')
        current=_document(current_manifest,service.root) if current_manifest else {}
        if current.get('selected_revision_id')==revision_id:
            if (current_final is None or current_final.checksum_sha256!=expected_revision_checksum
                    or _hash_file(Path(current_final.path),service.root)!=expected_revision_checksum):
                raise ClipEditConflict('selected revision changed')
            return {'revision_id':revision_id,'selection_id':current['selection_id'],'repeated':True}
        anchor,digest,head,_,_=service._adopt(session,job_id,name,actor=actor)
        if (head.base_checksum!=expected_base_checksum or head.base_revision_id!=base_revision_id
                or current.get('selection_id')!=expected_selection_id):
            raise ClipEditConflict('clip selection changed; reload the current final')
        admission=service._admission(session,anchor['clip_id'])
        if admission.active_revision_id:
            raise ClipEditConflict('wait for the pending revision before selecting',revision_id=admission.active_revision_id)
        busy=session.scalar(select(PublishJobRecord.id).join(PublishingAssetRecord,
            PublishingAssetRecord.id==PublishJobRecord.asset_id).where(
                PublishingAssetRecord.source_job_id==job_id,
                PublishJobRecord.state.not_in({'draft','published','cancelled','missed'})).limit(1))
        if busy is not None:
            raise ClipEditConflict('a submitted delivery must finish or be cancelled before changing the final')
        record=session.get(ClipRevisionRecord,revision_id)
        child=session.get(PipelineJobRecord,revision_id)
        if (record is None or record.job_id!=job_id or record.clip_name!=name
                or record.clip_id!=anchor['clip_id'] or record.source_identity_checksum!=digest
                or record.state!='ready' or child is None or child.state!=JobState.FINAL_READY.value
                or child.claim_owner is not None):
            raise ClipEditConflict('this revision is not ready for selection')
        revision=artifact(revision_id,JobState.CLIP_RENDERING,'clip_revision_'+revision_id)
        if (revision is None or revision.checksum_sha256!=expected_revision_checksum
                or _hash_file(Path(revision.path),service.root)!=expected_revision_checksum):
            raise ClipEditConflict('revision video changed')
        report=_document(artifact(revision_id,JobState.FINAL_READY,'quality_report'),service.root)
        if (report.get('profile')!='source-clip-v1' or report.get('passed') is not True
                or report.get('final_checksum_sha256')!=expected_revision_checksum):
            raise ClipEditConflict('revision needs current passing clip quality checks')
        if current_final is None or _hash_file(Path(current_final.path),service.root)!=current_final.checksum_sha256:
            raise ClipEditConflict('current final changed')
        previous_checksum=current_final.checksum_sha256
        selection_id=uuid4().hex
        folder=service.root/job_id/'clip-selections'/selection_id
        if not folder.resolve().is_relative_to(service.root.resolve()):
            raise ValueError('selection folder is outside the artifact root')
        folder.mkdir(parents=True,exist_ok=False)
        video=folder/'video.mp4'
        os.link(revision.path,video)  # The selected final survives revision-job retention.
        for directory in (folder,folder.parent,folder.parent.parent):
            descriptor=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        edit=json.loads(record.edit_json)
        ranges=[[r['start_us']/1_000_000,r['end_us']/1_000_000] for r in edit['ranges']]
        candidate={'start_time':str(min(a for a,b in ranges)),'end_time':str(max(b for a,b in ranges)),
                   'duration':sum(b-a for a,b in ranges),'source_ranges':ranges,'hook_title':edit['hook_title']}
        manifest={'source_clip':True,'primary_clip':name,'clip_id':anchor['clip_id'],
                  'render_identity':selection_id,'selection_id':selection_id,'selected_revision_id':revision_id,
                  'selected_candidate':candidate,'previous_selection_id':current.get('selection_id')}
        repo=ArtifactRepository(service.sessions)
        repo.save(Artifact(job_id,JobState.FINAL_RENDERING,'final',str(video),expected_revision_checksum,
            {'selection_id':selection_id,'revision_id':revision_id,'clip_id':anchor['clip_id']}),transaction=session)
        repo.save(Artifact(job_id,JobState.CLIP_RENDERING,'clip_revision_'+revision_id,str(video),
            expected_revision_checksum,{'selection_id':selection_id,'revision_id':revision_id}),transaction=session)
        for stage,key,value in ((JobState.FINAL_RENDERING,'final_manifest',manifest),
                                (JobState.FINAL_READY,'quality_report',report)):
            path,checksum=service._persist_document(job_id,value)
            repo.save(Artifact(job_id,stage,key,str(path),checksum,{'selection_id':selection_id}),transaction=session)
        head.base_checksum,head.base_revision_id,head.updated_at=expected_revision_checksum,revision_id,service.clock()
        job.state,job.resume_state,job.failure_message=JobState.FINAL_READY.value,None,None
        job.next_retry_at=None
        job.updated_at=service.clock()
        session.add(JobEventRecord(job_id=job_id,event_type='clip_revision_selected',created_at=service.clock(),
            details_json=json.dumps({'actor':actor,'clip_id':anchor['clip_id'],'revision_id':revision_id,
                                     'selection_id':selection_id,'previous_checksum':previous_checksum})))
        return {'revision_id':revision_id,'selection_id':selection_id,'repeated':False,
                'state':JobState.FINAL_READY.value,'review_required':True}
