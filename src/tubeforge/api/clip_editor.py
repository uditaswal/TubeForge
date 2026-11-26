"""Authenticated edit admission and explicit final selection for saved clips."""
from pathlib import Path

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from tubeforge.core import runtime_settings
from tubeforge.domain.clip_edits import ClipEdit
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_edits import ClipEditConflict, ClipEditService
from tubeforge.pipeline.clip_review import _document
from tubeforge.pipeline.clip_selection import select_revision


class EditRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_base_checksum:str=Field(pattern=r'^[0-9a-f]{64}$')
    base_revision_id:str|None=Field(default=None,pattern=r'^[0-9a-f]{32}$')
    edit:ClipEdit


class SelectionRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_base_checksum:str=Field(pattern=r'^[0-9a-f]{64}$')
    base_revision_id:str|None=Field(default=None,pattern=r'^[0-9a-f]{32}$')
    expected_selection_id:str|None=Field(default=None,pattern=r'^[0-9a-f]{32}$')
    expected_revision_checksum:str=Field(pattern=r'^[0-9a-f]{64}$')


def register_clip_editor(app,runtime):
    root=app.state.settings.pipeline.voice.artifact_root
    def service():return ClipEditService(runtime.database.session_factory,root)
    def actor(request):
        login=runtime.auth.session(request.cookies.get('tubeforge_session'))
        if login is None:raise HTTPException(403,'Sign in to edit this clip')
        return login.user_id
    def invoke(operation):
        try:return operation()
        except (ValueError,OSError,KeyError,TypeError) as error:
            headers={}
            if isinstance(error,ClipEditConflict) and error.retry_after_seconds:
                headers['Retry-After']=str(error.retry_after_seconds)
            raise HTTPException(409,str(error),headers=headers) from error
    from tubeforge.api.clip_gameplay import register_gameplay_routes
    register_gameplay_routes(app,runtime,service,actor)
    @app.post('/api/clip-jobs/{job_id}/clips/{name}/editor',tags=['clips'])
    def open_editor(job_id:str,name:str,request:Request):
        owner=actor(request)
        data=invoke(lambda:service().editor_state(job_id,name,actor=owner))
        values=runtime_settings.shared()
        public={key:data[key] for key in ('clip_id','anchor_ranges_us','base_checksum','base_revision_id','initial_edit','captions')}
        window=data['plan'].get('source_window') or [0,data['metadata']['duration_seconds']]
        return {**public,'source_window_us':[round(float(t)*1_000_000) for t in window],
                'status':invoke(lambda:service().revision_status(job_id,name)),
                'minimum_seconds':max(values.value('clips.edit_min_seconds',3),values.value('clips.qa_min_seconds',3)),
                'maximum_seconds':values.value('clips.edit_max_seconds',180)}
    @app.get('/api/clip-jobs/{job_id}/clips/{name}/revisions',tags=['clips'])
    def revisions(job_id:str,name:str,request:Request):
        actor(request)
        return invoke(lambda:service().revision_status(job_id,name))
    @app.get('/api/clip-jobs/{job_id}/clips/{name}/words',tags=['clips'])
    def saved_words(job_id:str,name:str,start_us:int,end_us:int,request:Request):
        actor(request)
        if not 0<=start_us<end_us or end_us-start_us>180_000_000:
            raise HTTPException(422,'Load words for a source range of at most 180 seconds')
        def read():
            service().revision_status(job_id,name)
            metadata=runtime.artifacts.get(job_id,JobState.SOURCE_INSPECTING,'source_metadata')
            info=_document(metadata,Path(root))
            plan_artifact=runtime.artifacts.get(job_id,JobState.SOURCE_ACQUIRING,'clip_plan')
            plan=_document(plan_artifact,Path(root))
            transcript=runtime.orchestrator.clip_runner.revision_transcript(Path(root)/job_id/'clip-work',plan,str(info['id']))
            return {'words':[{'text':str(w.get('text','')).strip(),'start_us':round(float(w['start'])*1000),
                              'end_us':round(float(w['end'])*1000)} for w in transcript.get('words',[])
                             if float(w['end'])*1000>=start_us and float(w['start'])*1000<=end_us]}
        return invoke(read)
    @app.post('/api/clip-jobs/{job_id}/clips/{name}/revisions',status_code=201,tags=['clips'])
    def submit_edit(job_id:str,name:str,body:EditRequest,request:Request):
        owner=actor(request)
        if body.edit.framing not in {'auto','center','gameplay'}:raise HTTPException(422,'Choose automatic, center or gameplay framing')
        if not app.state.settings.pipeline.source_clips.enabled:raise HTTPException(409,'Clipping is disabled')
        adapts=body.edit.caption_language=='romanized' or (body.edit.caption_language=='english' and body.edit.caption_source_language!='en')
        if adapts and not app.state.settings.pipeline.claude.enabled:raise HTTPException(409,'Romanized and translated captions need the Claude runner, which is not enabled')
        return invoke(lambda:service().admit(job_id,name,expected_base_checksum=body.expected_base_checksum,
            base_revision_id=body.base_revision_id,edit=body.edit,actor=owner))
    @app.post('/api/clip-jobs/{job_id}/clips/{name}/revisions/{revision_id}/select',tags=['clips'])
    def select_edit(job_id:str,name:str,revision_id:str,body:SelectionRequest,request:Request):
        owner=actor(request)
        return invoke(lambda:select_revision(service(),job_id,name,revision_id,actor=owner,**body.model_dump()))
