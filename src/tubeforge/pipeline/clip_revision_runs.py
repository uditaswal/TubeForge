"""Execute an admitted edit using the ordinary pipeline job and worker lease."""
import os
from pathlib import Path

from tubeforge.core import runtime_settings
from tubeforge.core.errors import ProviderValidationError, RetryableProviderError
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_edits import ClipEditConflict, ClipEditService


def run_stage(runner, job, worker_id, clock, cancelled):
    if job.id != job.request.clip_revision_id:
        raise ProviderValidationError('revision job does not match its admission')
    if not runner.source_clips.enabled:
        raise ProviderValidationError('source clipping is disabled by local configuration')
    service=ClipEditService(runner.jobs._session_factory,runner.artifact_root,clock=clock)
    try:
        inputs=service.execution(job.request.clip_revision_id,worker_id,
                                 render_start=job.state is JobState.CLIP_RENDERING)
    except ClipEditConflict as error:
        if error.retry_after_seconds:
            raise RetryableProviderError(str(error)) from error
        raise ProviderValidationError(str(error)) from error
    except ValueError as error:
        raise ProviderValidationError(str(error)) from error
    edit=inputs['edit']
    ranges=[(item['start_us']/1_000_000,item['end_us']/1_000_000) for item in edit['ranges']]
    segment={'start_time':f'{min(a for a,b in ranges):.6f}',
             'end_time':f'{max(b for a,b in ranges):.6f}',
             'source_ranges':[list(pair) for pair in ranges], 'exact_edit':True,
             'hook_title':edit['hook_title'],'framing':edit['framing'],
             **({'framing_spec':edit['framing_spec']} if edit.get('framing_spec') is not None else {})}
    work=runner._artifact_path(job.id,'clip-work')
    if job.state is JobState.TOPIC_CREATED:
        runner._transition(job,JobState.SOURCE_INSPECTING)
    elif job.state is JobState.SOURCE_INSPECTING:
        runner._checkpoint_json(job.id,job.state,'source_metadata',inputs['metadata'])
        runner._transition(job,JobState.SOURCE_ACQUIRING)
    elif job.state is JobState.SOURCE_ACQUIRING:
        maximum=runtime_settings.shared().value('clips.edit_max_seconds',180)
        params={**inputs['plan'],'clip_count':1,'captions':edit['captions'],
                'caption_template':edit['caption_template'],'max_clip_seconds':maximum}
        runner._checkpoint_json(job.id,job.state,'clip_plan',params)
        runner._checkpoint_json(job.id,job.state,'revision_inputs',inputs)
        runner._transition(job,JobState.SOURCE_ANALYZING)
    elif job.state is JobState.SOURCE_ANALYZING:
        analysis=runner._load_json_artifact(job.id,job.state,'revision_analysis')
        if analysis is None:
            if edit['framing'] not in {'auto','center','gameplay'}:
                raise ProviderValidationError('this revision framing is not supported by the worker')
            parent_work=runner._artifact_path(inputs['job_id'],'clip-work')
            words=runner.clip_runner.revision_transcript(parent_work,inputs['plan'],str(inputs['metadata']['id']))
            params=runner._required_json(job.id,JobState.SOURCE_ACQUIRING,'clip_plan')
            analysis=runner._clip_call(
                lambda jid,wd,p,c:runner.clip_runner.prepare_revision(jid,wd,p,
                    source_id=str(inputs['metadata']['id']),segment=segment,transcript_data=words,
                    source_duration=inputs['metadata']['duration_seconds'],cancelled=c),job,cancelled)
            runner._checkpoint_json(job.id,job.state,'revision_analysis',analysis)
        runner._transition(job,JobState.CLIP_RENDERING)
    elif job.state is JobState.CLIP_RENDERING:
        name='clip_revision_'+job.request.clip_revision_id
        artifact=runner.artifacts.get(job.id,job.state,name)
        if artifact is not None:
            if runner._valid_artifact(job.id,job.state,name) is None:
                raise ProviderValidationError('stored revision video changed')
        else:
            analysis=runner._required_json(job.id,JobState.SOURCE_ANALYZING,'revision_analysis')
            clips=runner._clip_call(
                lambda jid,wd,p,c:runner.clip_runner.render_revision(jid,wd,p,analysis,
                    clip_identity=inputs['clip_id'],base_checksum=inputs['base_checksum'],
                    segment=segment,cancelled=c),job,cancelled)
            if len(clips)!=1:
                raise ProviderValidationError('revision must produce exactly one video')
            artifact=runner._save_file(job.id,job.state,name,Path(clips[0]['path']),
                {'revision_id':job.request.clip_revision_id,'clip_id':inputs['clip_id'],
                 'base_checksum':inputs['base_checksum']})
        # Final is a preview alias in this separate worker job. The source job's
        # final.mp4 and registered final remain unchanged until explicit selection.
        preview=runner._artifact_path(job.id,'final.mp4')
        runner._ensure_ownership(force=True)
        if not preview.exists():
            os.link(artifact.path,preview)
        elif runner._checksum(preview)!=artifact.checksum_sha256:
            raise ProviderValidationError('revision preview alias changed')
        runner._save_file(job.id,JobState.FINAL_RENDERING,'final',Path(artifact.path),artifact.provenance)
        runner._replace_json(job.id,JobState.CLIP_RENDERING,'clip_manifest',{'clips':[
            {'name':name,'path':artifact.path,'checksum_sha256':artifact.checksum_sha256,
             'candidate':segment,**inputs['anchor']} ]})
        runner._replace_json(job.id,JobState.FINAL_RENDERING,'final_manifest',{
            'render_identity':artifact.checksum_sha256,'revision_id':job.request.clip_revision_id,
            'clip_id':inputs['clip_id'],'source_clip':True,'primary_clip':name})
        runner._quality_gate(job,cancelled)
        runner._transition(job,JobState.FINAL_READY)
    elif job.state is not JobState.FINAL_READY:
        raise ProviderValidationError('revision jobs cannot enter publication stages')
