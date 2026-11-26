"""A saved live moment skips selection, but still prepares real caption inputs."""
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from tubeforge.clips.cancellation import TaskCancelled
from tubeforge.clips.config import get_config
from tubeforge.clips.media import transcription
from tubeforge.clips.media.captions import build_ass_subtitles
from tubeforge.core.config import SourceClipConfig
from tubeforge.pipeline.clip_runs import EngineClipRunner


@pytest.fixture
def saved(tmp_path, monkeypatch):
    uid = 'c' * 32
    root = tmp_path / 'uploads'
    source = root / 'sources' / f'{uid}.mp4'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'controlled source')
    source.with_suffix('.moment.json').write_text(json.dumps({'start': 0.0, 'end': 10.105,
        'title': 'Live moment', 'trigger': 'manual', 'reason': 'manual'}))
    monkeypatch.setenv('TUBEFORGE_CLIP_UPLOAD_ROOT', str(root))
    forbidden = AsyncMock(side_effect=AssertionError('saved moments must never select with AI'))
    runner = EngineClipRunner(SourceClipConfig(enabled=True), transport=forbidden, whisper_model='local-model')
    params = {'source_url': f'https://uploads.tubeforge.invalid/{uid}', 'clip_count': 1, 'captions': True,
              'max_clip_seconds': 15}
    calls = []
    def transcribe(path):
        assert get_config().transcription_provider == 'whisper'
        assert get_config().whisper_model == 'local-model'
        calls.append(path)
        path.with_suffix('.transcript_cache.json').write_text(json.dumps({'version': 1,
            'words': [{'text': 'Chosen', 'start': 500, 'end': 1500}, {'text': 'words', 'start': 1500, 'end': 2200}],
            'utterances': [], 'text': 'Chosen words'}))
        return '[00:00] Chosen words'
    monkeypatch.setattr(transcription, 'get_video_transcript', transcribe)
    return runner, params, source, tmp_path / 'work', calls, forbidden


def test_saved_moment_has_word_captions_exact_bounds_and_cached_resume(saved):
    runner, params, source, work, calls, forbidden = saved
    result = runner.analyze('j', work, params)
    segment = result['segments'][0]
    assert segment['source_ranges'] == [[0.0, 10.105]] and segment['exact_edit']
    assert segment['end_time'] == '10.105000'
    ass = work / 'captions.ass'
    assert build_ass_subtitles(source, 0, 10.105, 1080, 1920, ass, None, None, None, 'default')
    assert 'CHOSEN' in ass.read_text().upper() and 'WORDS' in ass.read_text().upper()
    source.with_suffix('.transcript_cache.json').unlink()
    assert runner.analyze('j', work, params) == result
    assert source.with_suffix('.transcript_cache.json').is_file()
    assert calls == [source]
    forbidden.assert_not_awaited()


def test_captions_off_does_not_transcribe_a_saved_moment(saved):
    runner, params, source, work, calls, forbidden = saved
    assert runner.analyze('j', work, {**params, 'captions': False})['segments']
    assert calls == [] and not source.with_suffix('.transcript_cache.json').exists()
    forbidden.assert_not_awaited()


def test_speechless_saved_moment_cannot_silently_claim_caption_success(saved, monkeypatch):
    runner, params, source, work, calls, forbidden = saved
    monkeypatch.setattr(transcription, 'get_video_transcript', lambda path: '')
    with pytest.raises(ValueError, match='No timed speech words'):
        runner.analyze('j', work, params)
    _, key = runner._engine(work, params)._keys(runner.request(work, params))
    assert not runner._engine(work, params).store.load_checkpoint(key).get('analysis')
    forbidden.assert_not_awaited()


def test_ownership_loss_after_local_asr_does_not_checkpoint_analysis(saved, monkeypatch):
    runner, params, source, work, calls, forbidden = saved
    transcribe = transcription.get_video_transcript
    lost = []
    def lose_ownership(path):
        value = transcribe(path)
        lost.append(True)
        return value
    monkeypatch.setattr(transcription, 'get_video_transcript', lose_ownership)
    with pytest.raises(TaskCancelled):
        runner.analyze('j', work, params, cancelled=lambda: bool(lost))
    _, key = runner._engine(work, params)._keys(runner.request(work, params))
    assert not runner._engine(work, params).store.load_checkpoint(key).get('analysis')
    forbidden.assert_not_awaited()


def test_worker_render_resume_restores_caption_cache_without_reanalysis(saved, monkeypatch):
    import asyncio
    from tubeforge.clips import engine as module
    from tubeforge.clips.services.video_service import VideoService
    runner, params, source, work, calls, forbidden = saved
    runner.analyze('j', work, params)
    source.with_suffix('.transcript_cache.json').unlink()
    rendered = []
    async def encode(path, segment, index, directory, **kwargs):
        assert kwargs['add_subtitles'] is True
        assert transcription.load_cached_transcript_data(path)['words'][0]['text'] == 'Chosen'
        rendered.append(segment['source_ranges'])
        target = directory / 'render.mp4'
        target.write_bytes(b'encoded fixture')
        return {'path': str(target)}
    monkeypatch.setattr(VideoService, 'create_single_clip', encode)
    monkeypatch.setattr(module, 'load_time_map', lambda path: None)
    engine = runner._engine(work, params)
    result = asyncio.run(engine.render(runner.request(work, params), preserve_source=True))
    assert result.clips and rendered == [[[0.0, 10.105]]]
    assert calls == [source]
    forbidden.assert_not_awaited()
