import runpy
from pathlib import Path

import pytest

acceptance = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/kahani_shorts_audio_check.py'))['acceptance']


def test_acceptance_checks_every_required_metric():
    base = {'intelligibility': {'cer': .6}, 'mix_presence_to_mud_db': -18,
            'reverb_tail_db': {'voice_stem': -7}}
    after = {'intelligibility': {'cer': .2}, 'mix_presence_to_mud_db': -13,
             'speech_to_background_db': 16, 'reverb_tail_db': {'voice_stem': -20},
             'loudness': {'lufs': -14, 'true_peak_db': -2}}
    assert all(acceptance(base, after).values())
    after['speech_to_background_db'] = 14
    assert not acceptance(base, after)['speech_background']
    del after['intelligibility']
    with pytest.raises(ValueError, match='missing a required measurement'):
        acceptance(base, after)


def test_validation_command_measures_new_mix_without_reusing_transcript(tmp_path, monkeypatch):
    import importlib.util
    import json
    import sys
    import numpy as np

    path = Path(__file__).resolve().parents[1] / 'scripts/kahani_shorts_audio_check.py'
    spec = importlib.util.spec_from_file_location('kahani_audio_check_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    baseline = {'intelligibility': {'cer': .6}, 'mix_presence_to_mud_db': -18,
                'reverb_tail_db': {'voice_stem': -7}}
    report = {'intelligibility': {'cer': .2}, 'mix_presence_to_mud_db': -13,
              'speech_to_background_db': 16, 'reverb_tail_db': {'voice_stem': -20},
              'loudness': {'lufs': -14, 'true_peak_db': -2}}
    baseline_path = tmp_path / 'baseline.json'
    baseline_path.write_text(json.dumps(baseline))
    output = tmp_path / 'result'
    monkeypatch.setattr(sys, 'argv', [str(path), '--output', str(output), '--baseline', str(baseline_path)])
    monkeypatch.setattr(module.sf, 'read', lambda *a, **kw: (np.zeros(10, dtype='float32'), 44100))
    monkeypatch.setattr(module.sf, 'write', lambda *a, **kw: None)
    monkeypatch.setattr(module.mastering, 'resample_soxr', lambda samples, old, new: samples)
    calls = {}
    def fake_master(narration, starts, directory, **kwargs):
        calls['master'] = kwargs
        return directory / 'mix.wav'
    def fake_report(mix, **kwargs):
        calls['report'] = kwargs
        return report
    monkeypatch.setattr(module.audio, 'master', fake_master)
    monkeypatch.setattr(module.clarity, 'build_report', fake_report)
    assert module.main() == 0
    assert calls['master']['clear_narration'] is True
    assert calls['report']['voice_path'] == output / 'shorts-master' / 'voice.wav'
    assert 'transcript' not in calls['report']
    assert all(json.loads((output / 'acceptance.json').read_text()).values())
    assert json.loads((output / 'clarity-report.json').read_text()) == report
