"""Read-only host allowance checks and refusal before incomplete clip selection."""
import asyncio
import json
import socket
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tubeforge import host_claude_runner as runner

REAL_CLIP_CALL_LIMIT = runner.clip_call_limit
from tubeforge.claude_budget import ClaudeBudget
from tubeforge.clips import ai, decisions
from tubeforge.clips.config import Config, set_config_override
from tubeforge.clips.runner_model import RunnerBudgetError, RunnerError, set_transport
from tubeforge.providers.content.clip_runner import ClipRunnerTransport
from tubeforge.providers.content.host_runner_protocol import InspectClipBudgetRequest, HostRunnerResponse


@pytest.fixture
def host(tmp_path, monkeypatch):
    budget=ClaudeBudget(tmp_path/'usage.jsonl',max_calls=40,max_usd=8,max_usd_per_call=1.5)
    monkeypatch.setattr(runner,'BUDGET',budget)
    monkeypatch.setattr(runner,'clip_call_limit',lambda:12)
    monkeypatch.setattr(runner,'call_claude',lambda *args,**kwargs:pytest.fail('No live call authorized'))
    yield budget
    set_transport(None)
    set_config_override(None)
    decisions.end()


def through_socket(path,payload,timeout):
    client,server=socket.socketpair()
    try:
        client.sendall(payload)
        runner.serve_connection(server,None)
        return client.recv(65536)
    finally:
        client.close();server.close()


def test_inspection_counts_shared_clip_and_spend_without_charging(host):
    host.record(usd=None,label='clips',calls=5)
    host.record(usd=2,label='cost',calls=0)
    host.record(usd=None,label='script',calls=32)
    before=host.ledger.read_bytes()
    raw=through_socket('',InspectClipBudgetRequest(planned_calls=4).model_dump_json().encode(),1)
    reply=HostRunnerResponse.model_validate_json(raw)
    assert reply.ok
    status=reply.result.package
    assert status['clip_calls_used']==5 and status['shared_calls_used']==37
    assert status['available_calls']==3 and status['remaining_usd']==6
    assert not status['can_start'] and status['reservation'] is False
    assert host.ledger.read_bytes()==before
    host.record(usd=6,label='cost',calls=0)
    assert not runner.inspect_clip_budget(InspectClipBudgetRequest()).package['can_start']


def test_settings_override_reaches_read_only_inspection(host,monkeypatch,tmp_path):
    from tubeforge.core import runtime_settings as rs
    from tubeforge.core.config import AppConfig,DatabaseConfig,Settings
    monkeypatch.setattr(runner,'clip_call_limit',REAL_CLIP_CALL_LIMIT)
    store=rs.RuntimeSettings(tmp_path/'settings.json')
    monkeypatch.setattr(rs,'shared',lambda:store)
    settings=Settings(app=AppConfig(name='t',environment='test'),database=DatabaseConfig(url='sqlite:///:memory:'))
    store.update('clips.claude_calls_per_day',20,'test',settings)
    reply=runner.inspect_clip_budget(InspectClipBudgetRequest(planned_calls=18)).package
    assert reply['clip_call_limit']==20 and reply['can_start']
    assert not host.ledger.exists()


def transcript(minutes):
    return '\n'.join(f'[{start//60:02}:{start%60:02} - {(start+30)//60:02}:{(start+30)%60:02}] A clear spoken thought at {start}.'
                     for start in range(0,minutes*60,30))


def test_175_minute_plan_refuses_before_any_selection_and_sparse_batching_fits(host,monkeypatch,tmp_path):
    config=Config();config.analysis_strategy='full';set_config_override(config)
    agent=SimpleNamespace(run=AsyncMock())
    monkeypatch.setattr(ai,'get_transcript_agent',lambda *args:agent)
    set_transport(ClipRunnerTransport(tmp_path/'fixture.sock',call=through_socket))
    decisions.begin(tmp_path)
    text=transcript(175)
    windows=ai.split_transcript_into_windows(text)
    assert len(windows)==17
    with pytest.raises(RuntimeError,match='plans 18 calls; 12 remain'):
        asyncio.run(ai.get_most_relevant_parts_by_transcript(text))
    agent.run.assert_not_awaited()
    assert not host.ledger.exists()
    forecast=decisions.read(tmp_path)[0]
    assert forecast['facts']['planned_calls']==18 and forecast['facts']['windows']==17
    # A deterministic sparse transcript covers far apart source moments; packing does not drop its lines.
    sparse='\n'.join([text.splitlines()[0],text.splitlines()[150],text.splitlines()[-1]])
    merged=ai.split_transcript_into_windows(sparse,merge_sparse=True)
    assert len(merged)==1
    assert set(merged[0]['transcript'].splitlines())==set(sparse.splitlines())
    status=asyncio.run(ClipRunnerTransport(tmp_path/'fixture.sock',call=through_socket).inspect_budget(1))
    assert status['can_start'] and status['available_calls']==12


def test_old_runner_fails_closed_without_trying_a_completion(host,tmp_path):
    payloads=[]
    def old(path,payload,timeout):
        payloads.append(json.loads(payload))
        return HostRunnerResponse(ok=False,failure={'code':'invalid_output','message':'unsupported','invocation_started':False}).model_dump_json().encode()
    transport=ClipRunnerTransport(tmp_path/'old.sock',call=old)
    with pytest.raises(RunnerError,match='matching runner and restart'):
        asyncio.run(transport.inspect_budget(2))
    assert [p['operation'] for p in payloads]==['InspectClipBudgetV1']
    assert not host.ledger.exists()


def test_quota_refused_window_cannot_be_hidden_by_a_successful_window(host):
    analysis=ai.TranscriptAnalysis(most_relevant_segments=[],summary='partial',key_topics=[])
    async def run(prompt):
        if 'second window' in prompt:raise RunnerBudgetError('quota_exhausted: another job used the remaining calls')
        return SimpleNamespace(output=analysis)
    agent=SimpleNamespace(run=AsyncMock(side_effect=run))
    windows=[{'start':0,'end':720,'transcript':'first window'},
             {'start':600,'end':1320,'transcript':'second window'}]
    with pytest.raises(RunnerBudgetError,match='quota_exhausted'):
        asyncio.run(ai._analyze_transcript_windows(agent,windows,None))


def test_rerank_quota_refusal_is_not_a_successful_first_pass_order(host,monkeypatch):
    agent=SimpleNamespace(run=AsyncMock(side_effect=RunnerBudgetError('quota_exhausted')))
    monkeypatch.setattr(ai,'get_rerank_agent',lambda:agent)
    with pytest.raises(RunnerBudgetError,match='quota_exhausted'):
        asyncio.run(ai.rerank_candidates([ai.TranscriptSegment(start_time='00:00',end_time='00:30',text='A useful thought.'),ai.TranscriptSegment(start_time='01:00',end_time='01:30',text='Another useful thought.')]))


def test_windows_waiting_for_concurrency_do_not_call_after_quota_refusal(host):
    agent=SimpleNamespace(run=AsyncMock(side_effect=RunnerBudgetError('quota_exhausted')))
    windows=[{'start':i*600,'end':i*600+720,'transcript':f'window {i}'} for i in range(8)]
    with pytest.raises(RunnerBudgetError):
        asyncio.run(ai._analyze_transcript_windows(agent,windows,None))
    assert agent.run.await_count==1


def test_inspection_request_cannot_carry_a_completion_or_unbounded_count():
    with pytest.raises(ValueError):InspectClipBudgetRequest(planned_calls=1001)
    with pytest.raises(ValueError):InspectClipBudgetRequest(prompt='do paid work')
