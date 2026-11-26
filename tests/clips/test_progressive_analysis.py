"""Offline per-window durability and whole-source ranking for provisional previews."""
import asyncio
import copy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tubeforge.clips import ai
from tubeforge.clips.engine import FileClipStore
from tubeforge.clips.progressive import ProgressiveAnalysis, UnresolvedAnalysis
from tubeforge.clips.runner_model import RunnerBudgetError
from test_ai_windowed_selection import _transcript, _segment, _label


@pytest.fixture
def context(tmp_path):
    path = tmp_path / 'progressive.json'
    def make(on_window=None, save=None, source='source'):
        async def persist(state):
            FileClipStore._write(path, state)
        return ProgressiveAnalysis(json.loads(path.read_text()) if path.exists() else None,
                                   save=save or persist, on_window=on_window, source_identity=source)
    return make, path


PLAN = [{'id': 'window:0', 'bounds': [0, 720], 'prompt_sha256': 'a', 'coverage': [[10, 20]]},
        {'id': 'window:1', 'bounds': [600, 1380], 'prompt_sha256': 'b', 'coverage': [[610, 620]]}]


async def test_completed_window_is_reused_by_a_fresh_context_without_preflight(context):
    make, path = context
    ctx = make(); await ctx.bind(PLAN, {'model': 'fixture'})
    dispatch = AsyncMock(return_value={'answer': [1, 2]})
    await ctx.invoke('window:0', dispatch)
    fresh = make(); await fresh.bind(PLAN, {'model': 'fixture'})
    result = await fresh.invoke('window:0', AsyncMock(side_effect=AssertionError('duplicate call')),
                                preflight=AsyncMock(side_effect=RunnerBudgetError('exhausted')))
    assert result == {'answer': [1, 2]} and dispatch.await_count == 1
    assert fresh.remaining_calls(rerank=True) == 2
    assert fresh.status()['transcript_coverage'] == [[10, 20]]


async def test_crashed_dispatch_blocks_every_new_window_on_resume(context):
    make, path = context
    ctx = make(); await ctx.bind(PLAN, {})
    async def crash(): raise SystemExit('process stopped after launch')
    with pytest.raises(SystemExit): await ctx.invoke('window:0', crash)
    assert json.loads(path.read_text())['calls']['window:0']['state'] == 'unresolved'
    with pytest.raises(UnresolvedAnalysis, match='no automatic paid replay'):
        await make().bind(PLAN, {})


async def test_result_commit_failure_cannot_be_seen_as_completed(context):
    make, path = context
    async def persist(state):
        if any(row['state'] == 'complete' for row in state['calls'].values()):
            raise OSError('result commit failed')
        FileClipStore._write(path, state)
    ctx = make(save=persist); await ctx.bind(PLAN, {})
    with pytest.raises(OSError): await ctx.invoke('window:0', AsyncMock(return_value={'x': 1}))
    assert not ctx.completed('window:0')
    with pytest.raises(UnresolvedAnalysis): await make().bind(PLAN, {})


async def test_budget_refusal_precedes_a_dispatch_claim(context):
    make, path = context
    ctx = make(); await ctx.bind(PLAN, {})
    dispatch = AsyncMock()
    with pytest.raises(RunnerBudgetError):
        await ctx.invoke('window:0', dispatch, preflight=AsyncMock(side_effect=RunnerBudgetError('quota')))
    assert not json.loads(path.read_text())['calls'] and dispatch.await_count == 0
    await ctx.invoke('window:0', AsyncMock(return_value={'x': 1}))
    assert ctx.completed('window:0')


async def test_input_changes_and_corrupted_results_fail_without_dispatch(context):
    make, path = context
    ctx = make(); await ctx.bind(PLAN, {})
    await ctx.invoke('window:0', AsyncMock(return_value={'x': 1}))
    with pytest.raises(UnresolvedAnalysis, match='different source'):
        await make(source='other-source').bind(PLAN, {})
    saved = json.loads(path.read_text()); saved['calls']['window:0']['result']['x'] = 2
    path.write_text(json.dumps(saved))
    fresh = make(); await fresh.bind(PLAN, {})
    with pytest.raises(UnresolvedAnalysis, match='integrity'):
        await fresh.invoke('window:0', AsyncMock(side_effect=AssertionError('duplicate')))


async def test_concurrent_same_window_does_not_dispatch_twice(context):
    make, _ = context
    ctx = make(); await ctx.bind(PLAN, {})
    started, release = asyncio.Event(), asyncio.Event()
    async def first():
        started.set(); await release.wait(); return {'x': 1}
    task = asyncio.create_task(ctx.invoke('window:0', first)); await started.wait()
    try:
        with pytest.raises(UnresolvedAnalysis):
            await ctx.invoke('window:0', AsyncMock(side_effect=AssertionError('duplicate')))
    finally: release.set(); await task


async def test_first_window_is_not_final_and_later_moment_still_wins_on_resume(context, monkeypatch):
    make, path = context
    ready, continue_late = asyncio.Event(), asyncio.Event()
    calls = []
    async def preview(key, raw, status):
        assert json.loads(path.read_text())['calls'][key]['state'] == 'complete'
        if key == 'window:0':
            assert status['completed_windows'] == 1 and not status['analysis_complete']
            ready.set(); continue_late.set()
    async def dispatch(agent, prompt):
        start = 1200 if '[20:00 - 20:10]' in prompt.split('Transcript:')[1].splitlines()[1] else 600 if '[10:00 - 10:10]' in prompt.split('Transcript:')[1].splitlines()[1] else 0
        if start: await continue_late.wait()
        calls.append(start)
        return SimpleNamespace(output=ai.TranscriptAnalysis(most_relevant_segments=[
            _segment(_label(start+30), _label(start+60), total=90 if start==1200 else 60)
        ], summary=f'Window {start}', key_topics=[]))
    monkeypatch.setattr(ai, 'get_transcript_agent', lambda *args: object())
    monkeypatch.setattr(ai, '_run_transcript_analysis', dispatch)
    monkeypatch.setattr(ai, 'inspect_budget', AsyncMock(return_value=None))
    rerank = AsyncMock(side_effect=lambda values, *args, **kwargs: sorted(values, key=ai._segment_rank_key, reverse=True))
    monkeypatch.setattr(ai, 'rerank_candidates', rerank)
    ctx = make(preview)
    result = await asyncio.wait_for(ai.get_most_relevant_parts_by_transcript(_transcript(1800), progressive=ctx), 10)
    assert ready.is_set() and sorted(calls) == [0, 600, 1200]
    assert result.most_relevant_segments[0].start_time == '20:30'
    assert ctx.status()['ranking_complete']
    monkeypatch.setattr(ai, '_run_transcript_analysis', AsyncMock(side_effect=AssertionError('replayed window')))
    rerank.side_effect = AssertionError('replayed ranking')
    monkeypatch.setattr(ai, 'inspect_budget', AsyncMock(side_effect=RunnerBudgetError('exhausted')))
    cached = await ai.get_most_relevant_parts_by_transcript(_transcript(1800), progressive=make())
    assert cached == result and rerank.await_count == 1


async def test_partial_window_failure_never_runs_final_ranking(context, monkeypatch):
    make, _ = context
    async def dispatch(agent, prompt):
        if '[10:00 - 10:10]' in prompt.split('Transcript:')[1].splitlines()[1]:
            raise ValueError('window failed')
        return SimpleNamespace(output=ai.TranscriptAnalysis(most_relevant_segments=[_segment('00:30','01:00')], summary='fixture', key_topics=[]))
    monkeypatch.setattr(ai, 'get_transcript_agent', lambda *args: object())
    monkeypatch.setattr(ai, '_run_transcript_analysis', dispatch)
    monkeypatch.setattr(ai, 'inspect_budget', AsyncMock(return_value=None))
    rank = AsyncMock(side_effect=AssertionError('partial source must not be ranked as complete'))
    monkeypatch.setattr(ai, 'rerank_candidates', rank)
    with pytest.raises(RuntimeError, match='incomplete'):
        await ai.get_most_relevant_parts_by_transcript(_transcript(1380), progressive=make())
    assert rank.await_count == 0
    with pytest.raises(RuntimeError, match='unresolved or failed'):
        await ai.get_most_relevant_parts_by_transcript(_transcript(1380), progressive=make())


async def test_cached_single_candidate_needs_no_paid_ranking_at_exhaustion(context,monkeypatch):
    make,_=context
    async def dispatch(agent,prompt):
        first='[00:00 - 00:10]' in prompt.split('Transcript:')[1].splitlines()[1]
        return SimpleNamespace(output=ai.TranscriptAnalysis(most_relevant_segments=[_segment('00:30','01:00')] if first else [],summary='fixture',key_topics=[]))
    async def stop_preview(key,raw,status):
        if key=='window:1':raise ValueError('preview renderer interrupted after saved paid work')
    monkeypatch.setattr(ai,'get_transcript_agent',lambda *args:object())
    monkeypatch.setattr(ai,'_run_transcript_analysis',dispatch)
    monkeypatch.setattr(ai,'inspect_budget',AsyncMock(return_value=None))
    rank=AsyncMock(side_effect=AssertionError('one candidate needs no model ranking'))
    monkeypatch.setattr(ai,'rerank_candidates',rank)
    with pytest.raises(RuntimeError,match='incomplete'):
        await ai.get_most_relevant_parts_by_transcript(_transcript(1380),progressive=make(stop_preview))
    monkeypatch.setattr(ai,'inspect_budget',AsyncMock(side_effect=RunnerBudgetError('no headroom')))
    monkeypatch.setattr(ai,'_run_transcript_analysis',AsyncMock(side_effect=AssertionError('duplicate window')))
    result=await ai.get_most_relevant_parts_by_transcript(_transcript(1380),progressive=make())
    assert len(result.most_relevant_segments)==1 and rank.await_count==0


async def test_engine_journal_preserves_unknown_dispatch_when_main_checkpoint_is_missing(tmp_path,monkeypatch):
    from tubeforge.clips.engine import ClipEngine,ClipRequest
    from tubeforge.clips.services.video_service import VideoService
    request=ClipRequest('https://youtube.com/watch?v=abcdefghijk',tmp_path/'work',early_previews=True)
    store=FileClipStore(tmp_path/'state');calls=[]
    async def process(**kwargs):
        async def persist(state):await kwargs['checkpoint_callback']({'progressive':state})
        ctx=ProgressiveAnalysis(kwargs['checkpoint'].get('progressive'),save=persist,source_identity='source')
        await ctx.bind(PLAN,{})
        async def crash():
            calls.append('dispatch');raise SystemExit('process stopped')
        await ctx.invoke('window:0',crash)
    monkeypatch.setattr(VideoService,'process_video_complete',process)
    engine=ClipEngine(store)
    with pytest.raises(SystemExit):await engine.analyze(request)
    _,key=engine._keys(request)
    store._path('checkpoint',key).unlink()
    with pytest.raises(UnresolvedAnalysis):await ClipEngine(store).analyze(request)
    assert calls==['dispatch']
    assert (request.work_dir/'provisional/analysis.json').exists()


def test_corrupted_main_checkpoint_fails_closed(tmp_path):
    store=FileClipStore(tmp_path/'state')
    store._path('checkpoint','source').write_text('{invalid')
    with pytest.raises(ValueError,match='before replaying paid work'):store.load_checkpoint('source')
