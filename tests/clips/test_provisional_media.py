"""Provisional media stays separate, immutable and reusable across analysis resumes."""
import json
from pathlib import Path
import time
from unittest.mock import AsyncMock

import pytest

from tubeforge.clips import revision_source
from tubeforge.clips.config import get_config
from tubeforge.clips.engine import ClipEngine, ClipRequest, FileClipStore
from tubeforge.clips.provisional_media import render_preview, read_preview, media_path
from tubeforge.clips.services.video_service import VideoService
from tubeforge.clips import runner_model
from test_ai_windowed_selection import _transcript, _segment


@pytest.fixture
def inputs(tmp_path):
    request = ClipRequest('https://www.youtube.com/watch?v=abcdefghijk', tmp_path/'work', clip_count=5, early_previews=True)
    source = {'source_id':'abcdefghijk', 'duration':1800, 'transcript':_transcript(1800),
              'transcript_data':{'words':[{'text':f'word{i}', 'start':(30+i)*1000, 'end':(30+i+.5)*1000} for i in range(30)]}}
    raw = {'most_relevant_segments':[_segment('00:30','01:00').model_dump(mode='json')], 'summary':'fixture', 'key_topics':[]}
    status = {'contract':'progressive-clips-v1','completed_windows':1,'total_windows':3,
              'analysis_complete':False,'ranking_complete':False,'started_at':time.time(),
              'provisional':True,'completed_window_ranges':[[0,720]],'transcript_coverage':[[30,60]]}
    return request,source,raw,status


async def test_preview_renders_once_and_preserves_the_active_analysis_session(inputs,monkeypatch):
    request,source,raw,status = inputs
    prepared=[];rendered=[]
    def prepare(req,*args,**kwargs):
        prepared.append(req)
        path=req.work_dir/'source.mp4';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'prepared source')
        return path
    async def create(video,segment,index,directory,**kwargs):
        assert kwargs['max_short_side']==360
        rendered.append(segment)
        path=directory/'clip.mp4';path.write_bytes(b'fixture preview bytes')
        return {'path':str(path),'duration':14.5}
    monkeypatch.setattr(revision_source,'prepare',prepare)
    monkeypatch.setattr(VideoService,'create_single_clip',create)
    forbidden=AsyncMock(side_effect=AssertionError('preview must not call a model'))
    engine=ClipEngine(FileClipStore(request.work_dir/'state'),transport=forbidden)
    with engine._session(request):
        config=get_config()
        first=await render_preview(engine,request,raw,status,source)
        assert get_config() is config and runner_model._transport is forbidden
        assert config.max_clips==5
        later={**status,'completed_windows':2,'completed_window_ranges':[[0,720],[600,1320]]}
        second=await render_preview(engine,request,raw,later,source)
        assert get_config() is config and runner_model._transport is forbidden
    assert len(prepared)==len(rendered)==1 and forbidden.await_count==0
    assert first['candidate_id']==second['candidate_id'] and first['checksum_sha256']==second['checksum_sha256']
    assert first['first_playable_seconds']==second['first_playable_seconds']
    assert second['completed_windows']==2 and second['publishable'] is False
    assert second['source_ranges_us']==[[30_000_000,44_500_000]]
    assert rendered[0]['exact_edit'] and rendered[0]['source_ranges']==[[30.0,44.5]]
    assert not (request.work_dir/'final.mp4').exists()
    assert read_preview(request.work_dir)==second
    path=media_path(request.work_dir,second);path.write_bytes(b'x'*path.stat().st_size)
    with pytest.raises(ValueError,match='checksum'):
        await render_preview(engine,request,raw,later,source)
    assert len(rendered)==1


def test_preview_manifest_cannot_point_outside_its_private_directory(tmp_path):
    directory=tmp_path/'provisional';directory.mkdir()
    path=directory/'preview.json'
    path.write_text(json.dumps({'profile':'provisional-clip-v1','provisional':True,'publishable':False,
                                'path':'../final.mp4','size_bytes':1}))
    with pytest.raises(ValueError,match='path'):read_preview(tmp_path)
