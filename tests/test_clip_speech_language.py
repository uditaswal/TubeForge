"""Known non-English sources never silently use English-only ASR."""
from types import SimpleNamespace
import pytest
from tubeforge.pipeline.orchestrator import PipelineOrchestrator
from tubeforge.core.errors import ProviderValidationError


def _runner(tmp_path):
    # The orchestrator only needs the configured cache location for this choice.
    instance = object.__new__(PipelineOrchestrator)
    standard = tmp_path/'models--Systran--faster-whisper-base.en'/'snapshots'/'standard'
    standard.mkdir(parents=True)
    instance.clip_runner = SimpleNamespace(whisper_model=str(standard))
    return instance


def test_hindi_and_arabic_choose_local_multilingual_model(tmp_path):
    instance = _runner(tmp_path)
    multilingual = tmp_path/'models--Systran--faster-whisper-small'/'snapshots'/'local'
    multilingual.mkdir(parents=True)
    (multilingual/'model.bin').touch()
    for language in ('hi', 'ar', 'hi-IN'):
        for accurate in (True, False):
            assert instance._clip_speech_model(language, accurate=accurate) == str(multilingual)
    assert instance._clip_speech_model('en', accurate=False) is None
    assert instance._clip_speech_model(None, accurate=False) is None


def test_missing_multilingual_model_refuses_before_selection(tmp_path):
    instance = _runner(tmp_path)
    with pytest.raises(ProviderValidationError, match='multilingual Whisper'):
        instance._clip_speech_model('hi', accurate=True)


def test_source_inspection_preserves_language_without_changing_legacy_packets(monkeypatch):
    import json
    import tubeforge.clipping.source as source
    packet = {'id': 'abcdefghijk', 'duration': 120, 'title': 'Recording', 'language': 'hi'}
    monkeypatch.setattr(source.subprocess, 'run', lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=json.dumps(packet), stderr=''))
    provider = source.YtDlpSourceProvider()
    assert provider.inspect('https://www.youtube.com/watch?v=abcdefghijk')['language'] == 'hi'
    packet.pop('language')
    assert 'language' not in provider.inspect('https://www.youtube.com/watch?v=abcdefghijk')


def test_transcription_setting_reaches_frozen_clip_plan(tmp_path, monkeypatch):
    from tubeforge.core import runtime_settings
    from tubeforge.core.config import Settings, AppConfig, DatabaseConfig
    instance = _runner(tmp_path)
    for name in ('small', 'base'):
        path = tmp_path/f'models--Systran--faster-whisper-{name}'/'snapshots'/'local'
        path.mkdir(parents=True);(path/'model.bin').touch()
    instance._clip_limits = lambda: (900, 100_000_000)
    instance._load_json_artifact = lambda *args: {'language': 'hi', 'duration_seconds': 120}
    instance._clip_window = lambda *args: (None, False)
    instance.artifact_root = tmp_path/'artifacts'
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path}/unused.db"))
    instance.source_clips = settings.pipeline.source_clips
    job = SimpleNamespace(id='job', request=SimpleNamespace(source_url='https://youtube.com/watch?v=abcdefghijk',
        clip_count=3, captions_enabled=True, target_duration_seconds=30, notes=()))
    setting = runtime_settings.RuntimeSettings(tmp_path/'settings.json')
    monkeypatch.setattr(runtime_settings, '_shared', setting)
    setting.update('clips.accurate_transcription', True, 'operator', settings)
    first = instance._clip_params(job)
    setting.update('clips.accurate_transcription', False, 'operator', settings)
    second = instance._clip_params(job)
    assert 'faster-whisper-small/' in first['whisper_model']
    assert 'faster-whisper-base/' in second['whisper_model']
