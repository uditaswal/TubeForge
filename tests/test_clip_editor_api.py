"""Signed-in edit admission, saved words, ready preview and explicit selection."""
import hashlib,json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from test_clips_api import _client,_login,_finished_clip_job
from tubeforge.db.models import ClipRevisionRecord,ClipEditAdmissionRecord,PipelineJobRecord
from tubeforge.db.repositories import Artifact
from tubeforge.domain.states import JobState


def test_editor_api_uses_session_actor_and_requires_selection_before_review(tmp_path):
    app=_client(tmp_path)
    with TestClient(app) as client:
        assert client.post('/api/clip-jobs/no-job/clips/clip_001/editor',json={}).status_code in {401,403}
        _login(app,client)
        runtime=app.state.runtime
        (tmp_path/'artifacts').mkdir(exist_ok=True)
        source=_finished_clip_job(client,tmp_path/'artifacts',count=1);job_id=source['id'];original=source['entries'][0]
        runtime.artifacts.save(Artifact(job_id,JobState.FINAL_RENDERING,'final',original['path'],original['checksum_sha256'],{}))
        folder=Path(original['path']).parent
        def document(jid,stage,name,value):
            path=folder/(jid+'-'+name+'.json');path.write_text(json.dumps(value))
            runtime.artifacts.save(Artifact(jid,stage,name,str(path),hashlib.sha256(path.read_bytes()).hexdigest(),{}))
        document(job_id,JobState.SOURCE_ACQUIRING,'clip_plan',{'source_window':[0,600]})
        class Saved:
            def revision_transcript(self,*args):return {'words':[{'text':'word','start':12000,'end':12500}]}
        runtime.orchestrator.clip_runner=Saved()
        base=f'/api/clip-jobs/{job_id}/clips/clip_001'
        from tubeforge.db.clip_presets import ClipJobPresetRecord
        with runtime.database.session_factory.begin() as session:
            frozen = session.get(ClipJobPresetRecord, job_id)
            snapshot = json.loads(frozen.snapshot_json)
            snapshot['editor_defaults'] = {'caption_template': 'neon', 'caption_language': 'romanized',
                                           'caption_source_language': 'hi', 'framing': 'gameplay'}
            frozen.snapshot_json = json.dumps(snapshot)
        opened=client.post(base+'/editor',json={});assert opened.status_code==200,opened.text
        state=opened.json();assert state['base_checksum']==original['checksum_sha256']
        assert 'plan' not in state and 'metadata' not in state
        assert state['initial_edit']['caption_template'] == 'neon'
        assert state['initial_edit']['caption_source_language'] == 'hi'
        assert state['initial_edit']['framing_spec'] == {}
        assert state['initial_edit']['ranges']

        words=client.get(base+'/words?start_us=10000000&end_us=30000000').json()['words']
        assert words==[{'text':'word','start_us':12000000,'end_us':12500000}]
        packet={'expected_base_checksum':state['base_checksum'],'base_revision_id':None,
                'edit':{'ranges':[{'start_us':12000000,'end_us':28000000}],
                        'hook_title':'New hook','captions':True,'caption_template':'minimal','framing':'center'}}
        assert client.post(base+'/revisions',json={**packet,'actor':'forged'}).status_code==422
        response=client.post(base+'/revisions',json=packet);assert response.status_code==201,response.text
        revision_id=response.json()['id']
        assert client.post(base+'/revisions',json=packet).json()['id']==revision_id
        with runtime.database.session_factory() as session:
            assert session.get(ClipRevisionRecord,revision_id).actor==runtime.auth.session(client.cookies['tubeforge_session']).user_id
        preview=folder/'edited.mp4';preview.write_bytes(b'edited fake video')
        checksum=hashlib.sha256(preview.read_bytes()).hexdigest()
        selection={'expected_base_checksum':state['base_checksum'],'base_revision_id':None,
                   'expected_selection_id':None,'expected_revision_checksum':checksum}
        url=base+'/revisions/'+revision_id+'/select'
        assert client.post(url,json=selection).status_code==409
        runtime.artifacts.save(Artifact(revision_id,JobState.CLIP_RENDERING,'clip_revision_'+revision_id,str(preview),checksum,{}))
        document(revision_id,JobState.FINAL_READY,'quality_report',{'profile':'source-clip-v1','passed':True,'final_checksum_sha256':checksum})
        with runtime.database.session_factory.begin() as session:
            session.get(ClipRevisionRecord,revision_id).state='ready'
            session.get(PipelineJobRecord,revision_id).state=JobState.FINAL_READY.value
            session.scalar(select(ClipEditAdmissionRecord)).active_revision_id=None
        status=client.get(base+'/revisions').json()
        assert status['revisions'][0]['state']=='ready'
        assert client.get(status['revisions'][0]['video_url']).content==b'edited fake video'
        selected=client.post(url,json=selection);assert selected.status_code==200,selected.text
        assert selected.json()['review_required']
        reopened = client.post(base+'/editor', json={}).json()['initial_edit']
        assert reopened['caption_template'] == 'minimal' and reopened['framing'] == 'center'
        assert reopened.get('caption_language', 'original') == 'original'

        assert client.post(url,json=selection).json()['repeated']
        assert Path(original['path']).read_bytes()==b'clip-bytes-1'
        current=runtime.artifacts.get(job_id,JobState.FINAL_RENDERING,'final')
        assert Path(current.path).read_bytes()==b'edited fake video'
        assert not (Path(current.path).parent/'publishing/thumbnail.json').exists()
        assert client.get(f'/api/publishing/jobs/{job_id}/suggestion').status_code==409
        client.headers.pop('x-csrf-token')
        assert client.post(base+'/revisions',json=packet).status_code==403
