import hashlib
import json
import runpy
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'kahani_reference_stem.py'


def _reel(tmp_path):
    root = tmp_path / 'reel'
    cache = root / 'tools' / '.cache'
    cache.mkdir(parents=True)
    scenes = []
    for number in range(1, 8):
        text = f'line {number}'
        key = hashlib.sha1(f'{text}|1.0|hf_beta|1|kokoro-v1.0.int8.onnx'.encode()).hexdigest()[:16]
        np.save(cache / f'{key}.npy', np.full(4410, number / 10, dtype=np.float32))
        scenes.append({'id': number, 'lines': [{'text': text}]})
    (root / 'tools' / 'script.json').write_text(json.dumps({'totalSeconds': 55, 'voice': 'hf_beta', 'scenes': scenes}))
    return root


def test_cached_reference_stem_preserves_timing_and_samples(tmp_path, monkeypatch):
    root = _reel(tmp_path)
    output = tmp_path / 'dry.wav'
    monkeypatch.setattr(sys, 'argv', [str(SCRIPT), '--reel', str(root), '--output', str(output)])
    runpy.run_path(str(SCRIPT), run_name='__main__')
    audio, rate = sf.read(output, dtype='float32')
    assert rate == 44100 and len(audio) == 55 * rate
    assert np.all(audio[:int(.55 * rate)] == 0)
    assert audio[int(.55 * rate)] == pytest.approx(.1)
    for number in range(1, 8):
        assert np.count_nonzero(np.isclose(audio, number / 10, atol=1e-6)) == 4410


def test_missing_cached_line_fails_without_output(tmp_path, monkeypatch):
    root = _reel(tmp_path)
    next((root / 'tools' / '.cache').iterdir()).unlink()
    output = tmp_path / 'dry.wav'
    monkeypatch.setattr(sys, 'argv', [str(SCRIPT), '--reel', str(root), '--output', str(output)])
    with pytest.raises(FileNotFoundError, match='no synthesis was attempted'):
        runpy.run_path(str(SCRIPT), run_name='__main__')
    assert not output.exists()


def test_two_lines_per_scene_keep_inner_pause_and_scene_gap(tmp_path, monkeypatch):
    root = _reel(tmp_path)
    spec_path = root / 'tools' / 'script.json'
    spec = json.loads(spec_path.read_text())
    for scene in spec['scenes']:
        text = f"second {scene['id']}"
        key = hashlib.sha1(f'{text}|1.0|hf_beta|1|kokoro-v1.0.int8.onnx'.encode()).hexdigest()[:16]
        np.save(root / 'tools' / '.cache' / f'{key}.npy', np.full(4410, .95, dtype=np.float32))
        scene['lines'].append({'text': text})
    spec_path.write_text(json.dumps(spec))
    output = tmp_path / 'two-line.wav'
    monkeypatch.setattr(sys, 'argv', [str(SCRIPT), '--reel', str(root), '--output', str(output)])
    runpy.run_path(str(SCRIPT), run_name='__main__')
    audio, rate = sf.read(output, dtype='float32')
    first = int(.55 * rate)
    second = int((.55 + .1 + .30) * rate)
    assert audio[first] == pytest.approx(.1)
    assert np.all(audio[first + 4410:second] == 0)
    assert audio[second] == pytest.approx(.95)
    next_scene = np.flatnonzero(np.isclose(audio[second + 4410:], .2))
    assert len(next_scene) == 4410 and next_scene[0] > 0
