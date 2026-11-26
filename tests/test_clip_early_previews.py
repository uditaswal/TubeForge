"""Settings are frozen into the worker request; provisional media never becomes a final."""
import hashlib
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from tubeforge.core import runtime_settings as rs
from tubeforge.core.config import Settings,SourceClipConfig,AppConfig,DatabaseConfig
from tubeforge.domain.contracts import ContentRequest,SourceReference
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_runs import EngineClipRunner
from tubeforge.pipeline.orchestrator import PipelineOrchestrator
from tubeforge.pipeline.publishing_assets import PublishingAssetRegistry
from test_clips_api import _client,_login


def test_early_preview_setting_reaches_and_stays_frozen_in_the_engine_request(tmp_path,monkeypatch):
    store=rs.RuntimeSettings(tmp_path/'settings.json');monkeypatch.setattr(rs,'_shared',store)
    worker=PipelineOrchestrator.__new__(PipelineOrchestrator)
    worker.source_clips=SourceClipConfig();worker.artifact_root=tmp_path/'artifacts'
    worker._clip_limits=lambda:(7200,10**9)
    worker._load_json_artifact=lambda *args:{'duration_seconds':1800}
    worker._clip_window=lambda *args:(None,False)
    worker._accurate_whisper_model=lambda:None
    job=SimpleNamespace(id='job',request=SimpleNamespace(source_url='https://youtube.com/watch?v=abcdefghijk',clip_count=3,
        captions_enabled=True,target_duration_seconds=30,notes=()))
    assert not worker._clip_params(job)['early_previews']
    settings=Settings(app=AppConfig(name='test',environment='test'),database=DatabaseConfig(url=f'sqlite:///{tmp_path/"unused.db"}'))
    store.update('clips.early_previews',True,'operator',settings)
    store.update('clips.early_preview_seconds',6,'operator',settings)
    plan=worker._clip_params(job)
    store.update('clips.early_previews',False,'operator',settings)
    request=EngineClipRunner.request(tmp_path,plan)
    assert request.early_previews is True and request.early_preview_seconds==6


def test_authenticated_preview_is_not_a_final_and_changed_bytes_are_refused(tmp_path):
    app=_client(tmp_path)
    with TestClient(app) as client:
        assert client.get('/api/clip-jobs/early/early-preview').status_code==401
        _login(app,client)
        runtime=app.state.runtime
        runtime.jobs.create('early',ContentRequest(topic='Provisional test',angle='source clip',audience='general',
            language='en',prompt_version='source-clip-v1',
            sources=(SourceReference(source_id='video',url='https://www.youtube.com/watch?v=abcdefghijk',title='Fixture source'),),
            target_duration_seconds=30,production_mode='source_clip',source_url='https://www.youtube.com/watch?v=abcdefghijk'))
        runtime.jobs.update_state('early',JobState.SOURCE_ANALYZING)
        work=tmp_path/'artifacts'/'early'/'clip-work';directory=work/'provisional';directory.mkdir(parents=True)
        video=directory/'clip.mp4';video.write_bytes(b'fixture media')
        digest=hashlib.sha256(video.read_bytes()).hexdigest()
        saved={'profile':'provisional-clip-v1','provisional':True,'publishable':False,'path':'clip.mp4',
               'checksum_sha256':digest,'size_bytes':video.stat().st_size,'candidate_id':'preview-id',
               'source_ranges_us':[[10_000_000,15_000_000]],'duration':5,'completed_windows':1,'total_windows':3,
               'first_playable_seconds':2}
        (directory/'preview.json').write_text(json.dumps(saved))
        job=client.get('/api/clip-jobs/early').json()
        assert job['early_preview']['provisional'] and not job['early_preview']['publishable']
        assert job['clips']==[] and 'media_path' not in job['early_preview']
        response=client.get(job['early_preview']['video_url'])
        assert response.status_code==200 and response.content==b'fixture media'
        assert response.headers['etag']=='"'+digest+'"'
        assert client.get('/api/clip-jobs/early/early-preview?sha256=wrong').status_code==409
        registry=PublishingAssetRegistry(runtime.database.session_factory,runtime.jobs,runtime.artifacts,tmp_path/'artifacts')
        with pytest.raises(ValueError):registry.register_final('early')
        video.write_bytes(b'x'*video.stat().st_size)
        assert client.get('/api/clip-jobs/early/early-preview').status_code==409
        assert client.get('/api/clip-jobs/early').json()['early_preview'] is None


def test_preview_quality_profile_is_distinct_from_delivery(tmp_path,monkeypatch):
    from tubeforge.pipeline import clip_quality as quality
    monkeypatch.setattr(rs,'_shared',rs.RuntimeSettings(tmp_path/'qa-settings.json'))
    path=tmp_path/'preview.mp4';path.write_bytes(b'fixture video')
    probe={'format':{'duration':5},'streams':[
        {'codec_type':'video','width':360,'height':640,'duration':5,'start_time':0,'r_frame_rate':'30/1'},
        {'codec_type':'audio','duration':5,'start_time':0}]}
    monkeypatch.setattr(quality,'_run',lambda command,*args:json.dumps(probe).encode() if command[0]=='ffprobe' else b'')
    monkeypatch.setattr(quality,'analyze',lambda *args,**kwargs:{'input_i':-14.0,'input_tp':-2.0})
    preview=quality.validate(path,**quality.options({'provisional_preview':True,'max_clip_seconds':10}))
    assert preview['passed'] and preview['profile']=='source-clip-preview-v1' and preview['publishable'] is False
    final=quality.validate(path,**quality.options({'max_clip_seconds':10}))
    assert final['profile']=='source-clip-v1' and not final['passed']
    assert any(f['code']=='clip_geometry' and f['severity']=='error' for f in final['findings'])


def test_host_preview_delivery_hook_uses_existing_delivery_without_changing_the_main_progress(tmp_path,monkeypatch):
    from tubeforge.clips.engine import ClipAnalysis
    runner=EngineClipRunner(SourceClipConfig())
    seen=[]
    def deliver(clips,work,cancelled):
        seen.append(work)
        return clips
    class Engine:
        async def analyze(self,request,**kwargs):
            assert request.early_previews
            assert await kwargs['finalize_preview']([{'path':'fixture.mp4'}]) == [{'path':'fixture.mp4'}]
            return ClipAnalysis(video_path='fixture.mp4',segments=[])
    monkeypatch.setattr(runner,'_engine',lambda *args:Engine())
    monkeypatch.setattr(runner,'_delivery_clips',deliver)
    monkeypatch.setattr(runner,'_adopt_earlier_downloads',lambda *args:None)
    runner.analyze('job',tmp_path,{'source_url':'https://youtube.com/watch?v=abcdefghijk','clip_count':3,
                                  'captions':True,'early_previews':True})
    assert seen == [tmp_path/'provisional']
    assert json.loads((tmp_path/'progress.json').read_text())['stage']=='analyze'


def test_clips_page_scripts_parse_with_provisional_refresh(tmp_path):
    import re,shutil,subprocess
    from tubeforge.api.clips_ui import render_clips_html
    node=shutil.which('node')
    if node is None:pytest.skip('Node is unavailable; actual browser validation remains required')
    script='\n'.join(re.findall(r'<script>(.*?)</script>',render_clips_html('reviewer'),re.S))
    done=subprocess.run([node,'--check'],input=script,text=True,capture_output=True,timeout=30)
    assert done.returncode==0,done.stderr
