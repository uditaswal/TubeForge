"""Recorder speech discovery sees the already mounted TubeForge model cache."""
from pathlib import Path
from tubeforge.live_clips.analysis import installed_whisper_models, FasterWhisperTranscriber


def _model(root, name):
    snapshot = root/f'models--Systran--faster-whisper-{name}'/'snapshots'/'retained'
    snapshot.mkdir(parents=True)
    (snapshot/'model.bin').touch()
    return snapshot


def test_recorder_discovers_mounted_cache_without_a_host_hf_home(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('HF_HOME', raising=False)
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path/'empty-home'))
    model = _model(tmp_path/'data/benchmark/models', 'small')
    found = installed_whisper_models()
    assert [(name, Path(folder).resolve()) for name, folder in found] == [('small', model)]
    assert FasterWhisperTranscriber('small')._resolve() == found[0]
    assert not (tmp_path/'empty-home').exists()  # discovery creates or downloads nothing


def test_existing_hf_selection_order_is_preserved(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('HF_HOME', str(tmp_path/'hf'))
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path/'empty-home'))
    english = _model(tmp_path/'hf/hub', 'base.en')
    _model(tmp_path/'data/benchmark/models', 'small')
    assert installed_whisper_models()[0] == ('base.en', str(english))
