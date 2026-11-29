"""The pre-download projection shares the selection engine's exact time windows."""
from types import SimpleNamespace

import pytest

from tubeforge.clips import ai
from tubeforge.clips.analysis_windows import duration_forecast
from tubeforge.core import runtime_settings
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_runs import selection_call_forecast
from tests.test_clips_source_part import _orchestrator_with, _Job


def transcript(end, start=0):
    return '\n'.join(f'[{s//60:02}:{s%60:02} - {min(s+1,end)//60:02}:{min(s+1,end)%60:02}] Spoken words.'
                     for s in range(start,end))


@pytest.mark.parametrize('end',[1,900,901,960,1050,1320,175*60])
def test_duration_projection_matches_dense_engine_window_boundaries(end):
    forecast=duration_forecast(end)
    windows=ai.split_transcript_into_windows(transcript(end))
    assert forecast['window_calls_without_packing']==len(windows)
    assert forecast['planned_calls']==len(windows)+int(len(windows)>1)
    assert forecast['allowance_checked'] is False
    assert 'retries' in forecast['excludes']


def test_chosen_source_part_does_not_forecast_the_whole_recording():
    start,end=3900,5700
    forecast=selection_call_forecast(5*3600,[start,end])
    actual=ai.split_transcript_into_windows(transcript(end,start))
    assert forecast['source_range']==[start,end]
    assert forecast['window_calls_without_packing']==len(actual)
    assert forecast['planned_calls']<duration_forecast(5*3600)['planned_calls']


def test_unknown_duration_has_no_invented_call_count():
    assert selection_call_forecast(None)=={'basis':'duration-unavailable','planned_calls':None,'allowance_checked':False}
    assert selection_call_forecast(None,[60,660])['source_range']==[60,660]


@pytest.mark.parametrize('window',[[1,1],[-1,2],[0,float('inf')]])
def test_invalid_forecast_source_ranges_are_refused(window):
    with pytest.raises(ValueError):duration_forecast(None,window)


def test_source_acquisition_checkpoints_the_forecast_before_engine_work(tmp_path,monkeypatch):
    store=runtime_settings.RuntimeSettings(tmp_path/'settings.json')
    monkeypatch.setattr(runtime_settings,'shared',lambda:store)
    pipeline=_orchestrator_with(240);pipeline.artifact_root=tmp_path
    saved={};transitions=[];writes=[]
    def load(job,stage,name):
        if name=='source_metadata':return {'duration_seconds':175*60}
        return saved.get(name)
    def checkpoint(job,stage,name,value):
        assert stage is JobState.SOURCE_ACQUIRING
        saved[name]=value;writes.append(name)
    pipeline._load_json_artifact=load
    pipeline._checkpoint_json=checkpoint
    pipeline._transition=lambda job,state:transitions.append(state)
    def forbidden(*args,**kwargs):pytest.fail('Forecast must not start download, transcript or model work')
    pipeline.clip_runner=SimpleNamespace(analyze=forbidden,render=forbidden)
    job=_Job();job.state=JobState.SOURCE_ACQUIRING
    pipeline._run_stage(job)
    assert saved['clip_plan']['selection_call_forecast']['planned_calls']==18
    assert transitions==[JobState.SOURCE_ANALYZING]
    pipeline._run_stage(job)
    assert writes==['clip_plan']
